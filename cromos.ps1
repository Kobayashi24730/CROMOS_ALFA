param(
    [switch]$RealTests,
    [switch]$OnlyTests,
    [switch]$NoTests,
    [switch]$NoLogWindow,
    [switch]$StrictOllama
)

$ErrorActionPreference = "Stop"
$RepoRoot = "C:\Users\Ajent\IdeaProjects\CROMOS_ALFA"
$PenvPy = "C:\Users\Ajent\.platformio\penv\Scripts\python.exe"
$UcrtBin = "C:\msys64\ucrt64\bin"

Set-Location $RepoRoot

$env:PYTHONPATH = "."
$env:MODO_AGENTE = "1"
$env:PYTHONUTF8 = "1"
$env:PATH = "$UcrtBin;$env:PATH"

$LogDir = Join-Path $RepoRoot "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$TestLog = Join-Path $LogDir "testes_$Stamp.log"
$AgentLog = Join-Path $LogDir "agente_$Stamp.log"

$env:CROMOS_LOG_DIR = $LogDir
$env:CROMOS_TEST_LOG = $TestLog
$env:CROMOS_AGENT_LOG = $AgentLog

if (-not (Test-Path $PenvPy)) {
    Write-Host "Python do PlatformIO nao encontrado: $PenvPy" -ForegroundColor Red
    exit 2
}
if (-not (Test-Path $UcrtBin)) {
    Write-Host "DLL dir ausente: $UcrtBin" -ForegroundColor Red
    exit 2
}

# 1) Preflight do Ollama (nao bloqueia por padrao, so avisa ou aborta em -StrictOllama)
$ollamaStatus = "offline"
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
    $modelos = @($tags.models | ForEach-Object { $_.name })
    if ($modelos -contains "llama3.2:3b") {
        $ollamaStatus = "ok (llama3.2:3b)"
        Write-Host "Preflight: Ollama OK (llama3.2:3b disponivel)." -ForegroundColor DarkGreen
    } else {
        $ollamaStatus = "online (sem llama3.2:3b)"
        Write-Host "Aviso: Ollama online, mas 'llama3.2:3b' nao apareceu." -ForegroundColor Yellow
    }
} catch {
    $ollamaStatus = "offline"
    Write-Host "Aviso: Ollama nao respondeu em 127.0.0.1:11434." -ForegroundColor Yellow
    if ($StrictOllama) { exit 3 }
}
$env:CROMOS_OLLAMA_STATUS = $ollamaStatus

# 2) Testes de acoes (nao bloqueiam o agente se falharem, apenas registram status)
$testExit = 0
if (-not $NoTests) {
    Write-Host "==> Rodando testes de acoes (log: $TestLog)" -ForegroundColor Cyan
    $testArgs = @("-X", "utf8", "testes/testar_acoes_cromos.py", "--salvar-json")
    if ($RealTests) { $testArgs += "--real" }

    & $PenvPy @testArgs 2>&1 | Tee-Object -FilePath $TestLog
    $testExit = $LASTEXITCODE
    if ($testExit -ne 0) {
        Write-Host "Aviso: testes falharam (exit=$testExit). Subindo agente mesmo assim; use /logs." -ForegroundColor Yellow
    }
}
$env:CROMOS_TEST_EXIT = "$testExit"

if ($OnlyTests) { exit $testExit }

# 3) Janela lateral de logs (opcional)
New-Item -ItemType File -Force -Path $AgentLog | Out-Null
if (-not $NoLogWindow) {
    $filterScript = @"
`$Host.UI.RawUI.WindowTitle = 'CROMOS_ALFA - Logs'
Get-Content -Path '$AgentLog' -Wait -Tail 30 | ForEach-Object {
    if (`$_ -match 'ERROR|Traceback|Falha|❌|ABORT|ok.: false') {
        Write-Host `$_ -ForegroundColor Red
    } elseif (`$_ -match '⚠️|Aviso|cancelado') {
        Write-Host `$_ -ForegroundColor Yellow
    } else {
        Write-Host `$_ -ForegroundColor Gray
    }
}
"@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($filterScript))
    Start-Process powershell.exe -ArgumentList "-NoExit", "-EncodedCommand", $encoded | Out-Null
}

# 4) Entrada oficial do agente
Write-Host "==> Iniciando CROMOS_ALFA (log: $AgentLog)" -ForegroundColor Green
& $PenvPy -m cromos_alfa.main 2>&1 | Tee-Object -FilePath $AgentLog
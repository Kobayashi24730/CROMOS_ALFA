param(
    [switch]$RealTests,
    [switch]$OnlyTests,
    [switch]$NoTests,
    [switch]$NoLogWindow,
    [switch]$StrictOllama,
    [string]$PythonExe = "",
    [string]$UcrtBin = ""
)

$ErrorActionPreference = "Stop"

# Raiz derivada da localização do script (sem caminho fixo de usuário)
$RepoRoot = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
Set-Location $RepoRoot

# Carrega .env se existir (sem sobrescrever variáveis já exportadas no ambiente)
$EnvFile = Join-Path $RepoRoot ".env"
if (Test-Path $EnvFile) {
    Get-Content -Path $EnvFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        if ($line -match "^([A-Za-z_][A-Za-z0-9_]*)=(.*)$") {
            $k = $matches[1]
            $v = $matches[2].Trim().Trim('"').Trim("'")
            $existing = [Environment]::GetEnvironmentVariable($k, "Process")
            if ([string]::IsNullOrEmpty($existing)) {
                [Environment]::SetEnvironmentVariable($k, $v, "Process")
            }
        }
    }
}

# Resolução portável do Python do PlatformIO (com fallback)
if (-not $PythonExe) {
    $candidates = @(
        (Join-Path $env:USERPROFILE ".platformio\penv\Scripts\python.exe"),
        (Join-Path $env:PLATFORMIO_CORE_DIR "penv\Scripts\python.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }

    if ($candidates.Count -gt 0) {
        $PythonExe = $candidates[0]
    } else {
        $cmdPy = Get-Command python -ErrorAction SilentlyContinue
        if ($cmdPy) { $PythonExe = $cmdPy.Source }
    }
}

if (-not $PythonExe -or -not (Test-Path $PythonExe)) {
    Write-Host "Python nao encontrado (verifique PlatformIO penv ou passe -PythonExe)." -ForegroundColor Red
    exit 2
}

# Resolução portável do MSYS2 UCRT64 bin
if (-not $UcrtBin) {
    $ucrtCandidates = @(
        $env:CROMOS_UCRT_BIN,
        "C:\msys64\ucrt64\bin",
        (Join-Path $env:MSYS2_ROOT "ucrt64\bin")
    ) | Where-Object { $_ -and (Test-Path $_) }

    $UcrtBin = if ($ucrtCandidates.Count -gt 0) { $ucrtCandidates[0] } else { "" }
}

if ($UcrtBin -and (Test-Path $UcrtBin)) {
    $env:PATH = "$UcrtBin;$env:PATH"
} else {
    Write-Host "Aviso: diretorio UCRT64 nao encontrado; prosseguindo com PATH atual." -ForegroundColor Yellow
}

# Variáveis de runtime / encoding
if ([string]::IsNullOrEmpty($env:MODO_AGENTE)) { $env:MODO_AGENTE = "1" }
$env:PYTHONPATH = "."
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:FORCE_COLOR = "1"

$OllamaHost = if ($env:OLLAMA_HOST) { $env:OLLAMA_HOST.TrimEnd("/") } else { "http://127.0.0.1:11435" }
$ModeloOllama = if ($env:MODELO_OLLAMA) { $env:MODELO_OLLAMA.Trim() } else { "llama3.2:3b" }
$env:OLLAMA_HOST = $OllamaHost

$LogDir = Join-Path $RepoRoot "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$TestLog = Join-Path $LogDir "testes_$Stamp.log"
$AgentLog = Join-Path $LogDir "agente_$Stamp.log"

$env:CROMOS_LOG_DIR = $LogDir
$env:CROMOS_TEST_LOG = $TestLog
$env:CROMOS_AGENT_LOG = $AgentLog

# 1) Preflight do Ollama usando OLLAMA_HOST e MODELO_OLLAMA
$ollamaStatus = "offline"
try {
    $tags = Invoke-RestMethod -Uri "$OllamaHost/api/tags" -TimeoutSec 2
    $modelos = @($tags.models | ForEach-Object { $_.name })
    if ($modelos -contains $ModeloOllama) {
        $ollamaStatus = "ok ($ModeloOllama @ $OllamaHost)"
        Write-Host "Preflight: Ollama OK ($ModeloOllama em $OllamaHost)." -ForegroundColor DarkGreen
    } else {
        $ollamaStatus = "online (sem $ModeloOllama @ $OllamaHost)"
        Write-Host "Aviso: Ollama online em $OllamaHost, mas '$ModeloOllama' nao apareceu." -ForegroundColor Yellow
    }
} catch {
    $ollamaStatus = "offline ($OllamaHost)"
    Write-Host "Aviso: Ollama nao respondeu em $OllamaHost." -ForegroundColor Yellow
    if ($StrictOllama) { exit 3 }
}
$env:CROMOS_OLLAMA_STATUS = $ollamaStatus

# 2) Testes de acoes (não bloqueiam o agente; apenas registram status)
$testExit = 0
if (-not $NoTests) {
    Write-Host "==> Rodando testes de acoes (log: $TestLog)" -ForegroundColor Cyan
    $testArgs = @("-X", "utf8", "testes/testar_acoes_cromos.py", "--salvar-json")
    if ($RealTests) { $testArgs += "--real" }

    & $PythonExe @testArgs 2>&1 | Tee-Object -FilePath $TestLog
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

# 4) Entrada oficial do agente (preserva TTY/cores; grava transcrição sem pipe)
Write-Host "==> Iniciando CROMOS_ALFA (log: $AgentLog)" -ForegroundColor Green
$transcriptStarted = $false
try {
    Start-Transcript -Path $AgentLog -Force | Out-Null
    $transcriptStarted = $true
} catch {
    Write-Host "Aviso: nao foi possivel iniciar transcript em $AgentLog" -ForegroundColor Yellow
}

try {
    & $PythonExe -X utf8 -m cromos_alfa.main
} finally {
    if ($transcriptStarted) {
        try { Stop-Transcript | Out-Null } catch {}
    }
}
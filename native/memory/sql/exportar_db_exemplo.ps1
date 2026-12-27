param(
    [string]$OutDir = "backups",
    [switch]$SchemaOnly,
    [switch]$Inserts
)

$ErrorActionPreference = "Stop"

$RepoRoot = if ($PSScriptRoot) {
    Resolve-Path (Join-Path $PSScriptRoot "..\..\..") | Select-Object -ExpandProperty Path
} else {
    (Get-Location).Path
}
Set-Location $RepoRoot

$EnvFile = Join-Path $RepoRoot ".env"
if (Test-Path $EnvFile) {
    Get-Content -Path $EnvFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        if ($line -match "^([A-Za-z_][A-Za-z0-9_]*)=(.*)$") {
            $k = $matches[1]
            $v = $matches[2].Trim().Trim('"').Trim("'")
            if ([string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($k, "Process"))) {
                [Environment]::SetEnvironmentVariable($k, $v, "Process")
            }
        }
    }
}

$DatabaseUrl = $env:DATABASE_URL
if ([string]::IsNullOrWhiteSpace($DatabaseUrl)) {
    throw "DATABASE_URL nao encontrado no ambiente nem no .env."
}

$PgBin = "C:\msys64\ucrt64\bin"
if (Test-Path $PgBin) { $env:PATH = "$PgBin;$env:PATH" }

if ([string]::IsNullOrEmpty($env:PGSSLMODE)) {
    $env:PGSSLMODE = "require"
}

$TargetDir = Join-Path $RepoRoot $OutDir
New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$SqlOut = Join-Path $TargetDir "supabase_clone_${Stamp}.sql"

$dumpArgs = @(
    "--dbname", $DatabaseUrl,
    "--schema=public",
    "--no-owner",
    "--no-privileges",
    "-f", $SqlOut
)
if ($SchemaOnly) { $dumpArgs += "--schema-only" }
if ($Inserts)     { $dumpArgs += "--inserts"; $dumpArgs += "--column-inserts" }

Write-Host "==> Clonando Supabase para: $SqlOut" -ForegroundColor Cyan
& pg_dump @dumpArgs
if ($LASTEXITCODE -ne 0) {
    throw "pg_dump falhou (exit=$LASTEXITCODE)."
}

Write-Host "Concluido: $SqlOut" -ForegroundColor Green
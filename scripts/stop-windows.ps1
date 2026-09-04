$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $ProjectRoot

try {
    $docker = Get-Command docker.exe -ErrorAction SilentlyContinue
    if (-not $docker) {
        $docker = Get-Command docker -ErrorAction SilentlyContinue
    }
    if (-not $docker) {
        $candidate = Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
        if (Test-Path -LiteralPath $candidate) {
            $dockerPath = $candidate
        }
        else {
            throw 'Docker CLI was not found.'
        }
    }
    else {
        $dockerPath = $docker.Source
    }

    & $dockerPath info *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Docker is not running. The application is already stopped.' -ForegroundColor Yellow
        exit 0
    }

    Write-Host '[4D] Stopping services while preserving PostgreSQL data...' -ForegroundColor Cyan
    & $dockerPath compose down
    if ($LASTEXITCODE -ne 0) {
        throw ("docker compose down failed with exit code {0}." -f $LASTEXITCODE)
    }

    Write-Host 'Stopped. PostgreSQL data was preserved.' -ForegroundColor Green
    exit 0
}
catch {
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}

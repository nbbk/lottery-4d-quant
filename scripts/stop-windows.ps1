$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
. (Join-Path $PSScriptRoot 'windows-common.ps1')

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $ProjectRoot

try {
    $dockerPath = Find-DockerCli
    if (-not $dockerPath) {
        throw 'Docker CLI was not found.'
    }

    if (-not (Test-DockerDaemon -DockerExe $dockerPath)) {
        Write-Host 'Docker is not running. The application is already stopped.' -ForegroundColor Yellow
        exit 0
    }

    Write-Host '[4D] Stopping services while preserving PostgreSQL data...' -ForegroundColor Cyan
    $result = Invoke-NativeCommand -FilePath $dockerPath -ArgumentList @('compose', 'down')
    if ($result.ExitCode -ne 0) {
        throw ("docker compose down failed with exit code {0}." -f $result.ExitCode)
    }

    Write-Host 'Stopped. PostgreSQL data was preserved.' -ForegroundColor Green
    exit 0
}
catch {
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}

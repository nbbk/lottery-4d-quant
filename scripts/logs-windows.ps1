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
        throw 'Docker is not running.'
    }

    $statusResult = Invoke-NativeCommand -FilePath $dockerPath -ArgumentList @('compose', 'ps')
    if ($statusResult.ExitCode -ne 0) {
        throw 'Unable to read Docker Compose status.'
    }

    Write-Host ''
    Write-Host '[4D] Live logs. Press Ctrl+C to exit.' -ForegroundColor Cyan
    $logsResult = Invoke-NativeCommand -FilePath $dockerPath -ArgumentList @('compose', 'logs', '-f', '--tail=200')
    if ($logsResult.ExitCode -ne 0 -and $logsResult.ExitCode -ne 130) {
        throw ("docker compose logs failed with exit code {0}." -f $logsResult.ExitCode)
    }
    exit 0
}
catch {
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}

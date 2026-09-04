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
        throw 'Docker is not running.'
    }

    & $dockerPath compose ps
    Write-Host ''
    Write-Host '[4D] Live logs. Press Ctrl+C to exit.' -ForegroundColor Cyan
    & $dockerPath compose logs -f --tail=200
    exit $LASTEXITCODE
}
catch {
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}

[CmdletBinding()]
param(
    [switch]$Update
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $ProjectRoot

function Write-Step {
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Host ("[4D] {0}" -f $Message) -ForegroundColor Cyan
}

function Find-DockerCli {
    $command = Get-Command docker.exe -ErrorAction SilentlyContinue
    if (-not $command) {
        $command = Get-Command docker -ErrorAction SilentlyContinue
    }
    if ($command) {
        return $command.Source
    }

    $candidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'),
        (Join-Path $env:LOCALAPPDATA 'Docker\resources\bin\docker.exe')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }
    return $null
}

function Test-DockerDaemon {
    param([Parameter(Mandatory = $true)][string]$DockerExe)
    & $DockerExe info *> $null
    return ($LASTEXITCODE -eq 0)
}

function Start-DockerDesktop {
    $candidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'),
        (Join-Path $env:LOCALAPPDATA 'Docker\Docker Desktop.exe')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            Write-Step 'Docker Desktop is installed but not running. Starting it now...'
            Start-Process -FilePath $candidate | Out-Null
            return $true
        }
    }
    return $false
}

function Wait-ForDocker {
    param(
        [Parameter(Mandatory = $true)][string]$DockerExe,
        [int]$TimeoutSeconds = 300
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-DockerDaemon -DockerExe $DockerExe) {
            Write-Progress -Activity 'Waiting for Docker Desktop' -Completed
            return
        }

        $remaining = [Math]::Max(0, [int]($deadline - (Get-Date)).TotalSeconds)
        $percent = [Math]::Min(99, [int](100 * ($TimeoutSeconds - $remaining) / $TimeoutSeconds))
        Write-Progress -Activity 'Waiting for Docker Desktop' -Status ("{0}s remaining" -f $remaining) -PercentComplete $percent
        Start-Sleep -Seconds 3
    }

    Write-Progress -Activity 'Waiting for Docker Desktop' -Completed
    throw 'Docker Desktop did not become ready within 5 minutes.'
}

function Read-DotEnv {
    param([Parameter(Mandatory = $true)][string]$Path)

    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#')) {
            continue
        }

        $parts = $line -split '=', 2
        if ($parts.Count -eq 2) {
            $values[$parts[0].Trim()] = $parts[1].Trim()
        }
    }
    return $values
}

function Invoke-Compose {
    param(
        [Parameter(Mandatory = $true)][string]$DockerExe,
        [Parameter(Mandatory = $true)][string[]]$ComposeArgs
    )

    & $DockerExe compose @ComposeArgs
    if ($LASTEXITCODE -ne 0) {
        throw ("docker compose failed with exit code {0}." -f $LASTEXITCODE)
    }
}

function Test-AppHealth {
    param([Parameter(Mandatory = $true)][string]$Url)

    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 4
        return ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300)
    }
    catch {
        return $false
    }
}

try {
    Write-Step ("Project: {0}" -f $ProjectRoot)

    $DockerExe = Find-DockerCli
    if (-not $DockerExe) {
        Write-Host ''
        Write-Host 'Docker Desktop is required for the one-click launcher.' -ForegroundColor Yellow
        Write-Host 'The official download page will be opened now.'
        Start-Process 'https://www.docker.com/products/docker-desktop/' | Out-Null
        throw 'Docker CLI was not found. Install Docker Desktop, then double-click START.bat again.'
    }

    if (-not (Test-DockerDaemon -DockerExe $DockerExe)) {
        if (-not (Start-DockerDesktop)) {
            throw 'Docker is installed, but the daemon is not running and Docker Desktop could not be found.'
        }
        Wait-ForDocker -DockerExe $DockerExe
    }

    & $DockerExe compose version *> $null
    if ($LASTEXITCODE -ne 0) {
        throw 'Docker Compose v2 is not available. Update Docker Desktop.'
    }

    if ($Update) {
        Write-Step 'Checking for repository updates...'
        $gitCommand = Get-Command git.exe -ErrorAction SilentlyContinue
        if (-not $gitCommand) {
            $gitCommand = Get-Command git -ErrorAction SilentlyContinue
        }
        if (-not $gitCommand) {
            throw 'Git was not found. Install Git for Windows before using UPDATE_AND_START.bat.'
        }
        if (-not (Test-Path -LiteralPath '.git')) {
            throw 'This folder is not a Git working copy. Use START.bat instead.'
        }

        $workingTree = & $gitCommand.Source status --porcelain
        if ($LASTEXITCODE -ne 0) {
            throw 'Unable to inspect the Git working tree.'
        }
        if ($workingTree) {
            throw 'Local file changes were detected. Commit or discard them before automatic update.'
        }

        & $gitCommand.Source pull --ff-only origin main
        if ($LASTEXITCODE -ne 0) {
            throw 'git pull failed. The existing installation was left unchanged.'
        }
    }

    if (-not (Test-Path -LiteralPath '.env')) {
        Write-Step 'First run: generating PostgreSQL password and local admin key...'
        $bootstrap = Join-Path $ProjectRoot 'scripts\bootstrap.ps1'
        & powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File $bootstrap
        if ($LASTEXITCODE -ne 0) {
            throw 'Unable to create the .env configuration file.'
        }
    }

    $config = Read-DotEnv -Path (Join-Path $ProjectRoot '.env')
    $webPort = 8080
    if ($config.ContainsKey('WEB_PORT')) {
        $parsedPort = 0
        if (-not [int]::TryParse($config['WEB_PORT'], [ref]$parsedPort) -or $parsedPort -lt 1 -or $parsedPort -gt 65535) {
            throw 'WEB_PORT in .env must be a number between 1 and 65535.'
        }
        $webPort = $parsedPort
    }

    $bindAddress = '127.0.0.1'
    if ($config.ContainsKey('WEB_BIND_ADDRESS') -and $config['WEB_BIND_ADDRESS']) {
        $bindAddress = $config['WEB_BIND_ADDRESS']
    }

    $autoAuthText = 'true'
    if ($config.ContainsKey('LOCAL_AUTO_AUTH') -and $config['LOCAL_AUTO_AUTH']) {
        $autoAuthText = $config['LOCAL_AUTO_AUTH']
    }
    $localAutoAuth = @('1', 'true', 'yes', 'on') -contains $autoAuthText.ToLowerInvariant()

    if ($localAutoAuth -and $bindAddress -ne '127.0.0.1') {
        throw 'Unsafe configuration: LOCAL_AUTO_AUTH=true requires WEB_BIND_ADDRESS=127.0.0.1.'
    }

    Write-Step 'Building and starting PostgreSQL, API, worker, scheduler, and web services...'
    Invoke-Compose -DockerExe $DockerExe -ComposeArgs @('up', '-d', '--build', '--remove-orphans')

    $healthUrl = "http://127.0.0.1:$webPort/api/v1/health"
    $appUrl = "http://localhost:$webPort"
    $deadline = (Get-Date).AddMinutes(5)

    Write-Step 'Waiting for the application health check...'
    while ((Get-Date) -lt $deadline) {
        if (Test-AppHealth -Url $healthUrl) {
            Write-Progress -Activity 'Starting 4D Quant Research' -Completed

            if (-not $localAutoAuth -and $config.ContainsKey('ADMIN_API_KEY')) {
                try {
                    Set-Clipboard -Value $config['ADMIN_API_KEY']
                    Write-Host 'ADMIN_API_KEY was copied to the clipboard.' -ForegroundColor Yellow
                }
                catch {
                    Write-Host 'Could not copy ADMIN_API_KEY to the clipboard.' -ForegroundColor Yellow
                }
            }

            Write-Host ''
            Write-Host '4D Quant Research is ready.' -ForegroundColor Green
            Write-Host ("Open: {0}" -f $appUrl)
            Write-Host 'Database data is preserved when you use STOP.bat.'
            Start-Process $appUrl | Out-Null
            exit 0
        }

        $remaining = [Math]::Max(0, [int]($deadline - (Get-Date)).TotalSeconds)
        $percent = [Math]::Min(99, [int](100 * (300 - $remaining) / 300))
        Write-Progress -Activity 'Starting 4D Quant Research' -Status ("{0}s remaining" -f $remaining) -PercentComplete $percent
        Start-Sleep -Seconds 3
    }

    Write-Progress -Activity 'Starting 4D Quant Research' -Completed
    Write-Host ''
    Write-Host 'The service did not pass its health check. Current container status:' -ForegroundColor Red
    & $DockerExe compose ps
    Write-Host ''
    & $DockerExe compose logs --tail=120 migrate api web
    throw 'Application startup timed out.'
}
catch {
    Write-Host ''
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}

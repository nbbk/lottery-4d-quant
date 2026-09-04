[CmdletBinding()]
param(
    [switch]$Update
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
. (Join-Path $PSScriptRoot 'windows-common.ps1')

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $ProjectRoot

function Write-Step {
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Host ("[4D] {0}" -f $Message) -ForegroundColor Cyan
}

function Get-DockerDesktopExecutable {
    $candidates = @()

    # Current Docker Desktop per-user installations use this location.
    if ($env:LOCALAPPDATA) {
        $candidates += Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\Docker Desktop.exe'
        $candidates += Join-Path $env:LOCALAPPDATA 'Programs\Docker\Docker Desktop.exe'
        $candidates += Join-Path $env:LOCALAPPDATA 'Docker\Docker Desktop.exe'
    }

    # Traditional all-users installation locations.
    if ($env:ProgramFiles) {
        $candidates += Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    }
    if ($env:ProgramW6432) {
        $candidates += Join-Path $env:ProgramW6432 'Docker\Docker\Docker Desktop.exe'
    }
    if (${env:ProgramFiles(x86)}) {
        $candidates += Join-Path ${env:ProgramFiles(x86)} 'Docker\Docker\Docker Desktop.exe'
    }

    # App Paths can resolve custom and future install directories.
    $appPathKeys = @(
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\Docker Desktop.exe',
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\App Paths\Docker Desktop.exe',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\Docker Desktop.exe'
    )
    foreach ($keyPath in $appPathKeys) {
        try {
            $key = Get-Item -LiteralPath $keyPath -ErrorAction SilentlyContinue
            if ($key) {
                $registeredPath = [string]$key.GetValue('')
                if ($registeredPath) {
                    $candidates += $registeredPath.Trim('"')
                }
            }
        }
        catch {
            # Registry discovery is best-effort; direct paths and Start Apps
            # discovery are still available.
        }
    }

    # The uninstall registry records InstallLocation for both per-user and
    # all-users installations, including custom directories.
    $uninstallRoots = @(
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )
    foreach ($root in $uninstallRoots) {
        try {
            $entries = Get-ItemProperty -Path $root -ErrorAction SilentlyContinue |
                Where-Object { $_.DisplayName -like 'Docker Desktop*' }
            foreach ($entry in $entries) {
                if ($entry.InstallLocation) {
                    $candidates += Join-Path ([string]$entry.InstallLocation) 'Docker Desktop.exe'
                }
                if ($entry.DisplayIcon) {
                    $displayIcon = ([string]$entry.DisplayIcon -replace ',\d+$', '').Trim('"')
                    if ($displayIcon) {
                        $candidates += $displayIcon
                    }
                }
            }
        }
        catch {
            # Continue with the remaining discovery methods.
        }
    }

    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    return $null
}

function Start-DockerDesktop {
    param([Parameter(Mandatory = $true)][string]$DockerExe)

    # The privileged service is present only for some installation modes.
    # Starting it is harmless when available and can shorten engine startup.
    try {
        $service = Get-Service -Name 'com.docker.service' -ErrorAction SilentlyContinue
        if ($service -and $service.Status -ne 'Running') {
            Start-Service -Name 'com.docker.service' -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
            if (Test-DockerDaemon -DockerExe $DockerExe) {
                return $true
            }
        }
    }
    catch {
        # Per-user installations intentionally do not require this service.
    }

    $desktopExe = Get-DockerDesktopExecutable
    if ($desktopExe) {
        Write-Step ("Starting Docker Desktop: {0}" -f $desktopExe)
        Start-Process -FilePath $desktopExe | Out-Null
        return $true
    }

    # Store/MSIX or future installations may be discoverable only through the
    # Start menu application registry.
    try {
        $getStartApps = Get-Command Get-StartApps -ErrorAction SilentlyContinue
        if ($getStartApps) {
            $app = Get-StartApps |
                Where-Object { $_.Name -eq 'Docker Desktop' } |
                Select-Object -First 1
            if ($app -and $app.AppID) {
                Write-Step 'Starting Docker Desktop from the Windows Start menu...'
                Start-Process -FilePath 'explorer.exe' -ArgumentList @(
                    "shell:AppsFolder\$($app.AppID)"
                ) | Out-Null
                return $true
            }
        }
    }
    catch {
        # Fall through to installer bootstrap.
    }

    return $false
}

function Confirm-DockerDesktopInstall {
    $message = @"
Docker commands are installed, but no running Docker engine or Docker Desktop application was found.

Download and open the official Docker Desktop installer now?

The installer is downloaded directly from desktop.docker.com. You will review and accept Docker's terms in the Docker Desktop application before the engine starts.
"@

    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        $result = [System.Windows.Forms.MessageBox]::Show(
            $message,
            '4D Quant Research - Docker Desktop required',
            [System.Windows.Forms.MessageBoxButtons]::YesNo,
            [System.Windows.Forms.MessageBoxIcon]::Information,
            [System.Windows.Forms.MessageBoxDefaultButton]::Button1
        )
        return ($result -eq [System.Windows.Forms.DialogResult]::Yes)
    }
    catch {
        Write-Host ''
        Write-Host $message -ForegroundColor Yellow
        $answer = Read-Host 'Download the installer now? [Y/N]'
        return @('y', 'yes') -contains $answer.Trim().ToLowerInvariant()
    }
}

function Install-DockerDesktopInteractive {
    $architecture = [string]$env:PROCESSOR_ARCHITECTURE
    if ($architecture -eq 'ARM64') {
        $installerUrl = 'https://desktop.docker.com/win/main/arm64/Docker%20Desktop%20Installer.exe'
    }
    else {
        $installerUrl = 'https://desktop.docker.com/win/main/amd64/Docker%20Desktop%20Installer.exe'
    }

    $installerPath = Join-Path ([System.IO.Path]::GetTempPath()) 'Docker Desktop Installer.exe'

    Write-Step 'Downloading the official Docker Desktop installer...'
    if (Test-Path -LiteralPath $installerPath) {
        Remove-Item -LiteralPath $installerPath -Force
    }

    try {
        $bits = Get-Command Start-BitsTransfer -ErrorAction SilentlyContinue
        if ($bits) {
            Start-BitsTransfer -Source $installerUrl -Destination $installerPath -DisplayName 'Docker Desktop'
        }
        else {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -Uri $installerUrl -OutFile $installerPath -UseBasicParsing
        }
    }
    catch {
        if (Test-Path -LiteralPath $installerPath) {
            Remove-Item -LiteralPath $installerPath -Force -ErrorAction SilentlyContinue
        }
        Start-Process 'https://docs.docker.com/desktop/setup/install/windows-install/' | Out-Null
        throw ("Unable to download Docker Desktop automatically: {0}" -f $_.Exception.Message)
    }

    $installer = Get-Item -LiteralPath $installerPath
    if ($installer.Length -lt 50MB) {
        Remove-Item -LiteralPath $installerPath -Force -ErrorAction SilentlyContinue
        throw 'The downloaded Docker Desktop installer is unexpectedly small and was not executed.'
    }

    $signature = Get-AuthenticodeSignature -FilePath $installerPath
    if ($signature.Status -ne 'Valid') {
        Remove-Item -LiteralPath $installerPath -Force -ErrorAction SilentlyContinue
        throw ("Docker Desktop installer signature validation failed: {0}" -f $signature.Status)
    }

    Write-Step 'Opening Docker Desktop installer in recommended per-user mode...'
    $process = Start-Process -FilePath $installerPath -Wait -PassThru -ArgumentList @(
        'install',
        '--user'
    )
    if ($process.ExitCode -ne 0) {
        throw ("Docker Desktop installer exited with code {0}." -f $process.ExitCode)
    }

    Remove-Item -LiteralPath $installerPath -Force -ErrorAction SilentlyContinue

    $desktopExe = Get-DockerDesktopExecutable
    if (-not $desktopExe) {
        throw 'Docker Desktop installation finished, but the application was not found. Restart Windows, then double-click START.bat again.'
    }

    Write-Step 'Docker Desktop was installed. Starting it now...'
    Start-Process -FilePath $desktopExe | Out-Null
    return $true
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
    throw 'Docker Desktop did not become ready. Complete any first-run agreement or WSL setup shown by Docker Desktop, then double-click START.bat again.'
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

    $result = Invoke-NativeCommand -FilePath $DockerExe -ArgumentList (@('compose') + $ComposeArgs)
    if ($result.ExitCode -ne 0) {
        throw ("docker compose failed with exit code {0}." -f $result.ExitCode)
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
        Start-Process 'https://docs.docker.com/desktop/setup/install/windows-install/' | Out-Null
        throw 'Docker CLI was not found. Install Docker Desktop, then double-click START.bat again.'
    }

    if (-not (Test-DockerDaemon -DockerExe $DockerExe)) {
        if (Start-DockerDesktop -DockerExe $DockerExe) {
            Wait-ForDocker -DockerExe $DockerExe
        }
        elseif (Confirm-DockerDesktopInstall) {
            [void](Install-DockerDesktopInteractive)
            $DockerExe = Find-DockerCli
            if (-not $DockerExe) {
                throw 'Docker Desktop was installed, but docker.exe could not be found. Restart Windows, then double-click START.bat again.'
            }
            Wait-ForDocker -DockerExe $DockerExe -TimeoutSeconds 600
        }
        else {
            Start-Process 'https://docs.docker.com/desktop/setup/install/windows-install/' | Out-Null
            throw 'Docker Desktop is not installed. Install it once, then double-click START.bat again.'
        }
    }

    $composeVersion = Invoke-NativeCommand -FilePath $DockerExe -ArgumentList @('compose', 'version') -Quiet
    if ($composeVersion.ExitCode -ne 0) {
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

        $workingTreeResult = Invoke-NativeCommand -FilePath $gitCommand.Source -ArgumentList @('status', '--porcelain') -Capture
        if ($workingTreeResult.ExitCode -ne 0) {
            throw 'Unable to inspect the Git working tree.'
        }
        $changedLines = @(
            $workingTreeResult.Output |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
        )
        if ($changedLines.Count -gt 0) {
            throw 'Local file changes were detected. Commit or discard them before automatic update.'
        }

        $pullResult = Invoke-NativeCommand -FilePath $gitCommand.Source -ArgumentList @('pull', '--ff-only', 'origin', 'main')
        if ($pullResult.ExitCode -ne 0) {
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
    [void](Invoke-NativeCommand -FilePath $DockerExe -ArgumentList @('compose', 'ps'))
    Write-Host ''
    [void](Invoke-NativeCommand -FilePath $DockerExe -ArgumentList @('compose', 'logs', '--tail=120', 'migrate', 'api', 'web'))
    throw 'Application startup timed out.'
}
catch {
    Write-Host ''
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}

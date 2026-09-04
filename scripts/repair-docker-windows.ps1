[CmdletBinding()]
param(
    [switch]$NoStartProject,
    [switch]$NonInteractive,
    [switch]$ResumeAfterRestart
)

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Quote-ProcessArgument {
    param([Parameter(Mandatory = $true)][string]$Value)
    if ($Value -notmatch '[\s"]') {
        return $Value
    }
    return '"' + ($Value -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

if (-not (Test-IsAdministrator)) {
    $arguments = @(
        '-NoLogo',
        '-NoProfile',
        '-ExecutionPolicy',
        'Bypass',
        '-File',
        (Quote-ProcessArgument -Value $PSCommandPath)
    )
    if ($NoStartProject) { $arguments += '-NoStartProject' }
    if ($NonInteractive) { $arguments += '-NonInteractive' }
    if ($ResumeAfterRestart) { $arguments += '-ResumeAfterRestart' }

    try {
        Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList ($arguments -join ' ') | Out-Null
        exit 0
    }
    catch {
        Write-Host 'Administrator permission is required to repair WSL and Docker Desktop.' -ForegroundColor Red
        exit 1
    }
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $ProjectRoot
$DiagnosticsDir = Join-Path $ProjectRoot 'diagnostics'
if (-not (Test-Path -LiteralPath $DiagnosticsDir)) {
    New-Item -ItemType Directory -Path $DiagnosticsDir -Force | Out-Null
}
$Timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$TranscriptPath = Join-Path $DiagnosticsDir ("docker-repair-{0}.log" -f $Timestamp)
$SummaryPath = Join-Path $DiagnosticsDir 'docker-repair-latest.txt'
$RestartRequired = $false
$FatalBlocker = $false
$FailureReasons = New-Object System.Collections.Generic.List[string]
$CollectedText = New-Object System.Text.StringBuilder

try {
    Start-Transcript -LiteralPath $TranscriptPath -Force | Out-Null
}
catch {
    Write-Host ("Unable to start transcript: {0}" -f $_.Exception.Message) -ForegroundColor Yellow
}

function Write-Step {
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Host ("[4D] {0}" -f $Message) -ForegroundColor Cyan
}

function Write-Result {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string]$Value,
        [ConsoleColor]$Color = [ConsoleColor]::Gray
    )
    Write-Host ("  {0}: {1}" -f $Label, $Value) -ForegroundColor $Color
}

function Invoke-Native {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [switch]$Quiet,
        [switch]$Capture
    )

    $previousPreference = $ErrorActionPreference
    $output = @()
    $exitCode = 1
    try {
        $ErrorActionPreference = 'Continue'
        if ($Quiet) {
            & $FilePath @ArgumentList *> $null
        }
        else {
            $output = @(
                & $FilePath @ArgumentList 2>&1 |
                    ForEach-Object { $_.ToString() }
            )
            if (-not $Capture) {
                $output | ForEach-Object { Write-Host $_ }
            }
        }
        if ($null -ne $LASTEXITCODE) {
            $exitCode = [int]$LASTEXITCODE
        }
        elseif ($?) {
            $exitCode = 0
        }
    }
    catch {
        $output += $_.Exception.Message
        $exitCode = 1
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }

    if ($output.Count -gt 0) {
        [void]$CollectedText.AppendLine(($output -join "`n"))
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = $output
    }
}

function Add-FailureReason {
    param([Parameter(Mandatory = $true)][string]$Reason)
    if (-not $FailureReasons.Contains($Reason)) {
        [void]$FailureReasons.Add($Reason)
    }
}

function Get-DockerDesktopExecutable {
    $candidates = New-Object System.Collections.Generic.List[string]

    if ($env:LOCALAPPDATA) {
        [void]$candidates.Add((Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\Docker Desktop.exe'))
        [void]$candidates.Add((Join-Path $env:LOCALAPPDATA 'Programs\Docker\Docker Desktop.exe'))
        [void]$candidates.Add((Join-Path $env:LOCALAPPDATA 'Docker\Docker Desktop.exe'))
    }
    if ($env:ProgramFiles) {
        [void]$candidates.Add((Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'))
    }
    if ($env:ProgramW6432) {
        [void]$candidates.Add((Join-Path $env:ProgramW6432 'Docker\Docker\Docker Desktop.exe'))
    }
    if (${env:ProgramFiles(x86)}) {
        [void]$candidates.Add((Join-Path ${env:ProgramFiles(x86)} 'Docker\Docker\Docker Desktop.exe'))
    }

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
                if (-not [string]::IsNullOrWhiteSpace($registeredPath)) {
                    [void]$candidates.Add($registeredPath.Trim('"'))
                }
            }
        }
        catch {
        }
    }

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
                    [void]$candidates.Add((Join-Path ([string]$entry.InstallLocation) 'Docker Desktop.exe'))
                }
                if ($entry.DisplayIcon) {
                    $displayIcon = ([string]$entry.DisplayIcon -replace ',\d+$', '').Trim('"')
                    if ($displayIcon) {
                        [void]$candidates.Add($displayIcon)
                    }
                }
            }
        }
        catch {
        }
    }

    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

function Get-DockerCli {
    $command = Get-Command docker.exe -ErrorAction SilentlyContinue
    if (-not $command) {
        $command = Get-Command docker -ErrorAction SilentlyContinue
    }
    if ($command) {
        return $command.Source
    }

    $paths = @()
    if ($env:LOCALAPPDATA) {
        $paths += Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe'
        $paths += Join-Path $env:LOCALAPPDATA 'Docker\resources\bin\docker.exe'
    }
    if ($env:ProgramFiles) {
        $paths += Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
    }
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            return (Resolve-Path -LiteralPath $path).Path
        }
    }
    return $null
}

function Get-DockerDiagnoseExecutable {
    $paths = @()
    if ($env:LOCALAPPDATA) {
        $paths += Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\com.docker.diagnose.exe'
        $paths += Join-Path $env:LOCALAPPDATA 'Docker\resources\com.docker.diagnose.exe'
    }
    if ($env:ProgramFiles) {
        $paths += Join-Path $env:ProgramFiles 'Docker\Docker\resources\com.docker.diagnose.exe'
    }
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            return (Resolve-Path -LiteralPath $path).Path
        }
    }
    return $null
}

function Test-DockerEngine {
    param([Parameter(Mandatory = $true)][string]$DockerExe)

    $result = Invoke-Native -FilePath $DockerExe -ArgumentList @('info', '--format', '{{.ServerVersion}}') -Capture
    if ($result.ExitCode -eq 0) {
        return $true
    }

    $desktopContext = Invoke-Native -FilePath $DockerExe -ArgumentList @('--context', 'desktop-linux', 'info', '--format', '{{.ServerVersion}}') -Capture
    if ($desktopContext.ExitCode -eq 0) {
        Write-Step 'Docker engine is running; switching CLI context to desktop-linux.'
        [void](Invoke-Native -FilePath $DockerExe -ArgumentList @('context', 'use', 'desktop-linux') -Capture)
        return $true
    }
    return $false
}

function Get-OptionalFeatureStateSafe {
    param([Parameter(Mandatory = $true)][string]$FeatureName)
    try {
        $feature = Get-WindowsOptionalFeature -Online -FeatureName $FeatureName -ErrorAction Stop
        return [string]$feature.State
    }
    catch {
        return 'Unknown'
    }
}

function Enable-RequiredFeature {
    param([Parameter(Mandatory = $true)][string]$FeatureName)

    $state = Get-OptionalFeatureStateSafe -FeatureName $FeatureName
    Write-Result -Label $FeatureName -Value $state
    if ($state -eq 'Enabled') {
        return
    }
    if ($state -eq 'EnablePending') {
        $script:RestartRequired = $true
        return
    }

    Write-Step ("Enabling Windows feature: {0}" -f $FeatureName)
    try {
        $result = Enable-WindowsOptionalFeature -Online -FeatureName $FeatureName -All -NoRestart -ErrorAction Stop
        if ($result.RestartNeeded) {
            $script:RestartRequired = $true
        }
        $newState = Get-OptionalFeatureStateSafe -FeatureName $FeatureName
        Write-Result -Label ("{0} after repair" -f $FeatureName) -Value $newState -Color Green
        if ($newState -ne 'Enabled') {
            $script:RestartRequired = $true
        }
    }
    catch {
        Add-FailureReason ("Unable to enable Windows feature {0}: {1}" -f $FeatureName, $_.Exception.Message)
        $script:FatalBlocker = $true
    }
}

function Start-ServiceSafe {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [switch]$Restart,
        [switch]$SetAutomatic
    )

    $service = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if (-not $service) {
        Write-Result -Label ("Service {0}" -f $Name) -Value 'not installed'
        return
    }

    try {
        if ($SetAutomatic) {
            Set-Service -Name $Name -StartupType Automatic -ErrorAction Stop
        }
        if ($Restart -and $service.Status -eq 'Running') {
            Restart-Service -Name $Name -Force -ErrorAction Stop
        }
        elseif ($service.Status -ne 'Running') {
            Start-Service -Name $Name -ErrorAction Stop
        }
        $service.Refresh()
        Write-Result -Label ("Service {0}" -f $Name) -Value ([string]$service.Status) -Color Green
    }
    catch {
        Add-FailureReason ("Service {0} could not be started: {1}" -f $Name, $_.Exception.Message)
        Write-Result -Label ("Service {0}" -f $Name) -Value 'failed to start' -Color Yellow
    }
}

function Stop-DockerProcesses {
    $processNames = @(
        'Docker Desktop',
        'com.docker.backend',
        'com.docker.build',
        'com.docker.proxy',
        'com.docker.extensions',
        'vpnkit'
    )
    foreach ($name in $processNames) {
        Get-Process -Name $name -ErrorAction SilentlyContinue |
            Stop-Process -Force -ErrorAction SilentlyContinue
    }
}

function Wait-ForDockerEngine {
    param(
        [Parameter(Mandatory = $true)][string]$DockerExe,
        [int]$TimeoutSeconds = 360
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-DockerEngine -DockerExe $DockerExe) {
            Write-Progress -Activity 'Starting Docker Desktop' -Completed
            return $true
        }
        $remaining = [Math]::Max(0, [int]($deadline - (Get-Date)).TotalSeconds)
        $percent = [Math]::Min(99, [int](100 * ($TimeoutSeconds - $remaining) / $TimeoutSeconds))
        Write-Progress -Activity 'Starting Docker Desktop' -Status ("Waiting for Linux engine; {0}s remaining" -f $remaining) -PercentComplete $percent
        Start-Sleep -Seconds 5
    }
    Write-Progress -Activity 'Starting Docker Desktop' -Completed
    return $false
}

function Append-LogTail {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [int]$Lines = 120
    )
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return
    }
    Write-Host ("--- {0} ---" -f $Path)
    try {
        $content = Get-Content -LiteralPath $Path -Tail $Lines -ErrorAction Stop
        $content | ForEach-Object { Write-Host $_ }
        [void]$CollectedText.AppendLine(($content -join "`n"))
    }
    catch {
        Write-Host ("Unable to read log: {0}" -f $_.Exception.Message)
    }
}

function Get-RootCauseSummary {
    param(
        [bool]$VirtualizationEnabled,
        [int]$WindowsBuild,
        [string]$WindowsCaption
    )

    if ($WindowsCaption -match 'Server') {
        return 'UNSUPPORTED_OS: Docker Desktop is not supported on Windows Server.'
    }
    if ($WindowsCaption -match 'Windows 10' -and $WindowsBuild -lt 19045) {
        return 'WINDOWS_TOO_OLD: Update Windows 10 to 22H2 build 19045 or later.'
    }
    if ($WindowsCaption -match 'Windows 11' -and $WindowsBuild -lt 22631) {
        return 'WINDOWS_TOO_OLD: Update Windows 11 to 23H2 build 22631 or later.'
    }
    if (-not $VirtualizationEnabled) {
        return 'BIOS_VIRTUALIZATION_DISABLED: Enable Intel VT-x/VT-d or AMD SVM in BIOS/UEFI.'
    }
    if ($script:RestartRequired) {
        return 'RESTART_REQUIRED: WSL or Virtual Machine Platform was enabled/changed and Windows must restart.'
    }

    $text = $CollectedText.ToString()
    if ($text -match '(?i)0x80370102|HCS_E_HYPERV_NOT_INSTALLED|required feature is not installed|virtualization.+disabled') {
        return 'VIRTUALIZATION_PLATFORM_ERROR: WSL VM could not start. Check BIOS virtualization and Virtual Machine Platform.'
    }
    if ($text -match '(?i)0x800701bc|WSL 2 requires an update|kernel component.+update') {
        return 'WSL_KERNEL_OUTDATED: Run wsl --update, restart WSL, then start Docker Desktop.'
    }
    if ($text -match '(?i)0x80070005|access is denied|permission denied') {
        return 'PERMISSION_ERROR: Docker Desktop or WSL was blocked by Windows permissions/security software.'
    }
    if ($text -match '(?i)0x8007000e|not enough memory|out of memory') {
        return 'INSUFFICIENT_MEMORY: Close large applications and ensure at least 8 GB RAM is available.'
    }
    if ($text -match '(?i)corrupt|ERROR_FILE_CORRUPT|MountVhd.+fail|vhdx.+error') {
        return 'DOCKER_DATA_DISK_ERROR: Docker WSL virtual disk may be damaged. Back up docker_data.vhdx before reset/reinstall.'
    }
    if ($text -match '(?i)terms|agreement|subscription service agreement|accept') {
        return 'FIRST_RUN_AGREEMENT_PENDING: Open Docker Desktop and accept the displayed terms.'
    }
    if ($text -match '(?i)hns|host network service|networking.+failed|vpnkit.+failed') {
        return 'WINDOWS_NETWORK_BACKEND_ERROR: HNS/Docker networking did not initialize.'
    }
    return 'ENGINE_START_FAILED: Docker Desktop was found, but the Linux engine did not become ready. Review the generated diagnostic log.'
}

function Write-SummaryFile {
    param(
        [Parameter(Mandatory = $true)][string]$RootCause,
        [Parameter(Mandatory = $true)][string]$Status
    )

    $lines = @(
        '4D Quant Research - Docker repair summary',
        ("Time: {0}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')),
        ("Status: {0}" -f $Status),
        ("Root cause: {0}" -f $RootCause),
        ("Detailed log: {0}" -f $TranscriptPath)
    )
    if ($FailureReasons.Count -gt 0) {
        $lines += 'Additional findings:'
        $lines += $FailureReasons | ForEach-Object { "- $_" }
    }
    [System.IO.File]::WriteAllLines($SummaryPath, $lines, [System.Text.UTF8Encoding]::new($true))
}

function Register-ResumeAfterRestart {
    $command = 'powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "{0}" -ResumeAfterRestart' -f $PSCommandPath
    if ($NoStartProject) {
        $command += ' -NoStartProject'
    }
    try {
        New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name '4D-DockerRepair' -PropertyType String -Value $command -Force | Out-Null
        return $true
    }
    catch {
        Add-FailureReason ("Unable to register automatic resume after restart: {0}" -f $_.Exception.Message)
        return $false
    }
}

$DockerExe = $null
$DockerDesktopExe = $null
$WindowsCaption = 'Unknown Windows'
$WindowsBuild = 0
$VirtualizationEnabled = $false
$RootCause = 'UNKNOWN'
$Succeeded = $false

try {
    Write-Step ("Repair project: {0}" -f $ProjectRoot)
    Write-Step ("Diagnostic log: {0}" -f $TranscriptPath)

    Write-Step 'Checking Windows and hardware requirements...'
    try {
        $os = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop
        $WindowsCaption = [string]$os.Caption
        [void][int]::TryParse([string]$os.BuildNumber, [ref]$WindowsBuild)
        Write-Result -Label 'Operating system' -Value ("{0} (build {1})" -f $WindowsCaption, $WindowsBuild)

        if ($WindowsCaption -match 'Server') {
            Add-FailureReason 'Docker Desktop does not support Windows Server editions.'
            $FatalBlocker = $true
        }
        elseif ($WindowsCaption -match 'Windows 10' -and $WindowsBuild -lt 19045) {
            Add-FailureReason 'Windows 10 must be updated to 22H2 build 19045 or later.'
            $FatalBlocker = $true
        }
        elseif ($WindowsCaption -match 'Windows 11' -and $WindowsBuild -lt 22631) {
            Add-FailureReason 'Windows 11 must be updated to 23H2 build 22631 or later.'
            $FatalBlocker = $true
        }
    }
    catch {
        Add-FailureReason ("Unable to read Windows version: {0}" -f $_.Exception.Message)
    }

    try {
        $computer = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
        $ramGb = [Math]::Round([double]$computer.TotalPhysicalMemory / 1GB, 1)
        Write-Result -Label 'Installed RAM' -Value ("{0} GB" -f $ramGb)
        if ($ramGb -lt 8) {
            Add-FailureReason 'Docker Desktop officially requires at least 8 GB RAM.'
        }
    }
    catch {
    }

    try {
        $processor = Get-CimInstance Win32_Processor -ErrorAction Stop | Select-Object -First 1
        $VirtualizationEnabled = [bool]$processor.VirtualizationFirmwareEnabled
        $slat = [bool]$processor.SecondLevelAddressTranslationExtensions
        Write-Result -Label 'BIOS virtualization' -Value $(if ($VirtualizationEnabled) { 'enabled' } else { 'disabled or unavailable' }) -Color $(if ($VirtualizationEnabled) { 'Green' } else { 'Red' })
        Write-Result -Label 'SLAT support' -Value $(if ($slat) { 'available' } else { 'not available' })
        if (-not $VirtualizationEnabled) {
            Add-FailureReason 'Hardware virtualization is disabled in BIOS/UEFI.'
            $FatalBlocker = $true
        }
        if (-not $slat) {
            Add-FailureReason 'The processor does not report SLAT support, which WSL 2 requires.'
            $FatalBlocker = $true
        }
    }
    catch {
        Add-FailureReason ("Unable to verify BIOS virtualization: {0}" -f $_.Exception.Message)
    }

    try {
        $drive = Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='{0}'" -f $env:SystemDrive) -ErrorAction Stop
        $freeGb = [Math]::Round([double]$drive.FreeSpace / 1GB, 1)
        Write-Result -Label 'Free system disk' -Value ("{0} GB" -f $freeGb)
        if ($freeGb -lt 10) {
            Add-FailureReason 'Less than 10 GB is free on the Windows system drive.'
        }
    }
    catch {
    }

    Write-Step 'Checking required Windows features...'
    Enable-RequiredFeature -FeatureName 'Microsoft-Windows-Subsystem-Linux'
    Enable-RequiredFeature -FeatureName 'VirtualMachinePlatform'

    Write-Step 'Ensuring the Windows hypervisor and required services can start...'
    $bcdResult = Invoke-Native -FilePath 'bcdedit.exe' -ArgumentList @('/set', 'hypervisorlaunchtype', 'auto') -Capture
    if ($bcdResult.ExitCode -ne 0) {
        Add-FailureReason 'Unable to set hypervisorlaunchtype=auto.'
    }
    Start-ServiceSafe -Name 'LanmanServer' -SetAutomatic

    if ($FatalBlocker) {
        $RootCause = Get-RootCauseSummary -VirtualizationEnabled $VirtualizationEnabled -WindowsBuild $WindowsBuild -WindowsCaption $WindowsCaption
        throw $RootCause
    }

    if ($RestartRequired) {
        $RootCause = Get-RootCauseSummary -VirtualizationEnabled $VirtualizationEnabled -WindowsBuild $WindowsBuild -WindowsCaption $WindowsCaption
        Write-SummaryFile -RootCause $RootCause -Status 'RESTART_REQUIRED'
        Write-Host ''
        Write-Host 'Windows features were repaired, but one more restart is required.' -ForegroundColor Yellow

        if (-not $NonInteractive) {
            $answer = Read-Host 'Restart Windows now and continue repair automatically after sign-in? [Y/N]'
            if (@('y', 'yes') -contains $answer.Trim().ToLowerInvariant()) {
                if (Register-ResumeAfterRestart) {
                    Write-Step 'Restarting Windows in 10 seconds. Save any open work now.'
                    shutdown.exe /r /t 10 /c "Docker Desktop repair requires one restart."
                    exit 0
                }
            }
        }
        throw 'Restart Windows, then double-click REPAIR_DOCKER.bat again.'
    }

    Write-Step 'Checking and updating WSL...'
    $WslExe = (Get-Command wsl.exe -ErrorAction SilentlyContinue).Source
    if (-not $WslExe) {
        Add-FailureReason 'wsl.exe is missing even though the Windows feature is enabled.'
        $RootCause = 'WSL_NOT_INSTALLED: Install or update WSL, restart Windows, then rerun this repair.'
        throw $RootCause
    }

    $wslVersion = Invoke-Native -FilePath $WslExe -ArgumentList @('--version') -Capture
    Write-Result -Label 'WSL version command' -Value $(if ($wslVersion.ExitCode -eq 0) { 'available' } else { 'legacy/inbox WSL detected' })

    $wslUpdate = Invoke-Native -FilePath $WslExe -ArgumentList @('--update', '--web-download') -Capture
    if ($wslUpdate.ExitCode -ne 0) {
        $wslUpdate = Invoke-Native -FilePath $WslExe -ArgumentList @('--update') -Capture
    }
    if ($wslUpdate.ExitCode -ne 0) {
        Add-FailureReason 'WSL update did not complete. Microsoft Store/network policy may be blocking it.'
    }

    [void](Invoke-Native -FilePath $WslExe -ArgumentList @('--set-default-version', '2') -Capture)

    Write-Step 'Stopping stale Docker and WSL processes...'
    $DockerExe = Get-DockerCli
    if ($DockerExe) {
        [void](Invoke-Native -FilePath $DockerExe -ArgumentList @('desktop', 'stop', '--timeout', '30') -Capture)
    }
    Stop-DockerProcesses
    [void](Invoke-Native -FilePath $WslExe -ArgumentList @('--terminate', 'docker-desktop') -Capture)
    [void](Invoke-Native -FilePath $WslExe -ArgumentList @('--shutdown') -Capture)
    Start-Sleep -Seconds 3

    Start-ServiceSafe -Name 'WslService' -Restart
    Start-ServiceSafe -Name 'LxssManager' -Restart
    Start-ServiceSafe -Name 'vmcompute' -Restart
    Start-ServiceSafe -Name 'hns' -Restart
    Start-ServiceSafe -Name 'com.docker.service' -Restart

    $env:DOCKER_HOST = $null
    $env:DOCKER_CONTEXT = $null
    $DockerDesktopExe = Get-DockerDesktopExecutable
    $DockerExe = Get-DockerCli

    Write-Result -Label 'Docker Desktop executable' -Value $(if ($DockerDesktopExe) { $DockerDesktopExe } else { 'not found' }) -Color $(if ($DockerDesktopExe) { 'Green' } else { 'Red' })
    Write-Result -Label 'Docker CLI' -Value $(if ($DockerExe) { $DockerExe } else { 'not found' }) -Color $(if ($DockerExe) { 'Green' } else { 'Red' })

    if (-not $DockerDesktopExe) {
        $RootCause = 'DOCKER_DESKTOP_NOT_INSTALLED: Only Docker CLI was found. Install Docker Desktop, not standalone docker.exe.'
        Add-FailureReason $RootCause
        Start-Process 'https://docs.docker.com/desktop/setup/install/windows-install/' | Out-Null
        throw $RootCause
    }
    if (-not $DockerExe) {
        $RootCause = 'DOCKER_CLI_NOT_FOUND: Repair or reinstall Docker Desktop.'
        Add-FailureReason $RootCause
        throw $RootCause
    }

    Write-Step 'Starting Docker Desktop and the Linux container engine...'
    $desktopCli = Invoke-Native -FilePath $DockerExe -ArgumentList @('desktop', 'version') -Capture
    if ($desktopCli.ExitCode -eq 0) {
        [void](Invoke-Native -FilePath $DockerExe -ArgumentList @('desktop', 'start', '--detach') -Capture)
    }
    else {
        Start-Process -FilePath $DockerDesktopExe | Out-Null
    }

    if (-not (Wait-ForDockerEngine -DockerExe $DockerExe -TimeoutSeconds 360)) {
        Write-Step 'Docker engine did not start; collecting local diagnostics...'
        $diagnoseExe = Get-DockerDiagnoseExecutable
        if ($diagnoseExe) {
            [void](Invoke-Native -FilePath $diagnoseExe -ArgumentList @('check') -Capture)
        }
        [void](Invoke-Native -FilePath $DockerExe -ArgumentList @('desktop', 'status') -Capture)
        [void](Invoke-Native -FilePath $DockerExe -ArgumentList @('desktop', 'logs', '--since', '15m') -Capture)
        [void](Invoke-Native -FilePath $WslExe -ArgumentList @('--status') -Capture)
        [void](Invoke-Native -FilePath $WslExe -ArgumentList @('--list', '--verbose') -Capture)

        $logPaths = @()
        if ($env:LOCALAPPDATA) {
            $logPaths += Join-Path $env:LOCALAPPDATA 'Docker\log\vm\init.log'
            $logPaths += Join-Path $env:LOCALAPPDATA 'Docker\log\host\com.docker.backend.exe.log'
            $logPaths += Join-Path $env:LOCALAPPDATA 'Docker\log\host\Docker Desktop.exe.log'
        }
        if ($env:APPDATA) {
            $logPaths += Join-Path $env:APPDATA 'Docker\log\host\com.docker.backend.exe.log'
            $logPaths += Join-Path $env:APPDATA 'Docker\log\host\Docker Desktop.exe.log'
        }
        foreach ($logPath in $logPaths) {
            Append-LogTail -Path $logPath -Lines 160
        }

        $RootCause = Get-RootCauseSummary -VirtualizationEnabled $VirtualizationEnabled -WindowsBuild $WindowsBuild -WindowsCaption $WindowsCaption
        throw $RootCause
    }

    Write-Step 'Docker Desktop is healthy.'
    $versionResult = Invoke-Native -FilePath $DockerExe -ArgumentList @('version') -Capture
    $composeResult = Invoke-Native -FilePath $DockerExe -ArgumentList @('compose', 'version') -Capture
    if ($versionResult.ExitCode -ne 0 -or $composeResult.ExitCode -ne 0) {
        $RootCause = 'DOCKER_COMPONENT_ERROR: Engine started, but Docker CLI or Compose is incomplete.'
        throw $RootCause
    }

    $RootCause = 'REPAIRED: Docker Desktop, WSL 2, and the Linux engine are running.'
    $Succeeded = $true
    Write-SummaryFile -RootCause $RootCause -Status 'SUCCESS'
    Write-Host ''
    Write-Host 'Docker Desktop repair completed successfully.' -ForegroundColor Green
    Write-Host ("Report: {0}" -f $SummaryPath)

    if (-not $NoStartProject) {
        $startBat = Join-Path $ProjectRoot 'START.bat'
        if (Test-Path -LiteralPath $startBat) {
            Write-Step 'Starting the 4D Quant Research application...'
            Start-Process -FilePath $startBat | Out-Null
        }
    }
}
catch {
    if ($RootCause -eq 'UNKNOWN') {
        $RootCause = Get-RootCauseSummary -VirtualizationEnabled $VirtualizationEnabled -WindowsBuild $WindowsBuild -WindowsCaption $WindowsCaption
    }
    Add-FailureReason ([string]$_.Exception.Message)
    Write-SummaryFile -RootCause $RootCause -Status 'FAILED'

    Write-Host ''
    Write-Host 'Docker Desktop repair did not complete.' -ForegroundColor Red
    Write-Host ("Detected cause: {0}" -f $RootCause) -ForegroundColor Yellow
    Write-Host ("Summary: {0}" -f $SummaryPath)
    Write-Host ("Detailed log: {0}" -f $TranscriptPath)

    if ($RootCause -match '^BIOS_VIRTUALIZATION_DISABLED') {
        Write-Host ''
        Write-Host 'Open BIOS/UEFI and enable Intel Virtualization Technology (VT-x/VT-d) or AMD SVM Mode.' -ForegroundColor Yellow
    }
    elseif ($RootCause -match '^FIRST_RUN_AGREEMENT_PENDING') {
        Write-Host ''
        Write-Host 'Open Docker Desktop and click Accept, then run REPAIR_DOCKER.bat again.' -ForegroundColor Yellow
    }
    elseif ($RootCause -match '^DOCKER_DATA_DISK_ERROR') {
        $vhdx = Join-Path $env:LOCALAPPDATA 'Docker\wsl\data\docker_data.vhdx'
        Write-Host ''
        Write-Host 'Do not reset or reinstall before backing up this file:' -ForegroundColor Yellow
        Write-Host $vhdx
    }
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}

if ($Succeeded) {
    exit 0
}
exit 1

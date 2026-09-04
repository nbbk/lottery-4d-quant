Set-StrictMode -Version 2.0

function Invoke-NativeCommand {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [switch]$Quiet,
        [switch]$Capture
    )

    if ($Quiet -and $Capture) {
        throw 'Quiet and Capture cannot be used together.'
    }

    $previousErrorActionPreference = $ErrorActionPreference
    $output = @()
    $exitCode = 1

    try {
        # Windows PowerShell 5.1 can turn a native program's stderr into a
        # terminating NativeCommandError when the caller uses Stop. Docker and
        # Git routinely write normal progress to stderr, so handle their exit
        # codes explicitly instead.
        $ErrorActionPreference = 'Continue'

        if ($Quiet) {
            & $FilePath @ArgumentList *> $null
        }
        elseif ($Capture) {
            $output = @(
                & $FilePath @ArgumentList 2>&1 |
                    ForEach-Object { $_.ToString() }
            )
        }
        else {
            & $FilePath @ArgumentList 2>&1 |
                ForEach-Object { Write-Host $_ }
        }

        if ($null -ne $LASTEXITCODE) {
            $exitCode = [int]$LASTEXITCODE
        }
    }
    finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = $output
    }
}

function Find-DockerCli {
    $command = Get-Command docker.exe -ErrorAction SilentlyContinue
    if (-not $command) {
        $command = Get-Command docker -ErrorAction SilentlyContinue
    }
    if ($command) {
        return $command.Source
    }

    $candidates = @()
    if ($env:ProgramFiles) {
        $candidates += Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
    }
    if ($env:LOCALAPPDATA) {
        $candidates += Join-Path $env:LOCALAPPDATA 'Docker\resources\bin\docker.exe'
    }

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }

    return $null
}

function Test-DockerDaemon {
    param([Parameter(Mandatory = $true)][string]$DockerExe)

    $result = Invoke-NativeCommand -FilePath $DockerExe -ArgumentList @('info') -Quiet
    return ($result.ExitCode -eq 0)
}

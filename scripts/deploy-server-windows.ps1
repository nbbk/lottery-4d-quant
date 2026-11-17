[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
. (Join-Path $PSScriptRoot 'windows-common.ps1')

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $ProjectRoot

function Read-WithDefault {
    param([string]$Prompt, [string]$Default)
    $value = Read-Host ("{0} [{1}]" -f $Prompt, $Default)
    if ([string]::IsNullOrWhiteSpace($value)) { return $Default }
    return $value.Trim()
}

function Invoke-InteractiveNative {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList
    )
    $previous = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $FilePath @ArgumentList
        $code = if ($null -eq $LASTEXITCODE) { 1 } else { [int]$LASTEXITCODE }
    }
    finally {
        $ErrorActionPreference = $previous
    }
    if ($code -ne 0) {
        throw ("{0} exited with code {1}." -f $FilePath, $code)
    }
}

$ssh = Get-Command ssh.exe -ErrorAction SilentlyContinue
$scp = Get-Command scp.exe -ErrorAction SilentlyContinue
$tar = Get-Command tar.exe -ErrorAction SilentlyContinue
if (-not $ssh -or -not $scp -or -not $tar) {
    throw 'Windows OpenSSH Client and tar.exe are required. Install OpenSSH Client from Windows Optional Features, then run again.'
}

Write-Host '[4D] Remote server deployment' -ForegroundColor Cyan
Write-Host 'This uploads the current project to the server. Docker Desktop is not used.'
Write-Host ''

$hostName = Read-WithDefault -Prompt 'Server IP or hostname' -Default '38.60.195.165'
$userName = Read-WithDefault -Prompt 'SSH user' -Default 'root'
$portText = Read-WithDefault -Prompt 'SSH port' -Default '22'
$domain = Read-WithDefault -Prompt 'Preferred public domain' -Default 'quant.930327.xyz'

if ($hostName -notmatch '^[A-Za-z0-9.-]+$') { throw 'Server hostname contains unsupported characters.' }
if ($userName -notmatch '^[A-Za-z0-9._-]+$') { throw 'SSH username contains unsupported characters.' }
$port = 0
if (-not [int]::TryParse($portText, [ref]$port) -or $port -lt 1 -or $port -gt 65535) { throw 'SSH port is invalid.' }
if ($domain -notmatch '^[A-Za-z0-9.-]+$') { throw 'Domain contains unsupported characters.' }

# 服务器上已有 .env 时 install.sh 默认保留旧域名/旧模式；想换域名或换
# 模式必须显式重配，否则新填的值会被静默忽略（以前这里没有入口）。
$reconfigureAnswer = Read-Host 'Reconfigure domain/mode on the server even if it already has a .env? [y/N]'
$reconfigureArgs = ''
if ($reconfigureAnswer -match '^[Yy]') { $reconfigureArgs = ' --reconfigure' }

$archive = Join-Path ([System.IO.Path]::GetTempPath()) ("lottery-4d-quant-{0}.tar.gz" -f [Guid]::NewGuid().ToString('N'))
$remoteArchive = '/tmp/lottery-4d-quant-deploy.tar.gz'
$remote = "${userName}@${hostName}"

try {
    Write-Host '[4D] Creating deployment archive...' -ForegroundColor Cyan
    $tarArgs = @(
        '-czf', $archive,
        '--exclude=.git',
        '--exclude=.env',
        '--exclude=frontend/node_modules',
        '--exclude=diagnostics',
        '--exclude=backups',
        '--exclude=data/raw',
        '--exclude=data/exports',
        '-C', $ProjectRoot,
        '.'
    )
    $tarResult = Invoke-NativeCommand -FilePath $tar.Source -ArgumentList $tarArgs
    if ($tarResult.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $archive)) {
        throw 'Unable to create the deployment archive.'
    }

    Write-Host '[4D] Uploading to the server. Enter the SSH password when prompted...' -ForegroundColor Cyan
    Invoke-InteractiveNative -FilePath $scp.Source -ArgumentList @('-P', [string]$port, $archive, "${remote}:${remoteArchive}")

    $remoteCommand = @"
set -e
if [ "`$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
`$SUDO mkdir -p /opt/lottery-4d-quant
`$SUDO tar -xzf $remoteArchive -C /opt/lottery-4d-quant
`$SUDO rm -f $remoteArchive
`$SUDO chmod +x /opt/lottery-4d-quant/deploy/server/*.sh
cd /opt/lottery-4d-quant
DEFAULT_APP_DOMAIN='$domain' `$SUDO -E bash deploy/server/install.sh$reconfigureArgs
"@

    Write-Host '[4D] Starting the remote installer...' -ForegroundColor Cyan
    Invoke-InteractiveNative -FilePath $ssh.Source -ArgumentList @('-tt', '-p', [string]$port, $remote, $remoteCommand)

    Write-Host ''
    Write-Host 'Remote deployment finished.' -ForegroundColor Green
    Write-Host ("Server files: {0}" -f '/opt/lottery-4d-quant')
    Write-Host 'Run this same file again whenever you want to upload and redeploy the newest local code.'
}
finally {
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
}

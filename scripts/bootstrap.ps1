$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (Test-Path '.env') {
    Write-Host '.env already exists; nothing changed.'
    exit 0
}

function New-HexSecret([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

function New-UrlSafeSecret([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

$postgresPassword = New-HexSecret 24
$adminApiKey = New-UrlSafeSecret 36

$content = @"
APP_ENV=production
POSTGRES_DB=lottery_quant
POSTGRES_USER=lottery
POSTGRES_PASSWORD=$postgresPassword
DATABASE_URL=postgresql+psycopg://lottery:${postgresPassword}@db:5432/lottery_quant
ADMIN_API_KEY=$adminApiKey
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8080,http://127.0.0.1:8080
WEB_BIND_ADDRESS=127.0.0.1
WEB_PORT=8080
LOCAL_AUTO_AUTH=true
VITE_API_BASE_URL=/api/v1
LOG_LEVEL=INFO
COLLECTOR_PAGE_SIZE=100
COLLECTOR_PAGE_DELAY_SECONDS=0.6
COLLECTOR_TIMEOUT_SECONDS=25
COLLECTOR_MAX_RETRIES=4
COLLECTOR_HARD_MAX_PAGES=1000
SCHEDULER_HOUR=10
SCHEDULER_MINUTE=0
SCHEDULER_RECENT_PAGES=3
WORKER_POLL_SECONDS=2
BACKTEST_COMMIT_EVERY=20
BACKTEST_HARD_MAX_TARGETS=20000
"@

[System.IO.File]::WriteAllText(
    (Join-Path (Get-Location) '.env'),
    $content,
    [System.Text.UTF8Encoding]::new($false)
)

Write-Host '.env created with random PostgreSQL and admin API secrets.'
Write-Host 'Local one-click mode is enabled on 127.0.0.1 only.'

param(
    [string]$Owner = 'nbbk',
    [string]$Repository = 'lottery-4d-quant',
    [ValidateSet('private', 'public', 'internal')]
    [string]$Visibility = 'private'
)

$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

foreach ($command in @('git', 'gh')) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$command is required. Install Git and GitHub CLI first."
    }
}

gh auth status | Out-Host

if (-not (Test-Path '.git')) {
    git init -b main
}

if (-not (git config --get user.name)) {
    $login = (gh api user --jq '.login').Trim()
    git config user.name $login
}
if (-not (git config --get user.email)) {
    $login = (gh api user --jq '.login').Trim()
    git config user.email "$login@users.noreply.github.com"
}

git add --all
git rev-parse --verify HEAD *> $null
$hasHead = ($LASTEXITCODE -eq 0)
if (-not $hasHead) {
    git commit -m 'feat: initialize PostgreSQL lottery research platform'
} elseif (git status --porcelain) {
    git commit -m 'chore: update research platform'
}

$fullName = "$Owner/$Repository"
$repoExists = $true
gh repo view $fullName *> $null
if ($LASTEXITCODE -ne 0) { $repoExists = $false }

if (-not $repoExists) {
    $visibilityFlag = "--$Visibility"
    gh repo create $fullName $visibilityFlag --source . --remote origin --push
} else {
    $origin = git remote get-url origin 2>$null
    if ($LASTEXITCODE -ne 0) {
        git remote add origin "https://github.com/$fullName.git"
    }
    git branch -M main
    git push -u origin main
}

Write-Host "Published: https://github.com/$fullName"

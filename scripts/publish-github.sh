#!/usr/bin/env sh
set -eu

OWNER="${1:-nbbk}"
REPOSITORY="${2:-lottery-4d-quant}"
VISIBILITY="${3:-private}"

cd "$(dirname "$0")/.."
command -v git >/dev/null 2>&1 || { echo 'git is required' >&2; exit 1; }
command -v gh >/dev/null 2>&1 || { echo 'GitHub CLI (gh) is required' >&2; exit 1; }
gh auth status

[ -d .git ] || git init -b main
login="$(gh api user --jq .login)"
git config --get user.name >/dev/null 2>&1 || git config user.name "$login"
git config --get user.email >/dev/null 2>&1 || git config user.email "$login@users.noreply.github.com"

git add --all
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
  git commit -m 'feat: initialize PostgreSQL lottery research platform'
elif [ -n "$(git status --porcelain)" ]; then
  git commit -m 'chore: update research platform'
fi

full_name="$OWNER/$REPOSITORY"
if gh repo view "$full_name" >/dev/null 2>&1; then
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$full_name.git"
  git branch -M main
  git push -u origin main
else
  gh repo create "$full_name" "--$VISIBILITY" --source . --remote origin --push
fi

echo "Published: https://github.com/$full_name"

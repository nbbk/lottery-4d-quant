#!/usr/bin/env bash
# Download, verify and install the latest published Linux package.
set -euo pipefail
umask 077
[[ "$(uname -s):$(uname -m)" == Linux:x86_64 ]] || { echo 'This installer requires Linux x86_64.' >&2; exit 1; }
if ((EUID != 0)); then
  echo 'Run with sudo (or as root) so missing system packages can be installed.' >&2
  exit 1
fi
destination="${1:-./lottery4d}"
base=https://github.com/nbbk/lottery-4d-quant/releases/latest/download
archive=Lottery4D-Linux-x64.tar.gz
mkdir -- "$destination"
cd -- "$destination"
if command -v curl >/dev/null; then
  download() { curl --fail --location --silent --show-error --retry 3 "$base/$1" --output "$1"; }
elif command -v wget >/dev/null; then
  download() { wget --quiet --tries=3 --output-document="$1" "$base/$1"; }
else
  echo 'Install curl or wget to download the release, or unpack it manually and run sudo bash install.sh.' >&2
  exit 1
fi
download "$archive"
download SHA256SUMS.txt
awk -v file="$archive" '$2 == file { print; found=1 } END { if (!found) exit 1 }' SHA256SUMS.txt |
  sha256sum --check --strict -
tar -xzf "$archive"
bash install.sh

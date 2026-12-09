#!/usr/bin/env bash
# Download, verify and install the latest published Linux package.
set -euo pipefail
umask 077
case "$(uname -s):$(uname -m)" in
  Linux:x86_64|Linux:amd64) arch=x64 ;;
  Linux:aarch64|Linux:arm64) arch=arm64 ;;
  *) echo "Unsupported platform: $(uname -s) $(uname -m). Use 64-bit x86 or ARM Linux." >&2; exit 1 ;;
esac
archive="Lottery4D-Linux-$arch.tar.gz"
if [[ "${1:-}" == --print-asset ]]; then
  printf '%s\n' "$archive"
  exit 0
fi
if ((EUID != 0)); then
  echo 'Run with sudo (or as root) so missing system packages can be installed.' >&2
  exit 1
fi
destination="${1:-./lottery4d}"
base=https://github.com/nbbk/lottery-4d-quant/releases/latest/download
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

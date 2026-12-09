#!/usr/bin/env bash

require_space() {
  local path="$1" min_mib="$2" purpose="$3" available
  if [[ ! "$min_mib" =~ ^[1-9][0-9]{0,7}$ ]]; then
    echo 'The disk threshold must be a positive integer in MiB.' >&2
    return 1
  fi
  available="$(LC_ALL=C df -Pk -- "$path" | awk 'END {print $4}')"
  if [[ ! "$available" =~ ^[0-9]+$ ]]; then
    echo "Could not determine free space at $path." >&2
    return 1
  fi
  if ((available < min_mib * 1024)); then
    echo "$purpose requires at least ${min_mib} MiB free at $path. Available: $((available / 1024)) MiB." >&2
    return 1
  fi
}

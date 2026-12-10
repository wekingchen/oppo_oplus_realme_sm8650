#!/usr/bin/env bash
# Cache only verified, immutable toolchain archives. No extracted binaries.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOL_URL=https://github.com/cctv18/oneplus_sm8650_toolchain/releases/download/LLVM-Clang20-r547379
ensure_archive() {
  local dst="$1" expected="$2" url="$3" tmp
  if [[ -f "$dst" ]] && printf '%s  %s\n' "$expected" "$dst" | sha256sum -c --status; then
    echo "Verified cached archive: $(basename "$dst")"
    return 0
  fi
  rm -f -- "$dst"
  tmp="$(mktemp "$dst.partial.XXXXXX")"
  if ! curl --fail --location --retry 3 --connect-timeout 20 --max-time 600 --silent --show-error "$url" -o "$tmp"; then
    rm -f -- "$tmp"
    return 1
  fi
  if ! printf '%s  %s\n' "$expected" "$tmp" | sha256sum -c --status; then
    rm -f -- "$tmp"
    echo "::error::Toolchain checksum mismatch: $(basename "$dst")" >&2
    return 1
  fi
  mv -f -- "$tmp" "$dst"
  echo "Verified downloaded archive: $(basename "$dst")"
}
main() {
  local dir="${ACE3PRO_TOOLCHAIN_CACHE:-$HOME/.cache/ace3pro/toolchain}"
  local expected file
  mkdir -p "$dir"
  while read -r expected file; do
    [[ "$expected" =~ ^[0-9a-f]{64}$ ]]
    case "$file" in clang-r547379.zip|build-tools.zip) ;; *) return 1 ;; esac
    ensure_archive "$dir/$file" "$expected" "$TOOL_URL/$file"
  done < "$ROOT/ci/toolchain.sha256"
  (cd "$dir" && sha256sum -c "$ROOT/ci/toolchain.sha256")
}
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi

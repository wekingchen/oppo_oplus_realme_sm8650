#!/usr/bin/env bash
# Cache only downloaded .deb archives; dpkg state is always fresh.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

write_sources() {
  local file="$1" mirror="$2" suite
  case "$mirror" in
    https://archive.ubuntu.com/ubuntu|https://us.archive.ubuntu.com/ubuntu) ;;
    *) echo "Unexpected Ubuntu mirror: $mirror" >&2; return 1 ;;
  esac
  for suite in noble noble-updates noble-security; do
    printf 'deb [arch=amd64 signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] %s %s main restricted universe multiverse\n' "$mirror" "$suite"
  done > "$file"
}

update_indexes() {
  sudo timeout --kill-after=15s 120s apt-get "${opts[@]}" -o APT::Update::Error-Mode=any update
}
download_packages() {
  sudo timeout --kill-after=15s "$1" apt-get "${opts[@]}" -y --download-only install "${packages[@]}"
}

prepare_downloads() {
  local mirror primary=https://archive.ubuntu.com/ubuntu fallback=https://us.archive.ubuntu.com/ubuntu
  for mirror in "$primary" "$fallback"; do
    write_sources "$source_file" "$mirror" || return 1
    echo "APT_MIRROR=$mirror"
    SECONDS=0
    if ! update_indexes; then
      echo "::warning::Signed Ubuntu indexes failed or timed out at $mirror"
      continue
    fi
    echo "APT_INDEX_SECONDS=$SECONDS"
    SECONDS=0
    if download_packages 180s; then
      echo "APT_DOWNLOAD_SECONDS=$SECONDS"
      return 0
    fi
    echo "::warning::Ubuntu package download failed or timed out at $mirror"
  done
  echo "::error::Both official Ubuntu mirrors failed; refusing to install with unverified indexes" >&2
  return 1
}

main() (
  local CACHE_DIR="$HOME/.cache/ace3pro/apt-debs"
  local ARCHIVES=/var/cache/apt/archives
  local source_file tmp package
  local -a packages opts
  # The dependency list and runner OS remain unchanged; reuse the existing cache key.
  mapfile -t packages < "$ROOT/apt-packages.txt"
  test "$(dpkg --print-architecture)" = amd64
  # shellcheck disable=SC1091
  . /etc/os-release
  test "$ID" = ubuntu && test "$VERSION_ID" = 24.04
  test -r /usr/share/keyrings/ubuntu-archive-keyring.gpg
  tmp="$(mktemp -d)"
  trap 'rm -rf -- "$tmp"' EXIT
  chmod 755 "$tmp"
  source_file="$tmp/ubuntu.list"
  # Do not modify the runner's system sources or mirror lists. The same private
  # sources are used for index refresh, download and final installation.
  opts=(-o "Dir::Etc::sourcelist=$source_file" -o Dir::Etc::sourceparts=- \
        -o Acquire::Languages=none -o Acquire::Retries=1 \
        -o Acquire::http::Timeout=25 -o Acquire::https::Timeout=25 \
        -o APT::Keep-Downloaded-Packages=true)
  mkdir -p "$CACHE_DIR"
  sudo install -d -m 755 "$ARCHIVES"
  find "$CACHE_DIR" -maxdepth 1 -type f -name "*.deb" -exec sudo cp -f -t "$ARCHIVES" -- {} +
  echo "Restored deb files: $(find "$CACHE_DIR" -maxdepth 1 -type f -name "*.deb" | wc -l)"
  du -sh "$CACHE_DIR"
  prepare_downloads
  # Preserve downloads before the runner's dpkg cleanup hook.
  find "$ARCHIVES" -maxdepth 1 -type f -name "*.deb" -exec cp -f -t "$CACHE_DIR" -- {} +
  echo "Cached deb files: $(find "$CACHE_DIR" -maxdepth 1 -type f -name "*.deb" | wc -l)"
  du -sh "$CACHE_DIR"
  SECONDS=0
  # Do not interrupt dpkg with a timeout or download during installation.
  sudo apt-get "${opts[@]}" --no-download -y install "${packages[@]}"
  for package in "${packages[@]}"; do
    test "$(dpkg-query -W -f='${db:Status-Status}' "$package")" = installed
  done
  echo "APT_INSTALL_SECONDS=$SECONDS"
)
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi

#!/usr/bin/env bash
# Cache only downloaded .deb archives; dpkg state is always fresh.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
CACHE_DIR="$HOME/.cache/ace3pro/apt-debs"
ARCHIVES=/var/cache/apt/archives
mapfile -t packages < "$ROOT/apt-packages.txt"
mkdir -p "$CACHE_DIR"
sudo install -d -m 755 "$ARCHIVES"
find "$CACHE_DIR" -maxdepth 1 -type f -name "*.deb" -exec sudo cp -f -t "$ARCHIVES" -- {} +
echo "Restored deb files: $(find "$CACHE_DIR" -maxdepth 1 -type f -name "*.deb" | wc -l)"
du -sh "$CACHE_DIR"
opts=(-o Acquire::Retries=1 -o Acquire::http::Timeout=25 -o Acquire::https::Timeout=25 -o APT::Keep-Downloaded-Packages=true)
update_indexes() {
  sudo timeout --kill-after=15s 120s apt-get "${opts[@]}" -o APT::Update::Error-Mode=any update
}
download_packages() {
  sudo timeout --kill-after=15s "$1" apt-get "${opts[@]}" -y --download-only install "${packages[@]}"
}
fallback_mirror() {
  local source=/etc/apt/sources.list.d/ubuntu.sources
  if [[ -f "$source" ]] && grep -Eq "https?://[a-z0-9-]+\.ec2\.archive\.ubuntu\.com/ubuntu" "$source"; then
    echo "::warning::Regional Ubuntu mirror slow/unavailable; switching to archive.ubuntu.com on this ephemeral runner"
    sudo sed -Ei "s#https?://[a-z0-9-]+\.ec2\.archive\.ubuntu\.com/ubuntu#https://archive.ubuntu.com/ubuntu#g" "$source"
  else
    echo "::warning::No matching regional Ubuntu source; retrying configured repositories"
  fi
}
SECONDS=0
if ! update_indexes; then
  fallback_mirror
  update_indexes
fi
echo "APT_INDEX_SECONDS=$SECONDS"
SECONDS=0
if ! download_packages 180s; then
  fallback_mirror
  update_indexes
  if ! download_packages 240s; then
    echo "::warning::First fallback attempt failed; retrying download once"
    download_packages 240s
  fi
fi
echo "APT_DOWNLOAD_SECONDS=$SECONDS"
# Copy verified downloads before dpkg/post-install cleanup. Do not cache partial files.
find "$ARCHIVES" -maxdepth 1 -type f -name "*.deb" -exec cp -f -t "$CACHE_DIR" -- {} +
echo "Cached deb files: $(find "$CACHE_DIR" -maxdepth 1 -type f -name "*.deb" | wc -l)"
du -sh "$CACHE_DIR"
SECONDS=0
# No external downloads at installation time; never interrupt dpkg with timeout.
sudo apt-get "${opts[@]}" --no-download -y install "${packages[@]}"
for package in "${packages[@]}"; do
  test "$(dpkg-query -W -f='${db:Status-Status}' "$package")" = installed
done
echo "APT_INSTALL_SECONDS=$SECONDS"

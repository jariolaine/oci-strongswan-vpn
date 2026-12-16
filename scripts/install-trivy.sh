#!/usr/bin/env bash
# Install the official pinned Linux binary without running a third-party action.
set -Eeuo pipefail

readonly version=0.77.0
# SHA256 of the checksums file published with the immutable v0.77.0 release.
readonly checksums_sha=8bae635124385ea8e63dfbf5308ea30df8de6326a01be38368360b67de65977a
readonly destination="${1:?Usage: install-trivy.sh DESTINATION_DIRECTORY}"

case "$(uname -m)" in
  x86_64) platform=Linux-64bit ;;
  aarch64|arm64) platform=Linux-ARM64 ;;
  *) echo 'Unsupported architecture for Trivy' >&2; exit 1 ;;
esac

readonly asset="trivy_${version}_${platform}.tar.gz"
readonly checksums="trivy_${version}_checksums.txt"
readonly base_url="https://github.com/aquasecurity/trivy/releases/download/v${version}"

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

curl --fail --silent --show-error --location --retry 3 \
  --proto '=https' --proto-redir '=https' \
  "$base_url/$checksums" --output "$tmp/$checksums"
printf '%s  %s\n' "$checksums_sha" "$tmp/$checksums" | sha256sum --check
expected=$(awk -v asset="$asset" '$2 == asset || $2 == "*" asset {print $1}' "$tmp/$checksums")
[[ "$expected" =~ ^[a-f0-9]{64}$ ]]

curl --fail --silent --show-error --location --retry 3 \
  --proto '=https' --proto-redir '=https' \
  "$base_url/$asset" --output "$tmp/$asset"
printf '%s  %s\n' "$expected" "$tmp/$asset" | sha256sum --check
tar -xzf "$tmp/$asset" -C "$tmp" trivy
mkdir -p -- "$destination"
install -m 0755 "$tmp/trivy" "$destination/trivy"
"$destination/trivy" --version

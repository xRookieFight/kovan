#!/usr/bin/env bash
set -euo pipefail
case "$(uname -s)/$(uname -m)" in
  Linux/x86_64) platform=linux-amd64 ;;
  Linux/aarch64) platform=linux-arm64 ;;
  Darwin/arm64) platform=darwin-arm64 ;;
  *) echo "Unsupported platform" >&2; exit 1 ;;
esac
dest=${1:-"$HOME/.local/bin"}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
base=${KOVAN_RELEASE_URL:-https://github.com/xRookieFight/kovan/releases/download/v1.1.0}
name=kovan-$platform
for file in "$name" SHA256SUMS; do
  curl --retry 3 -fsSL "$base/$file" -o "$tmp/$file"
done
(
  cd "$tmp"
  if command -v sha256sum >/dev/null; then
    grep "  $name$" SHA256SUMS | sha256sum -c -
  else
    grep "  $name$" SHA256SUMS | shasum -a 256 -c -
  fi
)
mkdir -p "$dest"
install -m755 "$tmp/$name" "$dest/kovan"

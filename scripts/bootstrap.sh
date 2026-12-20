#!/usr/bin/env bash
set -euo pipefail
dest=${1:-"$HOME/.local"}
case "$(uname -s)/$(uname -m)" in
  Linux/x86_64) platform=linux-x86_64; sha=a6e5710e276b2b63b93591e1a6c6012d6df2a091898fc34ff3fdb99bb13d2038 ;;
  Darwin/arm64) platform=darwin-arm64; sha=e5bf385f86ad4eddf4515f3f55c3715ba71b47c08b7428f1c236dcb991e383de ;;
  *) echo "No pinned compiler for this platform" >&2; exit 1 ;;
esac
archive=$(mktemp)
trap 'rm -f "$archive"' EXIT
curl --retry 3 -fsSL "https://github.com/iyilang/iyi/releases/download/v0.22.0/iyi-0.22.0-$platform.tar.gz" -o "$archive"
if command -v sha256sum >/dev/null; then
  echo "$sha  $archive" | sha256sum -c -
else
  echo "$sha  $archive" | shasum -a 256 -c -
fi
mkdir -p "$dest"
tar -xzf "$archive" -C "$dest"
"$dest/bin/iyi" version

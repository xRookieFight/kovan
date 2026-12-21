#!/usr/bin/env bash
set -euo pipefail
src=${1:?Specify the artifact directory}
mkdir -p dist
for pair in ubuntu-24.04:linux-amd64 linux-arm64:linux-arm64 macos-15:darwin-arm64 windows-2022:windows-amd64; do
  os=${pair%:*}
  name=kovan-${pair#*:}
  if [[ $os == windows-2022 ]]; then
    cp "$src/binary-$os/kovan.exe" "dist/$name.exe"
  else
    install -m755 "$src/binary-$os/kovan" "dist/$name"
  fi
done
(cd dist && sha256sum kovan-* > SHA256SUMS && sha256sum -c SHA256SUMS)

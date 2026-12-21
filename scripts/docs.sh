#!/usr/bin/env bash
set -euo pipefail
mkdir -p build/site
for source in docs/*.md; do
  name=$(basename "$source" .md)
  pandoc --lua-filter=scripts/links.lua --from=gfm --standalone --metadata title="Kovan · $name" "$source" -o "build/site/$name.html"
done

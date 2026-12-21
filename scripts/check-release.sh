#!/usr/bin/env bash
set -euo pipefail
tag=${1:?Specify the release tag}
binary=${2:?Specify the Kovan executable}
if [[ ! $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Invalid release tag: $tag" >&2
  exit 1
fi
version=${tag#v}
notes="changelogs/$version.md"
if [[ $("$binary" --version) != "Kovan $version" ]]; then
  echo "The binary version does not match $tag" >&2
  exit 1
fi
if [[ ! -s $notes ]] || ! grep -Fq "($notes)" CHANGELOG.md; then
  echo "Add $notes and link it from CHANGELOG.md" >&2
  exit 1
fi
grep -Fq "releases/download/$tag}" scripts/install.sh &&
  grep -Fq "releases/download/$tag'" scripts/install.ps1 || {
    echo "Both installers must point to $tag" >&2
    exit 1
  }

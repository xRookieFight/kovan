#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
export KOVAN_PORT=${KOVAN_PORT:-16381}
./kovan --directory "$work/data" --aof-enabled false --snapshot-enabled false &
pid=$!
cleanup() {
  kill "$pid" 2>/dev/null || true
  wait "$pid" || true
  rm -rf "$work"
}
trap cleanup EXIT
for i in {1..50}; do
  ./kovan ping 2>/dev/null && break
  sleep .1
done
kill -0 "$pid"
"${REDIS_CLI:-redis-cli}" -p "$KOVAN_PORT" PING | grep PONG
iyi run examples/iyi/client.iyi
python3 -m venv "$work/venv"
"$work/venv/bin/pip" install -q redis==6.4.0
"$work/venv/bin/python" examples/python/client.py
npm install --prefix "$work" --ignore-scripts --no-audit ioredis@5.8.2
NODE_PATH="$work/node_modules" node examples/nodejs/client.cjs
cp examples/go/* "$work/"
(cd "$work" && go mod tidy && go run .)
mvn -q -f examples/java/pom.xml org.apache.maven.plugins:maven-dependency-plugin:3.8.1:build-classpath -Dmdep.outputFile="$work/classpath"
java -cp "$(cat "$work/classpath")" examples/java/Client.java

<p align="center"><img src="assets/logo.svg" width="100" alt="Kovan"></p>

# Kovan

[![CI](https://github.com/xRookieFight/kovan/actions/workflows/ci.yml/badge.svg)](https://github.com/xRookieFight/kovan/actions/workflows/ci.yml)
[![Compatibility](https://github.com/xRookieFight/kovan/actions/workflows/compatibility.yml/badge.svg)](https://github.com/xRookieFight/kovan/actions/workflows/compatibility.yml)

Kovan is an in memory data store written in [İyi](https://github.com/iyilang/iyi). It speaks RESP2 and supports strings, hashes, lists, sets, sorted sets, expiration, transactions and Pub/Sub. Use a Redis client in RESP2 mode.

**Status**  Version 1.0.0 is under validation. Use disposable data while testing. Higher throughput than Redis is a goal. See the [benchmark method](benchmarks/README.md) for a reproducible comparison.

## Run locally

With İyi 0.22.0 and a native linker installed, run these commands from the repository root.

```sh
make release
./kovan serve --config kovan.example.toml
```

In a second terminal, try a counter and a temporary key.

```sh
./kovan ping
./kovan cli -- INCR visits
redis-cli SET greeting hello EX 60
redis-cli GET greeting
```

Kovan listens on 127.0.0.1 port 6379 and writes to ./data by default. Give each server its own directory.

## Docker Compose

```sh
export KOVAN_PASSWORD="$(openssl rand -hex 24)"
docker compose up --build -d --wait
docker compose exec kovan kovan ping
docker compose down
```

Compose keeps the data volume when stopped. Store your password securely for subsequent runs.

## Compatibility

The [command reference](docs/commands.md) covers the supported subset. Kovan uses its own storage and replication formats. Redis RDB, AOF, Cluster, ACLs and RESP3 are outside this release. Snapshot and journal work can pause requests. Test your workload and restore procedure before relying on persistence.

[Operations guide](docs/index.md) · [Client examples](examples) · [Tests](docs/testing.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache 2.0](LICENSE)

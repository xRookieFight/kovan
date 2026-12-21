<p align="center"><img src="assets/logo.svg" width="100" alt="Kovan"></p>

# Kovan

[![CI](https://github.com/xRookieFight/kovan/actions/workflows/ci.yml/badge.svg)](https://github.com/xRookieFight/kovan/actions/workflows/ci.yml)
[![Compatibility](https://github.com/xRookieFight/kovan/actions/workflows/compatibility.yml/badge.svg)](https://github.com/xRookieFight/kovan/actions/workflows/compatibility.yml)

Kovan is an in memory data store written in [İyi](https://github.com/iyilang/iyi). It speaks RESP2 and supports strings, hashes, lists, sets, sorted sets, expiration, transactions and Pub/Sub. Use a Redis client in RESP2 mode.

See the [changelog](CHANGELOG.md) for version details and the [benchmark method](benchmarks/README.md) for reproducible comparisons with Redis.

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

## Performance

The latest [comparison](benchmarks/linux-98fd109.txt) ran Kovan 98fd109 against Redis 7.4.7 on an Intel Core i7 13620H running Linux 7.3.6, with 50 clients, 64 byte values, 10000 keys and three rounds. Other applications were running on the host.

| Workload | Redis (ops/s) | Kovan (ops/s) | Redis p99 (ms) | Kovan p99 (ms) |
|---|---:|---:|---:|---:|
| SET, one command per request | 64,041 | 60,386 | 2.38 | 3.10 |
| GET, one command per request | 59,630 | 68,166 | 2.64 | 2.22 |
| SET, 32 commands per pipeline | 574,053 | 883,002 | 6.85 | 5.48 |
| GET, 32 commands per pipeline | 609,384 | 908,678 | 6.54 | 5.57 |

Kovan led on GET and on both pipelined workloads. Redis led on SET and used less resident memory, about 10.5 MiB against 20.6 MiB for Kovan. Ranges across the rounds overlap in three of the four workloads, so small gaps are within noise. The p99 column measures time to the first reply of a batch, not completion of every reply.

The [earlier run](benchmarks/linux-53af48c.txt) and the [method](benchmarks/README.md) cover the environment and how to reproduce the comparison. These results cover one local host and workload.

## Compatibility

The [command reference](docs/commands.md) covers the supported subset. Kovan uses its own storage and replication formats. Redis RDB, AOF, Cluster, ACLs and RESP3 are outside this release. Snapshot and journal work can pause requests. Test your workload and restore procedure before relying on persistence.

[Operations guide](docs/index.md) · [Client examples](examples) · [Tests](docs/testing.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache 2.0](LICENSE)

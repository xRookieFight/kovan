# Reproducing the comparison

[Recorded Linux run](linux-53af48c.txt) on an Intel Core i7 13620H with Redis 7.4.7. Redis had higher median throughput and lower p99 latency in all four cases. These results cover one host and workload.

Build with make release on Linux. Install redis-server, redis-benchmark, Python 3 and taskset. Use two available physical cores on an otherwise idle host.

```sh
python3 benchmarks/compare.py --server-cpu 2 --client-cpu 4 --rounds 3
python3 benchmarks/connections.py --clients 10000
python3 benchmarks/run.py --soak 86400
```

The comparison starts fresh local servers with persistence disabled, warms them up and alternates run order. Each workload issues 100000 requests from 50 clients using 64 byte values and a space of 10000 keys. Report SET and GET separately at pipeline depths 1 and 32. Compare requests per second alongside p99 latency. Record CPU model, OS, compiler, server versions and the exact commit.

The connection test holds 10000 local TCP sessions open, verifies two PING replies per client and reports the server RSS on Linux. Raise the file descriptor limit above the client count before running it.

Run make benchmark for a local baseline or python3 benchmarks/run.py --aof to include journal writes. The Python client checks every reply and samples resident memory on Linux. Latency covers a whole batch.

The soak uses one connection and 32 pairs of SET and GET per batch with a 100 ms pause. Look for the completed record after shutdown. A full uninterrupted day is required. A short run only checks the harness. Neither test measures disk durability or performance over a remote network.

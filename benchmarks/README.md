# Reproducing the comparison

[Linux run on 98fd109](linux-98fd109.txt) compared Kovan with Redis 7.4.7 on a shared Intel Core i7 13620H desktop. Kovan had higher median throughput for pipelined SET and GET and for individual GET. Redis led on individual SET and used less resident memory. The ranges overlap in three workloads. Repeat on an idle host before drawing broader conclusions.

[Earlier Linux run](linux-53af48c.txt) on an Intel Core i7 13620H with Redis 7.4.7. Redis had higher median throughput and lower p99 latency in all four cases. These results cover one host and workload.

Build with make release on Linux. Install redis-server, redis-benchmark, Python 3 and taskset. Use two available physical cores on an otherwise idle host.

```sh
python3 benchmarks/compare.py --server-cpu 2 --client-cpu 4 --rounds 3 --requests 200000 --pipeline-requests 2000000
python3 benchmarks/connections.py --clients 10000
python3 benchmarks/run.py --soak 86400
```

The comparison starts fresh local servers with persistence disabled, warms them up and rotates run order. Each server gets the same random seed for a given phase. The command above runs 50 clients with 64 byte values across 10000 keys. It issues 200000 requests per command at depth 1 and 2000000 at depth 32. Increase the request counts for short runs. Record CPU model, OS, compiler, server versions and the exact commit.

The script verifies CPU affinity and server settings. After each depth it checks command counts, scans the key space with MGET, samples individual GET replies and compares the number of keys with DBSIZE and expected coverage. These checks run outside the timed interval. The client does not validate every timed reply. A failed round makes the script exit unsuccessfully. Medians use successful rounds only.

Report SET and GET separately. The p99 from redis-benchmark measures time to the first read of a batch. It does not measure completion of all replies. Check the range across rounds and server RSS alongside throughput. A busy client can limit both servers.

Use --aof to enable journal writes with everysec on both servers. For multiple workers, supply separate CPU lists with --server-cpu and --client-cpu, set --threads for Kovan and --io-threads for Redis. The script also runs plain Redis. Keep --client-threads at 1 for short tests. With several client threads, redis-benchmark 7.4.7 can include up to 250 ms of extra time at the end of each measurement.

The connection test holds 10000 local TCP sessions open, verifies two PING replies per client and reports the server RSS on Linux. Raise the file descriptor limit above the client count before running it.

Run make benchmark for a local baseline or python3 benchmarks/run.py --aof to include journal writes. The Python client checks every reply and samples resident memory on Linux. Latency covers a whole batch.

The soak uses one connection and 32 pairs of SET and GET per batch with a 100 ms pause. Look for the completed record after shutdown. A full uninterrupted day is required. A short run only checks the harness. Neither test measures disk durability or performance over a remote network.

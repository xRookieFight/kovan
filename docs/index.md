# Kovan operations guide

## Installation

Build with İyi 0.22.0 and a native linker using make release. Run make install to copy the executable into ~/.local/bin. Windows users can run iyi build --release src/main.iyi -o kovan.exe. See the [repository](https://github.com/xRookieFight/kovan) for Compose and container instructions.

## Configuration

Copy kovan.example.toml to kovan.toml. Run kovan check-config --config kovan.toml before starting kovan serve --config kovan.toml. Pass the same settings to the CLI. Command line options override environment variables, which override the file and then defaults. For example, --max-memory 1gb overrides KOVAN_MAX_MEMORY. Metrics use KOVAN_METRICS_ENABLED and KOVAN_METRICS_PORT.

The default limit is 512 MiB of estimated data. Reserve extra memory for the runtime, clients, replication backlog and snapshots. The default eviction policy approximates LRU. Set noeviction to reject writes at capacity. Keys are partitioned into 16 logical databases.

Kovan defaults to one thread, which avoids lock contention on pipelined requests. The runtime starts workers on demand. To set the maximum number of workers, set threads in the server section, pass --threads or set KOVAN_THREADS. Each worker reads sockets, waits for large request bodies and writes replies for its connections. With multiple workers, requests are parsed and executed one batch at a time behind a single engine lock, so transactions, WATCH, multi key commands, publication order, the journal and replication offsets behave as on one thread. Use at most one thread per available core. Set 1 to keep connection work on a single worker.

## Security and monitoring

Keep protected mode enabled. Set KOVAN_PASSWORD in the service environment. Clients that send a user name have to send the one in username, which is default unless you change it. All authenticated clients share the same permissions. List commands nobody should run in disabled_commands, separated by commas, for example FLUSHALL,FLUSHDB,KEYS,CONFIG. Disabling PSYNC also keeps replicas from connecting. A failed AUTH revokes the current session's access until authentication succeeds again. Keep the port on a private network. For TLS set tls_enabled to true and provide readable PEM files in cert and key. Run check-config to load both files with the same TLS configuration as the server. Verify the certificate with your client. Restrict the data directory to the service account.

The timeout option closes connections that stay silent. A connection that has subscribed is exempt. A subscriber with more than pubsub_queue unread messages, 1024 by default, is disconnected, and kovan_subscriber_overflows_total counts how often that happened. One pipeline that publishes more messages than the queue holds can fill it before the subscriber gets a turn.

Use INFO for server counters. Enable metrics to expose the local HTTP endpoint on 127.0.0.1 port 9121. Use log_format = "json" for machine readable logs. Check port conflicts and directory permissions first if startup fails.

## Storage and recovery

Sessions parse RESP requests and dispatch them to the command engine. The store tracks values and expiry times. The journal records mutations and is flushed before a batch of replies leaves the server. Maintenance takes the engine lock, so measure pauses with realistic data sizes.

Snapshots default to 900 seconds. The append journal defaults to everysec, which can lose recent writes on a crash. The journal is rewritten without the history once it reaches aof_rewrite_size, 64mb by default, and is twice as long as after its last rewrite. Requests wait while that happens. Choose always for more frequent synchronization or no for operating system buffering. Stop writes, issue SAVE and stop the process before copying the entire data directory. Keep a separate backup.

Run kovan check-snapshot --directory PATH and kovan check-aof --directory PATH on copies of dump.kvn and append.kvn when present. If verification fails, preserve the original directory and restore a known good backup into an empty directory. Start on an isolated port and check DBSIZE, sampled values and TTLs before switching clients.

## Replication

Set primary and primary_port on a second Kovan instance with its own storage. Use the same password on both servers. Check ROLE and read back a recent write on the replica. Synchronization is asynchronous. The default backlog is 16 MiB. A gap beyond the backlog requires a full transfer. There is no automatic failover. Keep allow_replicaof disabled unless runtime reconfiguration is necessary.

See the [command reference](commands.md), [deployment notes](deployment.md) and [test guide](testing.md).

# Kovan 1.0.0

The [milestone](https://github.com/xRookieFight/kovan/milestone/1) tracks one release. The [project board](https://github.com/users/xRookieFight/projects/3) lists the owner and status of each task.

Release review covers protocol behavior, client compatibility, restart and corruption handling, replication recovery, platform packages, container health, dependency scans, security boundaries, documentation and a continuous 24 hour soak. A failed or interrupted run must be repeated.

Performance work targets higher throughput than Redis at comparable tail latency. Report regular and pipelined workloads separately. See [benchmark methodology](benchmarks/README.md).

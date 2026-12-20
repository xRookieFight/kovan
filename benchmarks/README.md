# Local measurements

Run `make benchmark` for a release build and a loopback baseline. Run
`python3 benchmarks/run.py --aof` to include journal writes.
Use `python3 benchmarks/run.py --soak 86400` for the 24 hour gate.
The probe starts its own process in a temporary directory and checks every reply.
It prints JSON lines and samples resident memory on Linux. The throughput
includes Python client overhead. Latency describes a whole batch.

The soak uses one connection, 32 pairs of SET and GET per batch and a 100 ms
pause between batches. This is a stability test, not a saturation benchmark.
A successful run ends with a completed record after server shutdown.

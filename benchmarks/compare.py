"""Run the same redis-benchmark workload on two local server binaries."""

import argparse
import csv
import pathlib
import platform
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
from integration import BIN, Client, port


def execute(name, work, args):
    number = port()
    endpoint = ["--port", str(number), "--bind", "127.0.0.1"]
    if name.startswith("Redis"):
        command = ["redis-server", *endpoint, "--appendonly", "yes" if args.aof else "no",
                   "--appendfsync", "everysec", "--save", "", "--dir", work]
        if name != "Redis":
            command += ["--io-threads", str(args.io_threads), "--io-threads-do-reads", "yes"]
    else:
        command = [BIN, *endpoint, "--directory", work, "--aof-enabled", str(args.aof).lower(),
                   "--aof-fsync", "everysec", "--snapshot-enabled", "false", "--threads", str(args.threads)]
    proc = subprocess.Popen(["taskset", "-c", args.server_cpu, *command], stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError(f"{name} failed to start")
            try:
                client = Client(number)
                break
            except OSError:
                time.sleep(.02)
        else:
            raise TimeoutError(name)
        if client.call("PING") != b"PONG":
            raise RuntimeError(f"{name} failed health check")
        base = ["taskset", "-c", args.client_cpu, "redis-benchmark", "-p", str(number),
                "--csv", "-t", "set,get", "-c", str(args.clients), "-d", str(args.value_bytes), "-r", str(args.keys)]
        if args.client_threads > 1:
            base += ["--threads", str(args.client_threads)]
        subprocess.run(base + ["-n", "10000", "-P", "16"], check=True, stdout=subprocess.DEVNULL, timeout=45)
        measurements = {}
        for depth in args.depths:
            requests = args.requests if depth == 1 else args.pipeline_requests or args.requests
            run = subprocess.run(base + ["-n", str(requests), "-P", str(depth)], timeout=300,
                                 check=True, text=True, stdout=subprocess.PIPE)
            rows = list(csv.DictReader(run.stdout.splitlines()))
            if len(rows) != 2:
                raise ValueError(run.stdout[:300])
            for row in rows:
                measurements[depth, row["test"]] = (float(row["rps"]), float(row["p99_latency_ms"]))
            key = client.call("RANDOMKEY")
            if not key or len(client.call("GET", key)) != args.value_bytes:
                raise RuntimeError(f"{name} did not store the expected payload")
        client.close()
        return measurements
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--requests", type=int, default=100000)
    parser.add_argument("--keys", type=int, default=10000)
    parser.add_argument("--aof", action="store_true", help="enable everysec journaling on both servers")
    parser.add_argument("--value-bytes", type=int, default=64)
    parser.add_argument("--depths", type=int, nargs="+", default=[1, 32])
    parser.add_argument("--server-cpu", default="2")
    parser.add_argument("--client-cpu", default="4")
    parser.add_argument("--client-threads", type=int, default=1, help="redis-benchmark worker threads")
    parser.add_argument("--pipeline-requests", type=int, default=0, help="requests above depth 1, default --requests")
    parser.add_argument("--threads", type=int, default=1, help="Kovan worker threads")
    parser.add_argument("--io-threads", type=int, default=1, help="also run Redis with this many I/O threads")
    args = parser.parse_args()
    if min(args.rounds, args.clients, args.requests, args.keys, args.value_bytes, args.client_threads,
           args.threads, args.io_threads, *args.depths) < 1 or args.pipeline_requests < 0:
        parser.error("workload parameters must be positive")
    if len(set(args.depths)) != len(args.depths):
        parser.error("pipeline depths must be unique")
    print(subprocess.check_output(["redis-server", "--version"], text=True).strip())
    print(platform.platform(), vars(args), flush=True)
    samples = {"Redis": [], "Kovan": []}
    if args.io_threads > 1:
        samples = {"Redis": [], f"Redis io-threads {args.io_threads}": [], "Kovan": []}
    for n in range(args.rounds):
        for name in (list(samples) if n % 2 == 0 else list(reversed(samples))):
            with tempfile.TemporaryDirectory() as work:
                result = execute(name, work, args)
                print(n + 1, name, result, flush=True)
                samples[name].append(result)
    for key in samples["Redis"][0]:
        for name, runs in samples.items():
            rate = statistics.median(r[key][0] for r in runs)
            latency = statistics.median(r[key][1] for r in runs)
            print(name, key, "median ops/s", round(rate), "p99 ms", latency)


if __name__ == "__main__":
    main()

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
    if name == "Redis":
        command = ["redis-server", *endpoint, "--appendonly", "no", "--save", "", "--dir", work]
    else:
        command = [BIN, *endpoint, "--directory", work, "--aof-enabled", "false", "--snapshot-enabled", "false"]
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
        assert client.call("PING") == b"PONG"
        base = ["taskset", "-c", args.client_cpu, "redis-benchmark", "-p", str(number),
                "--csv", "-t", "set,get", "-c", str(args.clients), "-d", "64", "-r", str(args.keys)]
        subprocess.run(base + ["-n", "10000", "-P", "16"], check=True, stdout=subprocess.DEVNULL, timeout=45)
        measurements = {}
        for depth in (1, 32):
            run = subprocess.run(base + ["-n", str(args.requests), "-P", str(depth)], timeout=120,
                                 check=True, text=True, stdout=subprocess.PIPE)
            rows = list(csv.DictReader(run.stdout.splitlines()))
            if len(rows) != 2:
                raise ValueError(run.stdout[:300])
            for row in rows:
                measurements[depth, row["test"]] = (float(row["rps"]), float(row["p99_latency_ms"]))
        assert client.call("DBSIZE") > 0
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
    parser.add_argument("--server-cpu", default="2")
    parser.add_argument("--client-cpu", default="4")
    args = parser.parse_args()
    print(subprocess.check_output(["redis-server", "--version"], text=True).strip())
    print(platform.platform(), vars(args), flush=True)
    samples = {"Redis": [], "Kovan": []}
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

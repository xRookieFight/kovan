"""Run the same redis-benchmark workload on two local server binaries."""

import argparse
import csv
import math
import os
import pathlib
import platform
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
from integration import BIN, Client, port

WARMUP = 10000


def cpu_set(spec):
    cpus = set()
    for part in spec.split(","):
        low, _, high = part.partition("-")
        cpus.update(range(int(low), int(high or low) + 1))
    return cpus


def payload(size):
    # redis-benchmark fills every value from the same fixed LCG seed, see genBenchmarkRandomData
    state, data = 1234, bytearray()
    for _ in range(size):
        state = (state * 1103515245 + 12345) & 0xFFFFFFFF
        data.append(48 + ((state >> 16) & 63))
    return bytes(data)


def expected_keys(keys, sets):
    return keys * (1 - (1 - 1 / keys) ** sets)


def info(client):
    fields = {}
    for line in client.call("INFO").decode().splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key] = value
    return fields


def config(client, key):
    reply = client.call("CONFIG", "GET", key)
    if not isinstance(reply, list) or len(reply) != 2:
        raise RuntimeError(f"CONFIG GET {key} returned {reply!r}")
    return reply[1].decode()


def threads(pid):
    names = []
    for task in pathlib.Path(f"/proc/{pid}/task").iterdir():
        try:
            names.append((task / "comm").read_text().strip())
        except OSError:
            pass
    return names


def rss_kb(pid):
    for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return 0


def verify_dataset(client, args, value, sets):
    present = 0
    checked = 0
    batch = max(1, min(1000, (4 * 1024 * 1024) // len(value)))
    for start in range(0, args.keys, batch):
        names = [f"key:{n:012d}" for n in range(start, min(start + batch, args.keys))]
        values = client.call("MGET", *names)
        if not isinstance(values, list) or len(values) != len(names):
            raise RuntimeError("MGET returned an incomplete validation batch")
        for key, got in zip(names, values):
            if got is None:
                continue
            if got != value:
                raise RuntimeError(f"stored value differs from the benchmark payload: {got[:32]!r}")
            if checked < 32:
                if client.call("GET", key) != value:
                    raise RuntimeError(f"GET returned the wrong value for {key}")
                checked += 1
            present += 1
    total = client.call("DBSIZE")
    if total != present:
        raise RuntimeError(f"DBSIZE {total} but {present} benchmark keys, the keyspace has stray keys")
    expected = expected_keys(args.keys, sets)
    if not present or present < expected - 6 * math.sqrt(expected) - 1:
        raise RuntimeError(f"only {present} keys stored, about {round(expected)} expected after {sets} SETs")
    return present, round(expected)


def verify_settings(name, client, pid, args):
    want = {"appendonly": "yes" if args.aof else "no", "save": ""}
    if name.startswith("Redis"):
        io = 1 if name == "Redis" else args.io_threads
        want |= {"appendfsync": "everysec", "io-threads": str(io)}
        if io > 1:
            want["io-threads-do-reads"] = "yes"
    else:
        want |= {"aof_fsync": "everysec", "snapshot_enabled": "false", "threads": str(args.threads)}
    for key, value in want.items():
        got = config(client, key)
        if got != value:
            raise RuntimeError(f"{name} {key} is {got!r}, expected {value!r}")
    affinity = os.sched_getaffinity(pid)
    if affinity != cpu_set(args.server_cpu):
        raise RuntimeError(f"{name} runs on CPUs {sorted(affinity)}, expected {args.server_cpu}")
    names = threads(pid)
    if name.startswith("Redis"):
        io = sum(n.startswith("io_thd_") for n in names)
        if io != int(want["io-threads"]) - 1:
            raise RuntimeError(f"{name} started {io} I/O threads, expected {int(want['io-threads']) - 1}")
    elif len(names) < args.threads:
        print(f"warning: Kovan has {len(names)} OS threads for --threads {args.threads}", flush=True)
    return {"cpus": sorted(affinity), "os_threads": len(names)}


def bench(command, timeout):
    try:
        run = subprocess.run(command, timeout=timeout, text=True, capture_output=True)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"redis-benchmark timed out after {timeout}s")
    errors = [line for line in run.stderr.splitlines() if "rror" in line]
    if run.returncode or errors:
        raise RuntimeError(f"redis-benchmark exit {run.returncode}: {(errors or run.stderr.splitlines() or [''])[0][:300]}")
    return run.stdout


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
    log = open(os.path.join(work, "server.log"), "w+")
    proc = subprocess.Popen(["taskset", "-c", args.server_cpu, *command], stdout=log, stderr=subprocess.STDOUT)
    client = None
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
        value = payload(args.value_bytes)
        base = ["taskset", "-c", args.client_cpu, "redis-benchmark", "-p", str(number),
                "--csv", "-t", "set,get", "-c", str(args.clients), "-d", str(args.value_bytes), "-r", str(args.keys)]
        if args.client_threads > 1:
            base += ["--threads", str(args.client_threads)]
        bench(base + ["--seed", "1", "-n", str(WARMUP), "-P", "16"], 45)
        meta = {"pid": proc.pid, **verify_settings(name, client, proc.pid, args)}
        sets = WARMUP
        measurements = {}
        for seed, depth in enumerate(args.depths, 2):
            requests = args.requests if depth == 1 else args.pipeline_requests or args.requests
            before = info(client)
            started = time.perf_counter()
            output = bench(base + ["--seed", str(seed), "-n", str(requests), "-P", str(depth)], 300)
            elapsed = time.perf_counter() - started
            after = info(client)
            if proc.poll() is not None:
                raise RuntimeError(f"{name} exited with {proc.returncode} during depth {depth}")
            rows = list(csv.DictReader(output.splitlines()))
            if sorted(row.get("test") for row in rows) != ["GET", "SET"]:
                raise ValueError(output[:300])
            for row in rows:
                rate, p99 = float(row["rps"]), float(row["p99_latency_ms"])
                if not rate > 0:
                    raise RuntimeError(f"{name} {row['test']} at depth {depth} reported {rate} ops/s")
                measurements[depth, row["test"]] = (rate, p99)
            commands = int(after["total_commands_processed"]) - int(before["total_commands_processed"])
            if commands < 2 * requests:
                raise RuntimeError(f"{name} processed {commands} commands, {2 * requests} issued")
            sets += requests
            stored, expected = verify_dataset(client, args, value, sets)
            meta[depth] = {"seconds": round(elapsed, 2), "commands": commands, "keys": stored, "expected_keys": expected}
            if name != "Redis" and name.startswith("Redis"):
                meta[depth]["io_threaded_reads"] = int(after.get("io_threaded_reads_processed", 0)) - int(before.get("io_threaded_reads_processed", 0))
                meta[depth]["io_threaded_writes"] = int(after.get("io_threaded_writes_processed", 0)) - int(before.get("io_threaded_writes_processed", 0))
        meta["rss_kb"] = rss_kb(proc.pid)
        return measurements, meta
    except Exception as error:
        log.seek(0)
        tail = log.read()[-500:].strip()
        raise RuntimeError(f"{error}" + (f"\nserver log tail:\n{tail}" if tail else "")) from error
    finally:
        if client:
            client.close()
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        finally:
            log.close()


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
    try:
        server, client = cpu_set(args.server_cpu), cpu_set(args.client_cpu)
    except ValueError:
        parser.error("CPU lists must look like 2 or 8,10 or 8-10")
    if not server or not client:
        parser.error("CPU lists must include at least one CPU each")
    if server & client:
        parser.error("server and client CPUs must not overlap")
    if not (server | client) <= os.sched_getaffinity(0):
        parser.error("requested CPUs are not available to this process")
    if args.client_threads > len(client):
        parser.error("each client thread needs a separate CPU")
    if args.client_threads > 1:
        print("Multi threaded redis-benchmark may include up to 250 ms of shutdown time per test.")
    for label, count in (("Kovan --threads", args.threads), ("Redis --io-threads", args.io_threads)):
        if count > len(server):
            print(f"warning: {label} {count} exceeds the {len(server)} server CPUs", flush=True)
    print(subprocess.check_output(["redis-server", "--version"], text=True).strip())
    print(subprocess.check_output(["redis-benchmark", "--version"], text=True).strip())
    print("kovan", BIN)
    print(platform.platform(), vars(args), flush=True)
    samples = {"Redis": [], "Kovan": []}
    if args.io_threads > 1:
        samples = {"Redis": [], f"Redis io-threads {args.io_threads}": [], "Kovan": []}
    failures = {name: [] for name in samples}
    for n in range(args.rounds):
        names = list(samples)
        start = n % len(names)
        order = names[start:] + names[:start]
        for slot, name in enumerate(order):
            with tempfile.TemporaryDirectory() as work:
                try:
                    result, meta = execute(name, work, args)
                except Exception as error:
                    print(n + 1, name, "FAILED", error, flush=True)
                    failures[name].append(n + 1)
                    continue
            print(n + 1, name, result, flush=True)
            print(n + 1, name, "meta", {"order": slot + 1, **meta}, flush=True)
            samples[name].append(result)
    for depth in args.depths:
        for test in ("SET", "GET"):
            key = depth, test
            for name, runs in samples.items():
                if not runs:
                    print(name, key, "no successful rounds")
                    continue
                rates = [r[key][0] for r in runs]
                latency = statistics.median(r[key][1] for r in runs)
                print(name, key, "median ops/s", round(statistics.median(rates)), "p99 first read ms", round(latency, 3),
                      "rounds", f"{len(runs)}/{args.rounds}", "range", round(min(rates)), round(max(rates)))
    if any(failures.values()):
        print("failed rounds", {name: rounds for name, rounds in failures.items() if rounds})
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Measure local RESP throughput and end to end batch latency."""

import argparse
import json
import os
import pathlib
import platform
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
from integration import Client, frame, read, server


def rss(pid):
    path = pathlib.Path(f"/proc/{pid}/status")
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return None


def measure(c, cmd, pipeline, repetitions):
    payload = frame(*cmd) * pipeline
    delays = []
    start = time.perf_counter()
    for _ in range(repetitions):
        before = time.perf_counter_ns()
        c.sock.sendall(payload)
        for _ in range(pipeline):
            result = read(c.stream)
            if result not in (b"OK", b"k" * 64):
                raise RuntimeError(result)
        delays.append(time.perf_counter_ns() - before)
    elapsed = time.perf_counter() - start
    print(json.dumps(dict(command=cmd[0], clients=1, pipeline=pipeline,
                          ops_s=round(pipeline * repetitions / elapsed),
                          p99_batch_us=sorted(delays)[int(repetitions * .99)] // 1000)), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--soak", type=int, default=0, help="duration in seconds")
    parser.add_argument("--aof", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        start = time.monotonic()
        with server(directory, "--aof-enabled", str(options.aof).lower(),
                    "--snapshot-enabled", "false", "--log-level", "silent") as (number, proc):
            c = Client(number)
            print(json.dumps(dict(platform=platform.platform(), cores=os.cpu_count(), value_bytes=64,
                                  startup_ms=round((time.monotonic() - start) * 1000),
                                  aof=options.aof, idle_rss_kib=rss(proc.pid))), flush=True)
            for depth in (1, 32):
                measure(c, ["SET", "key", "k" * 64], depth, 1000)
                measure(c, ["GET", "key"], depth, 1000)
            started = last = time.monotonic()
            batches = 0
            while time.monotonic() - started < options.soak:
                c.sock.sendall((frame("SET", "k", batches) + frame("GET", "k")) * 32)
                for _ in range(32):
                    if read(c.stream) != b"OK" or read(c.stream) != str(batches).encode():
                        raise RuntimeError("soak mismatch")
                batches += 1
                if time.monotonic() - last >= 60:
                    last = time.monotonic()
                    print(json.dumps(dict(seconds=int(last - started), commands=batches * 64,
                                          rss_kib=rss(proc.pid))), flush=True)
                time.sleep(.1)
            c.close()
        print(json.dumps(dict(completed=True, soak_seconds=options.soak, commands=batches * 64)))


if __name__ == "__main__":
    main()

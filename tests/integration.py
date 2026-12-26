"""Exercise isolated Kovan processes and an optional disposable Redis reference."""

import concurrent.futures
import contextlib
import os
import pathlib
import random
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = os.environ.get("KOVAN_BIN", str(ROOT / ("kovan.exe" if os.name == "nt" else "kovan")))


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def frame(*args):
    values = [v if isinstance(v, bytes) else str(v).encode() for v in args]
    return b"*%d\r\n" % len(values) + b"".join(b"$%d\r\n" % len(v) + v + b"\r\n" for v in values)


def read(stream):
    line = stream.readline()
    if not line.endswith(b"\r\n"):
        raise EOFError(line)
    kind, content = line[:1], line[1:-2]
    if kind == b"+":
        return content
    if kind == b"-":
        return line[:-2]
    if kind == b":":
        return int(content)
    size = int(content)
    if size == -1:
        return None
    if kind == b"*":
        return [read(stream) for _ in range(size)]
    if kind != b"$":
        raise ValueError(line)
    data = stream.read(size)
    if stream.read(2) != b"\r\n":
        raise EOFError("bad bulk terminator")
    return data


class Client:
    def __init__(self, number, tls=None):
        self.sock = socket.create_connection(("127.0.0.1", number), 5)
        if tls:
            self.sock = tls.wrap_socket(self.sock, server_hostname="localhost")
        self.stream = self.sock.makefile("rb")

    def call(self, *args):
        self.sock.sendall(frame(*args))
        return read(self.stream)

    def close(self):
        self.stream.close()
        self.sock.close()


def eventually(check, timeout=10):
    deadline = time.monotonic() + timeout
    while True:
        try:
            if check():
                return
        except (OSError, EOFError):
            pass
        if time.monotonic() > deadline:
            raise TimeoutError("condition not reached")
        time.sleep(0.05)


@contextlib.contextmanager
def server(directory, *opts, password=""):
    number = port()
    env = {**os.environ, "KOVAN_PASSWORD": password}
    proc = subprocess.Popen([BIN, "--port", str(number), "--directory", str(directory), *opts], env=env)
    try:
        for _ in range(200):
            if proc.poll() is not None:
                raise RuntimeError("server exited")
            try:
                socket.create_connection(("127.0.0.1", number), 0.2).close()
                break
            except OSError:
                time.sleep(0.025)
        else:
            raise TimeoutError("server startup")
        yield number, proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                code = proc.wait(8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
            if os.name != "nt" and code:
                raise RuntimeError(f"shutdown returned {code}")


class Kovan(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)

    def client(self, number, tls=None):
        c = Client(number, tls)
        self.addCleanup(c.close)
        return c

    def test_config(self):
        path = self.root / "settings.toml"
        path.write_text('[server]\nport = 0\n')
        command = [BIN, "check-config", "--config", str(path)]
        env = {**os.environ, "KOVAN_PORT": "6381", "KOVAN_PASSWORD": ""}
        self.assertEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        env["KOVAN_PORT"] = "0"
        self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        command += ["--port", "6382"]
        self.assertEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        for options in [["--bind", "0.0.0.0"], ["--tls-enabled", "true"], ["--unknown", "1"], ["--threads", "0"],
                        ["--pubsub-queue", "0"], ["--username", ""], ["--disabled-commands", "FLUSHAL"],
                        ["--disabled-commands", "AUTH"]]:
            self.assertNotEqual(subprocess.run(command + options, env=env, capture_output=True).returncode, 0)
        missing = str(self.root / "missing.pem")
        for options in [["--bind", "::"], ["--bind", ""], ["--protected-mode", "TRUE"], ["--allow-replicaof", "yes"],
                        ["--password", "local-test"], ["--tls-enabled", "true", "--cert", missing, "--key", missing]]:
            self.assertNotEqual(subprocess.run(command + options, env=env, capture_output=True).returncode, 0, options)
        for options in [["--bind", "::1"], ["--bind", "localhost"], ["--bind", "0.0.0.0", "--protected-mode", "false"]]:
            self.assertEqual(subprocess.run(command + options, env=env, capture_output=True).returncode, 0, options)
        guarded = {**env, "KOVAN_PASSWORD": "local-test"}
        self.assertEqual(subprocess.run(command + ["--bind", "0.0.0.0"], env=guarded, capture_output=True).returncode, 0)
        moved = {**env, "KOVAN_PASSWORD_ENV": "KOVAN_TEST_SECRET", "KOVAN_TEST_SECRET": "local-test"}
        self.assertEqual(subprocess.run(command + ["--bind", "0.0.0.0"], env=moved, capture_output=True).returncode, 0)
        moved = {**guarded, "KOVAN_PASSWORD_ENV": "KOVAN_TEST_SECRET", "KOVAN_TEST_SECRET": ""}
        self.assertNotEqual(subprocess.run(command + ["--bind", "0.0.0.0"], env=moved, capture_output=True).returncode, 0)
        path.write_text('[security]\npassword = "local-test"\n')
        self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        path.write_text("[server")
        self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)

    def test_limits_and_databases(self):
        with server(self.root, "--max-memory", "4kb", "--backlog-size", "1kb") as (number, _):
            c = self.client(number)
            c.call("SET", "short", "value", "PX", 50)
            self.assertEqual(c.call("SELECT", 1), b"OK")
            self.assertIsNone(c.call("GET", "short"))
            self.assertEqual(c.call("SELECT", 0), b"OK")
            time.sleep(.15)
            self.assertEqual(c.call("PTTL", "short"), -2)
            identity, offset, _ = c.call("PSYNC", "?", -1)
            for i in range(40):
                self.assertEqual(c.call("SET", i, b"x" * 512), b"OK")
            self.assertLess(c.call("DBSIZE"), 10)
            self.assertEqual(c.call("GET", 39), b"x" * 512)
            _, latest, snapshot = c.call("PSYNC", identity, offset)
            self.assertIn(b"x" * 512, snapshot)
            self.assertEqual(c.call("PSYNC", identity, latest)[2], b"")
            c.call("SET", "delta", "next")
            self.assertIn(b"next", c.call("PSYNC", identity, latest)[2])
        with server(self.root / "limited", "--max-memory", "1kb", "--eviction-policy", "noeviction") as (number, _):
            c = self.client(number)
            self.assertTrue(c.call("SET", "big", b"x" * 2048).startswith(b"-OOM"))
            self.assertIsNone(c.call("GET", "big"))

    def test_cli_and_metrics(self):
        metrics = port()
        with server(self.root, "--metrics-enabled", "true", "--metrics-port", str(metrics),
                    "--log-format", "json", password="local-test") as (number, _):
            c = self.client(number)
            self.assertEqual(c.call("AUTH", "local-test"), b"OK")
            value = b"x\x00\r\n" * 32768
            self.assertEqual(c.call("SET", "large", value), b"OK")
            result = subprocess.check_output(
                [BIN, "cli", "--port", str(number), "--", "MGET", "missing", "large"],
                env={**os.environ, "KOVAN_PASSWORD": "local-test"}, timeout=10)
            self.assertEqual(result, b"*2\r\n$-1\r\n$131072\r\n" + value + b"\r\n")
            with socket.create_connection(("127.0.0.1", metrics), 3) as sock:
                sock.sendall(b"GET /metrics HTTP/1.0\r\n\r\n")
                with sock.makefile("rb") as stream:
                    body = stream.read()
                self.assertIn(b"HTTP/1.1 200 OK", body)
                self.assertIn(b"kovan_commands_total ", body)
                self.assertNotIn(b"local-test", body)
            self.assertTrue(self.client(number).call("GET", "large").startswith(b"-NOAUTH"))
            try:
                addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
            except socket.gaierror:
                addresses = []
            for address in {info[4][0] for info in addresses}:
                if address.startswith("127."):
                    continue
                with socket.socket() as probe:
                    try:
                        probe.bind((address, 0))
                    except OSError:
                        continue
                    probe.settimeout(1)
                    with self.assertRaises(OSError):
                        probe.connect((address, metrics))

    def test_protocol(self):
        with server(self.root) as (number, _):
            c = self.client(number)
            value = b"\x00\r\n\xff" * 6000
            data = frame("set", b"", value) + frame("GET", b"") + frame("ping")
            for start in range(0, len(data), 37):
                c.sock.sendall(data[start:start + 37])
            self.assertEqual([read(c.stream) for _ in range(3)], [b"OK", value, b"PONG"])
            for invalid in (b"*65537\r\n", b"*1\r\n$16777217\r\n", b"*1\r\n$2147483648\r\n"):
                malformed = self.client(number)
                malformed.sock.sendall(invalid)
                self.assertTrue(read(malformed.stream).startswith(b"-ERR"))
            c.sock.sendall(b"*1\r\n$-5\r\n")
            self.assertTrue(read(c.stream).startswith(b"-ERR"))
            self.assertEqual(self.client(number).call("PING"), b"PONG")

    def test_pipeline_replies(self):
        with server(self.root, "--snapshot-enabled", "false") as (number, proc):
            c = self.client(number)
            key = b"bin\x00\r\n"
            value = bytes(range(256)) * 17
            pipeline = [("SET", key, value), ("GET", key), ("GET", "absent"), ("PING", "ok"),
                        ("SET", key, "ignored", "NX"), ("gEt", key), ("INCR", "counter")]
            c.sock.sendall(b"".join(frame(*command) for command in pipeline) * 80)
            for i in range(80):
                self.assertEqual([read(c.stream) for _ in pipeline],
                                 [b"OK", value, None, b"ok", None, value, i + 1])
            c.sock.sendall(frame("SET", "last", value) + frame("GET", "last") + b"*2\r\n$3\r\nGET\r\n$4\r\n")
            self.assertEqual(read(c.stream), b"OK")
            self.assertEqual(read(c.stream), value)
            c.sock.sendall(b"last\r\n")
            self.assertEqual(read(c.stream), value)
            proc.kill()
            proc.wait()
        with server(self.root, "--snapshot-enabled", "false") as (number, _):
            c = self.client(number)
            self.assertEqual(c.call("GET", "last"), value)
            self.assertEqual(c.call("GET", "counter"), b"80")

    def test_slow_reader_keeps_its_own_replies(self):
        with server(self.root, "--threads", "1", "--aof-enabled", "false") as (number, _):
            slow, fast = self.client(number), self.client(number)
            value = bytes(range(256)) * 256
            self.assertEqual(slow.call("SET", "slow", value), b"OK")
            self.assertEqual(fast.call("SET", "fast", value[::-1]), b"OK")
            slow.sock.sendall(frame("GET", "slow") * 96)
            fast.sock.sendall(frame("GET", "fast") * 8)
            for _ in range(8):
                self.assertEqual(read(fast.stream), value[::-1])
            for _ in range(96):
                self.assertEqual(read(slow.stream), value)
            self.assertEqual(slow.call("PING"), b"PONG")

    def test_large_fragmented_string(self):
        with server(self.root, "--aof-enabled", "false", "--snapshot-enabled", "false") as (number, _):
            c = self.client(number)
            value = bytes(range(256)) * 8192
            c.sock.sendall(frame("PING") + frame("SET", "blob", value)[:256])
            self.assertEqual(read(c.stream), b"PONG")
            c.sock.sendall(frame("SET", "blob", value)[256:] + frame("GET", "blob") + frame("PING"))
            self.assertEqual(read(c.stream), b"OK")
            self.assertEqual(read(c.stream), value)
            self.assertEqual(read(c.stream), b"PONG")

    def test_types(self):
        with server(self.root) as (number, _):
            c = self.client(number)
            for request, expected in [
                ("set k 2 nx", b"OK"), ("set k 9 nx", None), ("incrby k 3", 5),
                ("get k", b"5"), ("hset h a 1 b 2", 2), ("hincrby h a 9", 10),
                ("hmget h a b c", [b"10", b"2", None]), ("lpush q a b", 2),
                ("rpush q c", 3), ("lrange q 0 -1", [b"b", b"a", b"c"]),
                ("lrem q -1 a", 1), ("rpop q", b"c"), ("sadd s a a b", 2),
                ("sadd t b", 1), ("sinter s t", [b"b"]), ("sdiff s t", [b"a"]),
                ("zadd z 2 b 1 a", 2), ("zrange z 0 -1 withscores", [b"a", b"1", b"b", b"2"]),
                ("zincrby z 2 a", b"3"), ("zrank z b", 0), ("select 1", b"OK"),
                ("dbsize", 0), ("select 0", b"OK"), ("pexpire k 20", 1),
            ]:
                self.assertEqual(c.call(*request.split()), expected, request)
            time.sleep(0.04)
            self.assertEqual(c.call("ttl", "k"), -2)
            self.assertTrue(c.call("get", "h").startswith(b"-WRONGTYPE"))

    def test_concurrency(self):
        with server(self.root, "--aof-enabled", "false") as (number, _):
            c = self.client(number)
            c.call("WATCH", "counter")
            def worker(_):
                client = Client(number)
                try:
                    client.sock.sendall(frame("INCR", "counter") * 100)
                    return [read(client.stream) for _ in range(100)]
                finally:
                    client.close()
            with concurrent.futures.ThreadPoolExecutor(12) as pool:
                result = sorted(x for row in pool.map(worker, range(12)) for x in row)
            self.assertEqual(result, list(range(1, 1201)))
            self.assertEqual(c.call("MULTI"), b"OK")
            self.assertEqual(c.call("GET", "counter"), b"QUEUED")
            self.assertIsNone(c.call("EXEC"))
            c.call("MULTI")
            c.call("INCR", "counter")
            c.call("GET", "counter")
            self.assertEqual(c.call("EXEC"), [1201, b"1201"])

    def test_parallel_pipelines(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4") as (number, _):
            def worker(n):
                client = Client(number)
                try:
                    client.sock.sendall(b"".join(frame("SET", f"k{n}:{i}", f"v{n}:{i}") + frame("GET", f"k{n}:{i}") +
                                                 frame("INCR", "shared") for i in range(200)))
                    return n, [read(client.stream) for _ in range(600)]
                finally:
                    client.close()
            with concurrent.futures.ThreadPoolExecutor(32) as pool:
                results = list(pool.map(worker, range(64)))
            counts = []
            for n, replies in results:
                for i in range(200):
                    self.assertEqual(replies[3 * i:3 * i + 2], [b"OK", f"v{n}:{i}".encode()])
                    counts.append(replies[3 * i + 2])
            self.assertEqual(sorted(counts), list(range(1, 64 * 200 + 1)))
            self.assertEqual(self.client(number).call("DBSIZE"), 64 * 200 + 1)

    def test_parallel_transactions(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4") as (number, _):
            def writer(_):
                client = Client(number)
                try:
                    client.sock.sendall((frame("MULTI") + frame("INCR", "a") + frame("INCR", "b") + frame("EXEC")) * 100)
                    replies = [read(client.stream) for _ in range(400)]
                    return [replies[i] for i in range(3, 400, 4)]
                finally:
                    client.close()
            def reader(_):
                client = Client(number)
                try:
                    return [client.call("MGET", "a", "b") for _ in range(200)]
                finally:
                    client.close()
            with concurrent.futures.ThreadPoolExecutor(12) as pool:
                writes = [pool.submit(writer, n) for n in range(8)]
                reads = [pool.submit(reader, n) for n in range(4)]
                for task in writes:
                    for a, b in task.result():
                        self.assertEqual(a, b)
                for task in reads:
                    for a, b in task.result():
                        self.assertEqual(a, b)
            self.assertEqual(self.client(number).call("MGET", "a", "b"), [b"800", b"800"])

    def test_pubsub(self):
        with server(self.root) as (number, _):
            c = self.client(number)
            self.assertEqual(c.call("psubscribe", "log:*"), [b"psubscribe", b"log:*", 1])
            self.assertEqual(self.client(number).call("publish", "log:1", "value"), 1)
            self.assertEqual(read(c.stream), [b"pmessage", b"log:*", b"log:1", b"value"])

    def test_idle_timeout_spares_subscribers(self):
        cert, key = str(self.root / "cert.pem"), str(self.root / "key.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", key, "-out", cert], check=True, capture_output=True)
        secure = ["--tls-enabled", "true", "--cert", cert, "--key", key]
        for name, options in [("plain", []), ("threads", ["--threads", "2"]), ("tls", secure)]:
            with self.subTest(name), server(self.root / name, "--timeout", "1", *options) as (number, _):
                tls = ssl.create_default_context(cafile=cert) if name == "tls" else None
                sub, idle = self.client(number, tls), self.client(number, tls)
                self.assertEqual(sub.call("SUBSCRIBE", "news"), [b"subscribe", b"news", 1])
                self.assertEqual(idle.call("PING"), b"PONG")
                time.sleep(2.5)
                self.assertEqual(idle.stream.read(), b"")
                self.assertEqual(self.client(number, tls).call("PUBLISH", "news", "late"), 1)
                self.assertEqual(read(sub.stream), [b"message", b"news", b"late"])

    def test_full_subscriber_is_disconnected(self):
        with server(self.root, "--pubsub-queue", "8", "--aof-enabled", "false") as (number, _):
            sub, pub = self.client(number), self.client(number)
            self.assertEqual(sub.call("SUBSCRIBE", "news"), [b"subscribe", b"news", 1])
            pub.sock.sendall(frame("PUBLISH", "news", "x") * 50)
            self.assertEqual([read(pub.stream) for _ in range(50)], [1] * 8 + [0] * 42)
            for _ in range(8):
                self.assertEqual(read(sub.stream), [b"message", b"news", b"x"])
            self.assertEqual(sub.stream.read(), b"")
            again = self.client(number)
            self.assertEqual(again.call("SUBSCRIBE", "news"), [b"subscribe", b"news", 1])
            self.assertEqual(pub.call("PUBLISH", "news", "y"), 1)

    def test_username_and_disabled_commands(self):
        with server(self.root, "--username", "app", "--disabled-commands", "FLUSHALL,KEYS",
                    password="local-test") as (number, _):
            c = self.client(number)
            self.assertTrue(c.call("AUTH", "default", "local-test").startswith(b"-WRONGPASS"))
            self.assertEqual(c.call("AUTH", "app", "local-test"), b"OK")
            self.assertTrue(c.call("FLUSHALL").startswith(b"-NOPERM"))
            self.assertEqual(c.call("SET", "k", "v"), b"OK")
            result = subprocess.run([BIN, "ping", "--port", str(number), "--username", "app"],
                                    env={**os.environ, "KOVAN_PASSWORD": "local-test"}, timeout=10)
            self.assertEqual(result.returncode, 0)

    def test_parallel_pubsub(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4") as (number, _):
            done = []
            def publisher(p):
                client = Client(number)
                try:
                    i = 0
                    while not done:
                        client.sock.sendall(b"".join(frame("PUBLISH", "news", f"{p}:{i + j}") for j in range(16)))
                        for _ in range(16):
                            read(client.stream)
                        i += 16
                finally:
                    client.close()
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                tasks = [pool.submit(publisher, p) for p in range(4)]
                try:
                    for _ in range(20):
                        sub = Client(number)
                        try:
                            self.assertEqual(sub.call("SUBSCRIBE", "news"), [b"subscribe", b"news", 1])
                            last = {}
                            for _ in range(50):
                                kind, channel, text = read(sub.stream)
                                self.assertEqual((kind, channel), (b"message", b"news"))
                                p, i = map(int, text.split(b":"))
                                self.assertGreater(i, last.get(p, -1))
                                last[p] = i
                        finally:
                            sub.close()
                finally:
                    done.append(True)
                    for task in tasks:
                        task.result()

    def test_parallel_recovery(self):
        with server(self.root, "--threads", "4") as (number, proc):
            def worker(n):
                client = Client(number)
                try:
                    client.sock.sendall(b"".join(frame("INCR", f"c{n}") + frame("SET", f"k{n}:{i}", i) for i in range(250)))
                    return [read(client.stream) for _ in range(500)][-2]
                finally:
                    client.close()
            with concurrent.futures.ThreadPoolExecutor(16) as pool:
                self.assertEqual(list(pool.map(worker, range(16))), [250] * 16)
            proc.kill()
            proc.wait()
        subprocess.run([BIN, "check-aof", "--directory", str(self.root)], check=True, capture_output=True)
        with server(self.root) as (number, _):
            c = self.client(number)
            self.assertEqual(c.call("MGET", *[f"c{n}" for n in range(16)]), [b"250"] * 16)
            self.assertEqual(c.call("DBSIZE"), 16 * 251)
            self.assertEqual(c.call("MGET", *[f"k{n}:249" for n in range(16)]), [b"249"] * 16)

    @unittest.skipIf(os.name == "nt", "terminate does not send SIGTERM on Windows")
    def test_shutdown_with_pending_writes(self):
        with server(self.root, "--threads", "4") as (number, proc):
            c = self.client(number)
            self.assertEqual(c.call("SET", "large", b"x" * 131072), b"OK")
            clients = [self.client(number) for _ in range(12)]
            for client in clients:
                client.sock.sendall(frame("GET", "large") * 128)
            self.assertEqual(c.call("PING"), b"PONG")
            proc.terminate()
            self.assertEqual(proc.wait(8), 0)
        with server(self.root) as (number, _):
            self.assertEqual(self.client(number).call("GET", "large"), b"x" * 131072)

    def test_malformed_mixed_pipeline(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4") as (number, _):
            c = self.client(number)
            # big enough that its two GET replies cross the 64 KiB batch the engine answers per lock
            value = b"v\r\n" * 30000
            head = (frame("SET", "a", value) + frame("GET", "a") + frame("MULTI") + frame("INCR", "n") +
                    frame("EXEC") + frame("get", "a"))
            for start in range(0, len(head), 1021):
                c.sock.sendall(head[start:start + 1021])
            self.assertEqual([read(c.stream) for _ in range(6)], [b"OK", value, b"OK", b"QUEUED", [1], value])
            tail = frame("SET", "b", "1")
            c.sock.sendall(tail[:9])
            self.assertEqual(self.client(number).call("PING"), b"PONG")
            c.sock.sendall(tail[9:] + frame("PING") + b"*2\r\n$3\r\nGET\r\n$1\r\nab\r\n" + frame("SET", "after", "x"))
            self.assertEqual(read(c.stream), b"OK")
            self.assertEqual(read(c.stream), b"PONG")
            self.assertEqual(read(c.stream), b"-ERR Protocol error")
            self.assertEqual(c.stream.read(), b"")
            bulk = self.client(number)
            body = b"*3\r\n$3\r\nSET\r\n$1\r\nk\r\n$70000\r\n" + b"w" * 70000 + b"XX"
            for start in range(0, len(body), 9000):
                bulk.sock.sendall(body[start:start + 9000])
            self.assertEqual(read(bulk.stream), b"-ERR Protocol error")
            self.assertEqual(bulk.stream.read(), b"")
            self.assertEqual(self.client(number).call("MGET", "b", "after", "k", "n"), [b"1", None, None, b"1"])

    def test_stalled_frames_do_not_block_others(self):
        for threads in ("1", "4"):
            with server(self.root / threads, "--aof-enabled", "false", "--threads", threads) as (number, _):
                body = frame("SET", "big", b"y" * 200000)
                stalled = self.client(number)
                header = self.client(number)
                other = self.client(number)
                stalled.sock.sendall(body[:100])
                header.sock.sendall(b"*2\r\n$3\r\nGE")
                self.assertEqual(other.call("PING"), b"PONG")
                stalled.sock.sendall(body[100:150000])
                self.assertEqual(other.call("SET", "x", "1"), b"OK")
                header.sock.sendall(b"T\r\n$1\r\nx\r\n")
                self.assertEqual(read(header.stream), b"1")
                self.assertEqual(other.call("GET", "big"), None)
                stalled.sock.sendall(body[150000:] + frame("STRLEN", "big"))
                self.assertEqual([read(stalled.stream) for _ in range(2)], [b"OK", 200000])

    def test_subscriber_pipeline_order(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4") as (number, _):
            sub = self.client(number)
            pub = self.client(number)
            data = frame("SUBSCRIBE", "ch") + frame("GET", "k") + frame("SET", "k", "v") + frame("PING")
            for i in range(len(data)):
                sub.sock.sendall(data[i:i + 1])
            refused = b"-ERR command not allowed while subscribed"
            self.assertEqual([read(sub.stream) for _ in range(4)],
                             [[b"subscribe", b"ch", 1], refused, refused, [b"pong", b""]])
            self.assertEqual(pub.call("PUBLISH", "ch", "m1"), 1)
            sub.sock.sendall(frame("PING", "after"))
            self.assertEqual(read(sub.stream), [b"message", b"ch", b"m1"])
            self.assertEqual(read(sub.stream), [b"pong", b"after"])
            sub.sock.sendall(frame("UNSUBSCRIBE", "ch") + frame("SET", "k", "v") + frame("GET", "k"))
            self.assertEqual([read(sub.stream) for _ in range(3)], [[b"unsubscribe", b"ch", 0], b"OK", b"v"])
            self.assertEqual(pub.call("PUBLISH", "ch", "m2"), 0)
            sub.sock.sendall(frame("SUBSCRIBE", "ch") + frame("QUIT"))
            self.assertEqual([read(sub.stream) for _ in range(2)], [[b"subscribe", b"ch", 1], b"OK"])
            self.assertEqual(sub.stream.read(), b"")
            eventually(lambda: pub.call("PUBLISH", "ch", "m3") == 0)

    def test_disconnects_release_sessions(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4", "--max-connections", "6") as (number, _):
            big = b"z" * 100000
            setup = Client(number)
            self.assertEqual(setup.call("SET", "big", big), b"OK")
            setup.close()
            for n in range(30):
                sock = socket.create_connection(("127.0.0.1", number), 5)
                try:
                    if n % 3 == 0:
                        sock.sendall(frame("GET", "big") * 64)
                    elif n % 3 == 1:
                        sock.sendall(frame("SET", "partial", big)[:5000])
                    else:
                        sock.sendall(frame("SUBSCRIBE", "gone") + b"*1\r\n$4\r\nPI")
                except OSError:
                    pass
                finally:
                    sock.close()
            def full():
                clients = []
                try:
                    for _ in range(6):
                        clients.append(Client(number))
                    if any(c.call("PING") != b"PONG" for c in clients):
                        return False
                    info = clients[0].call("INFO")
                    return b"connected_clients:6\r\n" in info and clients[0].call("PUBLISH", "gone", "x") == 0
                finally:
                    for c in clients:
                        c.close()
            eventually(full)
            c = self.client(number)
            self.assertEqual(c.call("EXISTS", "partial"), 0)
            self.assertEqual(c.call("STRLEN", "big"), 100000)

    def test_parallel_fragmented_pipelines(self):
        with server(self.root, "--aof-enabled", "false", "--threads", "4") as (number, _):
            rounds = 40
            def worker(n):
                client = Client(number)
                rng = random.Random(n)
                values = [bytes([65 + n, 48 + i % 10]) * 3000 for i in range(rounds)]
                data = b"".join(frame("SET", f"k{n}", values[i]) + frame("GET", f"k{n}") + frame("INCR", "shared") +
                                frame("MULTI") + frame("INCR", f"c{n}") + frame("GET", f"k{n}") + frame("EXEC")
                                for i in range(rounds))
                def send():
                    start = 0
                    while start < len(data):
                        size = rng.randint(1, 5000)
                        client.sock.sendall(data[start:start + size])
                        start += size
                sender = threading.Thread(target=send)
                sender.start()
                try:
                    shared = []
                    for i in range(rounds):
                        replies = [read(client.stream) for _ in range(7)]
                        shared.append(replies[2])
                        self.assertEqual(replies[:2] + replies[3:], [b"OK", values[i], b"OK", b"QUEUED", b"QUEUED",
                                                                     [i + 1, values[i]]], (n, i))
                    return shared
                finally:
                    sender.join()
                    client.close()
            with concurrent.futures.ThreadPoolExecutor(16) as pool:
                counts = sorted(x for row in pool.map(worker, range(16)) for x in row)
            self.assertEqual(counts, list(range(1, 16 * rounds + 1)))

    def test_recovery(self):
        with server(self.root, "--aof-fsync", "always") as (number, proc):
            c = self.client(number)
            c.call("HSET", "h", "k", "first")
            self.assertEqual(c.call("save"), b"OK")
            c.call("HSET", "h", "k", "second")
            proc.kill()
            proc.wait()
        with server(self.root) as (number, _):
            self.assertEqual(self.client(number).call("hget", "h", "k"), b"second")
        with server(self.root, "--aof-enabled", "false") as (number, _):
            self.assertEqual(self.client(number).call("hget", "h", "k"), b"first" if os.name == "nt" else b"second")
        with (self.root / "append.kvn").open("ab") as f:
            f.write(b"KV1 10")
        check = subprocess.run([BIN, "check-aof", "--directory", str(self.root)], capture_output=True)
        self.assertNotEqual(check.returncode, 0)

    def test_changed_fields_survive_a_crash(self):
        rng = random.Random(7)
        def change(c):
            field = f"f{rng.randrange(40)}"
            c.call(*rng.choice([
                ("HSET", "h", field, rng.random()), ("HDEL", "h", field), ("HINCRBY", "n", field, 3),
                ("SADD", "s", field), ("SREM", "s", field), ("ZADD", "z", rng.randrange(99), field),
                ("ZREM", "z", field), ("PEXPIRE", "h", 900000), ("HSETNX", "h", field, "x")]))
        def state(c):
            return [sorted(zip(*[iter(c.call("HGETALL", key))] * 2)) for key in ("h", "n")] + [
                sorted(c.call("SMEMBERS", "s")), c.call("ZRANGE", "z", 0, -1, "WITHSCORES"), c.call("PTTL", "h") > 0]
        with server(self.root, "--snapshot-enabled", "false") as (number, proc):
            c = self.client(number)
            for _ in range(1500):
                change(c)
            with server(self.root / "replica", "--primary", "127.0.0.1", "--primary-port", str(number)) as (follower, _):
                replica = self.client(follower)
                eventually(lambda: state(replica) == state(c))
                for _ in range(1500):
                    change(c)
                eventually(lambda: state(replica) == state(c))
            before = state(c)
            proc.kill()
            proc.wait()
        with server(self.root, "--snapshot-enabled", "false") as (number, _):
            self.assertEqual(state(self.client(number)), before)

    def test_log_is_rewritten(self):
        with server(self.root, "--snapshot-enabled", "false", "--aof-rewrite-size", "64kb") as (number, _):
            c = self.client(number)
            c.call("HSET", "h", *[x for i in range(500) for x in (f"f{i}", "v" * 20)])
            log = self.root / "append.kvn"
            size = log.stat().st_size
            self.assertEqual(c.call("HSET", "h", "f1", "w"), 0)
            eventually(lambda: size < log.stat().st_size < size + 200)
            for i in range(3000):
                c.sock.sendall(frame("SET", "k", "x" * 100))
                read(c.stream)
            self.assertGreater(3000 * 100, 4 * 65536)
            eventually(lambda: log.stat().st_size < 65536)
            self.assertEqual(c.call("SET", "last", "kept"), b"OK")
        with server(self.root, "--snapshot-enabled", "false") as (number, _):
            c = self.client(number)
            self.assertEqual(c.call("HGET", "h", "f1"), b"w")
            self.assertEqual(c.call("HLEN", "h"), 500)
            self.assertEqual(c.call("GET", "last"), b"kept")

    def test_storage_checks(self):
        with server(self.root) as (number, _):
            c = self.client(number)
            self.assertEqual(c.call("SET", "probe", "unique-marker"), b"OK")
            self.assertEqual(c.call("SAVE"), b"OK")
        for filename, command in [("dump.kvn", "check-snapshot"), ("append.kvn", "check-aof")]:
            file = self.root / filename
            check = [BIN, command, "--directory", str(self.root)]
            subprocess.run(check, check=True, capture_output=True)
            original = file.read_bytes()
            self.assertIn(b"unique-marker", original)
            file.write_bytes(original.replace(b"unique-marker", b"unique-broken"))
            self.assertNotEqual(subprocess.run(check, capture_output=True).returncode, 0)
        blocked = self.root / "unwritable"
        blocked.write_bytes(b"preserve")
        result = subprocess.run([BIN, "--directory", str(blocked), "--port", str(port())],
                                capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(blocked.read_bytes(), b"preserve")

    def test_replication(self):
        with server(self.root / "one", "--backlog-size", "1kb") as (primary, _):
            source = self.client(primary)
            source.call("set", "key", "base")
            with server(self.root / "two", "--primary", "127.0.0.1", "--primary-port", str(primary)) as (number, _):
                replica = self.client(number)
                self.assertTrue(replica.call("set", "key", 0).startswith(b"-READONLY"))
                for value in [b"base", b"next", b"after reconnect"]:
                    if value == b"after reconnect":
                        source.call("set", "padding", b"x" * 4096)
                    source.call("set", "key", value)
                    for _ in range(60):
                        if replica.call("get", "key") == value:
                            break
                        time.sleep(0.05)
                    self.assertEqual(replica.call("get", "key"), value)

    def test_tls(self):
        cert = str(self.root / "cert.pem")
        key = str(self.root / "key.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", key, "-out", cert], check=True, capture_output=True)
        check = [BIN, "check-config", "--tls-enabled", "true", "--cert", cert, "--key", key]
        self.assertEqual(subprocess.run(check, env={**os.environ, "KOVAN_PASSWORD": ""}, capture_output=True).returncode, 0)
        for invalid_key in [cert, str(self.root)]:
            result = subprocess.run([*check[:-1], invalid_key], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"Configuration OK", result.stdout)
        with server(self.root, "--tls-enabled", "true", "--cert", cert, "--key", key, password="example") as (number, _):
            c = self.client(number, ssl.create_default_context(cafile=cert))
            self.assertTrue(c.call("get", "key").startswith(b"-NOAUTH"))
            self.assertEqual(c.call("AUTH", "example"), b"OK")
            self.assertEqual(c.call("PING"), b"PONG")
            with self.assertRaises(ssl.SSLError):
                self.client(number, ssl.create_default_context())
            plain = self.client(number)
            plain.sock.settimeout(3)
            try:
                reply = plain.call("PING")
            except (OSError, EOFError, ValueError):
                reply = None
            self.assertNotEqual(reply, b"PONG")

    @unittest.skipUnless(os.getenv("REFERENCE_PORT"), "requires disposable Redis")
    def test_redis(self):
        with server(self.root) as (number, _):
            local = self.client(number)
            reference = self.client(int(os.environ["REFERENCE_PORT"]))
            for line in ["PING", "SET k 1", "APPEND k 2", "GET k", "INCR k", "MGET k missing",
                         "HSET h x 1", "HINCRBY h x 2", "LPUSH q x y z", "LRANGE q 0 -1",
                         "SADD s a b a", "SCARD s", "ZADD z 3 a 1 b", "ZRANGE z 0 -1 WITHSCORES",
                         "MULTI", "DEL k h q s z", "EXEC"]:
                self.assertEqual(local.call(*line.split()), reference.call(*line.split()), line)


if __name__ == "__main__":
    unittest.main(verbosity=2)

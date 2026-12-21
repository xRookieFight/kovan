"""Exercise isolated Kovan processes and an optional disposable Redis reference."""

import concurrent.futures
import contextlib
import os
import pathlib
import socket
import ssl
import subprocess
import tempfile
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
        for options in [["--bind", "0.0.0.0"], ["--tls-enabled", "true"], ["--unknown", "1"], ["--threads", "0"]]:
            self.assertNotEqual(subprocess.run(command + options, env=env, capture_output=True).returncode, 0)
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
        with server(self.root, "--tls-enabled", "true", "--cert", cert, "--key", key, password="example") as (number, _):
            c = self.client(number, ssl.create_default_context(cafile=cert))
            self.assertTrue(c.call("get", "key").startswith(b"-NOAUTH"))
            self.assertEqual(c.call("AUTH", "example"), b"OK")
            self.assertEqual(c.call("PING"), b"PONG")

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

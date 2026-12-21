"""Hold simultaneous loopback connections and verify each one twice."""

import argparse
import concurrent.futures
import contextlib
import json
import socket
import tempfile
import time

from run import frame, rss, server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--clients", type=int, default=10000)
    count = parser.parse_args().clients
    ping = frame("PING")
    with tempfile.TemporaryDirectory() as work, server(
        work, "--max-connections", str(count), "--aof-enabled", "false",
        "--snapshot-enabled", "false", "--log-level", "silent", "--timeout", "1800"
    ) as (port, proc), contextlib.ExitStack() as stack:
        start = time.monotonic()
        clients = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            for sock in pool.map(socket.create_connection, [("127.0.0.1", port)] * count, [30] * count):
                clients.append(stack.enter_context(sock))
                sock.sendall(ping)
                if sock.recv(7, socket.MSG_WAITALL) != b"+PONG\r\n":
                    raise ValueError("unexpected greeting")
        for sock in clients:
            sock.sendall(ping)
        for sock in clients:
            if sock.recv(7, socket.MSG_WAITALL) != b"+PONG\r\n":
                raise ValueError("connection lost")
        print(json.dumps(dict(clients=count, rss_kib=rss(proc.pid),
                              elapsed_s=round(time.monotonic() - start, 3))))


if __name__ == "__main__":
    main()

import os
import redis

client = redis.Redis(host="127.0.0.1", socket_connect_timeout=3, port=int(os.environ.get("KOVAN_PORT", "6379")), protocol=2)
assert client.set("python", "works")
assert client.get("python") == b"works"
client.close()

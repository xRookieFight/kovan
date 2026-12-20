import os
import redis

client = redis.Redis(port=int(os.environ.get("KOVAN_PORT", "6379")), protocol=2)
assert client.set("python", "works")
assert client.get("python") == b"works"
client.close()

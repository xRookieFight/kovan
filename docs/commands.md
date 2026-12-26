# RESP2 command reference

Send an array of bulk strings. The server accepts pipelined and fragmented requests. Each bulk argument can contain up to 16 MiB. Keep requests below 32 MiB and 65536 arguments. A missing value returns a null bulk string. Error replies start with a minus sign.

| Area | Commands |
| :--- | :--- |
| Connection | PING, ECHO, AUTH, SELECT, HELLO, CLIENT, QUIT |
| Strings | SET, SETEX, SETNX, GET, GETDEL, MGET, MSET, STRLEN, APPEND, INCR, INCRBY, INCRBYFLOAT, DECR, DECRBY |
| Keys | DEL, EXISTS, TYPE, RENAME, RENAMENX, KEYS, SCAN, RANDOMKEY, DBSIZE, FLUSHDB, FLUSHALL |
| Expiry | EXPIRE, PEXPIRE, EXPIREAT, PEXPIREAT, TTL, PTTL, PERSIST |
| Hashes | HSET, HSETNX, HGET, HMGET, HGETALL, HDEL, HEXISTS, HLEN, HKEYS, HVALS, HINCRBY, HINCRBYFLOAT |
| Lists | LPUSH, RPUSH, LPOP, RPOP, LRANGE, LINDEX, LLEN, LSET, LREM |
| Sets | SADD, SREM, SISMEMBER, SMISMEMBER, SCARD, SMEMBERS, SPOP, SUNION, SINTER, SDIFF |
| Sorted sets | ZADD, ZREM, ZINCRBY, ZRANK, ZREVRANK, ZSCORE, ZCARD, ZRANGE, ZREVRANGE |
| Transactions | WATCH, UNWATCH, MULTI, EXEC, DISCARD |
| Pub/Sub | PUBLISH, SUBSCRIBE, UNSUBSCRIBE, PSUBSCRIBE, PUNSUBSCRIBE |
| Administration | INFO, TIME, CONFIG GET, COMMAND, SAVE, BGSAVE, BGREWRITEAOF, LASTSAVE, ROLE, REPLICAOF, PSYNC |

## Compatibility notes

SET accepts NX or XX for conditional updates, GET to return the previous string value, KEEPTTL to preserve an existing deadline, and EX, PX, EXAT or PXAT for relative or Unix epoch expiry, in any order. TTL returns negative two for absent keys and negative one for keys without a deadline. SCAN accepts MATCH and COUNT. Patterns support * and ?. Avoid KEYS on large databases.

INCRBYFLOAT and HINCRBYFLOAT compute with IEEE 754 Float64 and format results as plain decimals without exponents or trailing zeros, rounded to 15 significant digits (exact integers below 2^53 are printed verbatim). Redis uses platform long double with up to 17 fractional digits, so values needing more than 15 significant digits round earlier here.

Each subscriber has a queue of pubsub_queue messages, 1024 by default, which also carries the replies to its own commands. A subscriber whose queue is full is disconnected, as Redis disconnects one over its output buffer limit, and is excluded from the PUBLISH count. Subscribers are exempt from the idle timeout. Use a durable queue if delivery must be guaranteed.

Use ZRANGE with rank indexes and optional WITHSCORES. SPOP takes one key. HELLO, CLIENT and COMMAND implement a subset of Redis discovery. CONFIG GET exposes Kovan option names and accepts the Redis aliases save and appendonly. Background save commands can block request processing. PSYNC is specific to Kovan.

[Operations guide](index.md)

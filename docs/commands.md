# RESP2 command reference

Send an array of bulk strings. The server accepts pipelined and fragmented requests. Each bulk argument can contain up to 16 MiB. Keep requests below 32 MiB and 65536 arguments. A missing value returns a null bulk string. Error replies start with a minus sign.

| Area | Commands |
| :--- | :--- |
| Connection | PING, ECHO, AUTH, SELECT, HELLO, CLIENT, QUIT |
| Strings | SET, SETEX, SETNX, GET, GETDEL, MGET, MSET, STRLEN, APPEND, INCR, INCRBY, DECR, DECRBY |
| Keys | DEL, EXISTS, TYPE, RENAME, RENAMENX, KEYS, SCAN, RANDOMKEY, DBSIZE, FLUSHDB, FLUSHALL |
| Expiry | EXPIRE, PEXPIRE, EXPIREAT, PEXPIREAT, TTL, PTTL, PERSIST |
| Hashes | HSET, HGET, HMGET, HGETALL, HDEL, HEXISTS, HLEN, HKEYS, HVALS, HINCRBY |
| Lists | LPUSH, RPUSH, LPOP, RPOP, LRANGE, LINDEX, LLEN, LSET, LREM |
| Sets | SADD, SREM, SISMEMBER, SCARD, SMEMBERS, SPOP, SUNION, SINTER, SDIFF |
| Sorted sets | ZADD, ZREM, ZINCRBY, ZRANK, ZSCORE, ZCARD, ZRANGE, ZREVRANGE |
| Transactions | WATCH, UNWATCH, MULTI, EXEC, DISCARD |
| Pub/Sub | PUBLISH, SUBSCRIBE, UNSUBSCRIBE, PSUBSCRIBE, PUNSUBSCRIBE |
| Administration | INFO, TIME, CONFIG GET, COMMAND, SAVE, BGSAVE, BGREWRITEAOF, LASTSAVE, ROLE, REPLICAOF, PSYNC |

## Compatibility notes

SET accepts NX or XX for conditional updates. Use EX for seconds and PX for milliseconds. TTL returns negative two for absent keys and negative one for keys without a deadline. SCAN accepts MATCH and COUNT. Patterns support * and ?. Avoid KEYS on large databases.

Each subscriber has a queue of 128 messages. When the queue fills, new publications for that subscriber are dropped and excluded from the PUBLISH count. Replies to a subscribed client share that queue, so a client that sends a command while 128 entries are unread is disconnected, as Redis disconnects a subscriber over its output buffer limit. Use a durable queue if delivery must be guaranteed.

Use ZRANGE with rank indexes and optional WITHSCORES. SPOP takes one key. HELLO, CLIENT and COMMAND implement a subset of Redis discovery. CONFIG GET exposes Kovan option names and accepts the Redis aliases save and appendonly. Background save commands can block request processing. PSYNC is specific to Kovan.

[Operations guide](index.md)

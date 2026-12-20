import io.lettuce.core.ClientOptions;
import io.lettuce.core.RedisClient;
import io.lettuce.core.protocol.ProtocolVersion;
import redis.clients.jedis.Jedis;

/**
 * Checks RESP2 access through Jedis and Lettuce.
 * @author xRookieFight
 * @since 1.0.0
 */
public class Client {
    public static void main(String[] args) {
        int port = Integer.parseInt(System.getenv().getOrDefault("KOVAN_PORT", "6379"));
        try (var jedis = new Jedis("127.0.0.1", port)) {
            jedis.set("java", "works");
            if (!"works".equals(jedis.get("java"))) throw new AssertionError("Jedis failed");
        }
        var client = RedisClient.create("redis://127.0.0.1:" + port);
        client.setOptions(ClientOptions.builder().protocolVersion(ProtocolVersion.RESP2).build());
        try (var connection = client.connect()) {
            var commands = connection.sync();
            commands.set("lettuce", "works");
            if (!"works".equals(commands.get("lettuce"))) throw new AssertionError("Lettuce failed");
        } finally {
            client.shutdown();
        }
    }
}

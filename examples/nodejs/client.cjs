const Redis = require("ioredis");

async function main() {
  const client = new Redis({ port: Number(process.env.KOVAN_PORT || 6379) });
  try {
    await client.set("nodejs", "works");
    if (await client.get("nodejs") !== "works") throw new Error("GET failed");
  } finally {
    client.disconnect();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

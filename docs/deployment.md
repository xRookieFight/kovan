# Deploying Kovan

## Before starting

Build a release binary on the target platform or use Docker Compose. Set a unique password through KOVAN_PASSWORD. Keep the listener private and use TLS across hosts. Confirm that the operating system file descriptor limit exceeds max_connections plus open files and listeners.

Create a dedicated data directory owned by the service user. The container runs as UID 10001. Mount persistent storage at /data and keep space available for a second copy of the dataset during compaction. Avoid sharing a volume between servers.

## Health and maintenance

Run kovan ping with the service configuration. An authenticated PONG confirms the listener and request handler are responding. Check the local metrics endpoint for memory, evictions and connection growth. Monitor free space separately.

Before maintenance, stop client writes, issue SAVE and terminate the service gracefully. Verify a backup in an isolated directory. To roll back, use the matching binary and the backup taken before the upgrade. Keep clients disconnected until representative keys, expirations and database counts match.

## Distribution

The release workflow targets Linux on AMD64 and ARM64, macOS on ARM64 and Windows on AMD64. After publication, use bash scripts/install.sh or scripts/install.ps1 from a trusted checkout. The installers verify SHA256SUMS before copying the executable. KOVAN_RELEASE_URL overrides the source for local package tests. Only use a trusted source because it also supplies the checksums.

[Operations guide](index.md)

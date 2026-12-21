# Security

Kovan is under development. No release has been certified for production workloads. Security fixes target main until the first stable release.

Use [private vulnerability reporting](https://github.com/xRookieFight/kovan/security/advisories/new). Include the commit, platform, configuration with secrets removed, impact and a minimal reproduction. Keep sensitive material out of public issues. The maintainer will coordinate a fix and disclosure with the reporter.

## Deployment boundaries

* Keep the listener on loopback or behind a private firewall. Set KOVAN_PASSWORD through the service environment. Authentication grants access to every database and administrative command.
* Enable TLS for remote traffic. Protect the private key and use a certificate trusted by your clients. Replication peers must be trusted. Runtime REPLICAOF changes are disabled by default.
* Keep the data directory private. Snapshots and journals contain plaintext. CRC32 detects accidental corruption and provides no authenticity guarantee.
* The memory setting accounts for estimated dataset bytes. Use operating system memory and connection limits as well.
* The optional metrics endpoint listens on loopback without authentication.

See [deployment notes](docs/deployment.md) before operating a service.

# Kovan development guide

## Architecture

* Keep command arity and write classification in src/registry.iyi. Document supported behavior in docs/commands.md.
* Preserve binary data in src/protocol.iyi. Test fragmented requests and mixed pipelines when changing frame handling.
* Keep authentication, transactions and subscription ordering consistent across command paths in src/engine.iyi.
* Route mutations through Store so that expiry, recency and memory accounting stay consistent. Preserve batch boundaries and replay compatibility in Journal.
* Keep socket waits outside the engine lock. A write that can suspend needs a buffer owned by its connection.

## Verification

Use the compiler pinned in scripts/bootstrap.sh. Run make check, make release and python3 tests/integration.py. Use a disposable Redis instance for REFERENCE_PORT because the suite modifies data. Run bash scripts/clients.sh for client compatibility changes.

Keep secrets, local databases and build artifacts out of version control. Follow SECURITY.md for private reports. Include the environment and raw measurements for performance claims as described in benchmarks/README.md.

## Releases

Keep the version in src/main.iyi and the installer defaults in sync. Add changelogs/VERSION.md for each release and link it from CHANGELOG.md. Follow ROADMAP.md for validation. Tag the verified commit on main with v followed by the version. The release workflow publishes the corresponding Markdown file as the release notes.

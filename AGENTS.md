# Project instructions

Use English for code, tests and documentation. Read the affected modules and tests before editing. Keep changes focused. Use the pinned İyi compiler. Run make check and the relevant release tests. Never use an existing production database for integration tests.

Keep command arity and write classification in src/registry.iyi. Route mutations through Store and preserve transaction boundaries in Journal. Keep RESP strings binary safe. Document any protocol differences. Never commit secrets, binaries, local databases or benchmark claims without reproducible measurements.

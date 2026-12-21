# Testing Kovan

Run make check for the native suite, socket integration tests, formatting and configuration checks. Run make release and repeat python3 tests/integration.py to exercise the optimized binary.

For differential testing start an isolated redis-server --port 16379 --bind 127.0.0.1 --save '' --appendonly no in a temporary directory. Run REFERENCE_PORT=16379 python3 tests/integration.py from the repository root. The reference test is skipped when the variable is absent.

Run bash scripts/clients.sh with the toolchains for Python, Go, Java, Node.js and İyi plus redis-cli. The compatibility workflow provides a clean runner. Never point these tests at live data.

[Operations guide](index.md)

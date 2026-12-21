# Contributing

Start with the [issue forms](https://github.com/xRookieFight/kovan/issues/new/choose) or [Discussions](https://github.com/xRookieFight/kovan/discussions). Use the private reporting channel for vulnerabilities.

## Development

Install İyi 0.22.0, a native linker, Python 3.11 or newer, OpenSSL and Make. On Linux x86_64 or Apple Silicon, scripts/bootstrap.sh installs the pinned compiler into a directory you choose.

```sh
bash scripts/bootstrap.sh "$HOME/.local"
make check
make release
python3 tests/integration.py
```

Run the compatibility suite only against a disposable Redis instance. Set REFERENCE_PORT to its loopback port. The suite writes and deletes keys. See [testing](docs/testing.md) for details.

## Pull requests

Create a short branch such as feat/scan or fix/ttl. Keep each commit focused and use one imperative English title. Add tests to the closest suite. Update the command reference when replies, errors or options change. Explain the motivation, list verification steps and mention any storage or protocol impact.

Use the İyi formatter. Avoid unrelated reformatting. Measure performance in a release build and publish the environment, commands and raw results. Respect the [code of conduct](CODE_OF_CONDUCT.md).

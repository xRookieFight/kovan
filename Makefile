IYI ?= iyi
PYTHON ?= python3
PREFIX ?= $(HOME)/.local

.PHONY: build release test integration check format docker install clean benchmark
build:
	$(IYI) build src/main.iyi -o kovan
release:
	$(IYI) build --release src/main.iyi -o kovan
test:
	$(IYI) test tests
integration: build
	$(PYTHON) tests/integration.py
check: test integration
	$(IYI) fmt --check src tests
	./kovan check-config --config kovan.example.toml
format:
	$(IYI) fmt src tests
docker:
	docker build -t kovan:local .
install: release
	install -Dm755 kovan $(DESTDIR)$(PREFIX)/bin/kovan
clean:
	rm -f kovan kovan.exe
benchmark: release
	$(PYTHON) benchmarks/run.py

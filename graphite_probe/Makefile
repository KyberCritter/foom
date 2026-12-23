PYTHON ?= python3
VENV := .venv
V := $(VENV)/bin
STAMP := $(VENV)/.installed
TOOLCHAIN ?= $(GRAPHITE_TOOLCHAIN)

.PHONY: all tools venv build test test-model test-graphite test-switch test-tooling probe clean

all: test

venv: $(STAMP)

$(STAMP): requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(V)/python -m pip install --disable-pip-version-check -r requirements.txt
	@touch $(STAMP)

tools:
	@if [ -z "$(TOOLCHAIN)" ]; then \
		echo "Set GRAPHITE_TOOLCHAIN to a directory in an approved temp location" >&2; \
		exit 2; \
	fi
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" tools/bootstrap_toolchain.sh

build: venv
	@if [ -z "$(TOOLCHAIN)" ]; then \
		echo "Set GRAPHITE_TOOLCHAIN (run: make tools TOOLCHAIN=/approved/temp/dir)" >&2; \
		exit 2; \
	fi
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" $(V)/python -m tickprobe build --toolchain "$(TOOLCHAIN)" --output build/GraphiteTickProbe.ttf

test: build
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" $(V)/python -m unittest discover -s tests -t . -v

test-model: venv
	$(V)/python -m unittest tests.test_model -v

test-graphite: build
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" $(V)/python -m unittest tests.test_graphite -v

test-switch: build
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" $(V)/python -m unittest tests.test_switch -v

test-tooling: build
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" $(V)/python -m unittest tests.test_tooling -v

probe: build
	GRAPHITE_TOOLCHAIN="$(TOOLCHAIN)" $(V)/python -m tickprobe probe w..f --shaper graphite2 --json

clean:
	rm -rf build

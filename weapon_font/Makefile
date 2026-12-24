UV ?= uv
PYTHON := $(UV) run --locked python
TEXT ?= fffffffffffffffffff

.PHONY: all build test test-model test-source test-font test-oracle test-tooling probe clean

all: test

build:
	$(PYTHON) -m weaponfont build --output build/PistolTickProbe.ttf

test: build
	$(PYTHON) -m unittest discover -s tests -t . -v

test-model:
	$(PYTHON) -m unittest tests.test_source tests.test_model -v

test-source:
	$(PYTHON) -m unittest tests.test_source -v

test-font: build
	$(PYTHON) -m unittest tests.test_font -v

test-oracle: build
	$(PYTHON) -m unittest tests.test_oracle -v

test-tooling: build
	$(PYTHON) -m unittest tests.test_tooling -v

probe: build
	$(PYTHON) -m weaponfont probe "$(TEXT)" --font build/PistolTickProbe.ttf

clean:
	rm -rf build

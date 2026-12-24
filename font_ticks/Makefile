UV ?= uv
PYTHON := $(UV) run --locked python

.PHONY: all build test test-harfbuzz test-coretext probe clean

all: test

build:
	$(PYTHON) -m tickfont build --output build/TickTags.ttf

test: build
	$(PYTHON) -m unittest discover -s tests -t . -v

test-harfbuzz: build
	$(PYTHON) -m unittest tests.test_model tests.test_harfbuzz -v

test-coretext: build
	$(PYTHON) -m unittest tests.test_coretext -v

probe: build
	$(PYTHON) -m tickfont probe w..f --font build/TickTags.ttf

clean:
	rm -rf build

PYTHON ?= python3
VENV := .venv
V := $(VENV)/bin
STAMP := $(VENV)/.installed
TEXT ?= fffffffffffffffffff

.PHONY: all venv build test test-model test-source test-font test-oracle test-tooling probe clean

all: test

venv: $(STAMP)

$(STAMP): requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(V)/python -m pip install --disable-pip-version-check -r requirements.txt
	@touch $(STAMP)

build: venv
	$(V)/python -m weaponfont build --output build/PistolTickProbe.ttf

test: build
	$(V)/python -m unittest discover -s tests -t . -v

test-model: venv
	$(V)/python -m unittest tests.test_source tests.test_model -v

test-source: venv
	$(V)/python -m unittest tests.test_source -v

test-font: build
	$(V)/python -m unittest tests.test_font -v

test-oracle: build
	$(V)/python -m unittest tests.test_oracle -v

test-tooling: build
	$(V)/python -m unittest tests.test_tooling -v

probe: build
	$(V)/python -m weaponfont probe "$(TEXT)" --font build/PistolTickProbe.ttf

clean:
	rm -rf build

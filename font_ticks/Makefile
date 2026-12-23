PYTHON ?= python3
VENV := .venv
V := $(VENV)/bin
STAMP := $(VENV)/.installed

.PHONY: all venv build test test-harfbuzz test-coretext probe clean

all: test

venv: $(STAMP)

$(STAMP): requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(V)/python -m pip install --disable-pip-version-check -r requirements.txt
	@touch $(STAMP)

build: venv
	$(V)/python -m tickfont build --output build/TickTags.ttf

test: build
	$(V)/python -m unittest discover -s tests -t . -v

test-harfbuzz: build
	$(V)/python -m unittest tests.test_model tests.test_harfbuzz -v

test-coretext: build
	$(V)/python -m unittest tests.test_coretext -v

probe: build
	$(V)/python -m tickfont probe w..f --font build/TickTags.ttf

clean:
	rm -rf build

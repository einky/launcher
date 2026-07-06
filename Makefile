.PHONY: setup lint format test run-host preview send-input clean

PYTHON  ?= python3
VENV    ?= .venv
PIP     := $(VENV)/bin/pip
PY      := $(VENV)/bin/python
RUNTIME ?= ../runtime

# Pick venv python if present, else fall back to system (used by CI / quick runs).
PY_RUN := $(shell test -x $(VENV)/bin/python && echo $(VENV)/bin/python || echo $(PYTHON))

setup: $(VENV)/bin/activate
	$(PIP) install --upgrade pip
	$(PIP) install -e "$(RUNTIME)"
	$(PIP) install -e ".[dev]"

$(VENV)/bin/activate:
	$(PYTHON) -m venv $(VENV)

lint:
	$(VENV)/bin/ruff check src tests tools
	$(VENV)/bin/ruff format --check src tests tools
	$(VENV)/bin/mypy src tests

format:
	$(VENV)/bin/ruff check --fix src tests tools
	$(VENV)/bin/ruff format src tests tools

test:
	$(PY_RUN) -m pytest

# Run the launcher on the workstation: bind the frame server on :5333 and the
# input server on :5334, scanning the sibling games checkout. Attach the preview
# window (`make preview`) and a key sender (`make send-input`) in other shells.
run-host:
	EINKY_DISPLAY_BACKEND=tcp \
	EINKY_INPUT_SOURCE=tcp \
	EINKY_GAMES_DIR=$(CURDIR)/../games \
	EINKY_STATE_DIR=$(CURDIR)/.state \
	  $(PY_RUN) -m launcher.main

# Live preview window: connects to the frame server and renders each frame.
preview:
	$(PY_RUN) tools/dev_preview.py --host 127.0.0.1 --port 5333

# Interactive key sender: maps arrows/wasd + j/k/enter to button names.
send-input:
	$(PY_RUN) tools/send_input.py --host 127.0.0.1 --port 5334

clean:
	rm -rf build/ dist/ *.egg-info .state/ .pytest_cache
	find . -name __pycache__ -type d -exec rm -rf {} +

# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The Officina SDV Authors

# Path to an acc-demo checkout. "make acc-demo" builds it; "make scenarios" runs against it.
ACC_DEMO ?= ../acc-demo
RESULTS ?= results
BAZEL ?= bazelisk
PYTHON := uv run --locked python -I

.PHONY: help setup test scenarios acc-demo requirements clean

help:
	@echo "make setup        create the virtual environment from uv.lock"
	@echo "make test         run the unit tests"
	@echo "make acc-demo     build acc-demo in ACC_DEMO ($(ACC_DEMO))"
	@echo "make scenarios    run all scenarios against ACC_DEMO, results in RESULTS ($(RESULTS))"
	@echo "make requirements regenerate requirements.txt (with hashes) from uv.lock"

setup:
	uv sync --locked

test: setup
	$(PYTHON) -m pytest

acc-demo:
	cd $(ACC_DEMO) && $(BAZEL) build //src/...

scenarios: setup
	$(PYTHON) -m officina_validation run --acc-demo $(ACC_DEMO) --results $(RESULTS)

requirements:
	uv export --locked --no-emit-project --format requirements-txt -o requirements.txt

clean:
	rm -rf $(RESULTS) .pytest_cache

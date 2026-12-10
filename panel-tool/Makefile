# Dev setup with uv (https://docs.astral.sh/uv/). uv reads .python-version and installs
# Python 3.11.18 itself if it's missing.
.PHONY: setup test run lock

setup:  ## Create .venv with the locked runtime + dev dependencies
	uv sync --frozen

test: setup  ## Run the test suite
	uv run --frozen pytest -q

# Local dev server on http://127.0.0.1:8000 (SQLite under ./data). Dev-only key: set your own
# SECRET_KEY for anything that matters.
run: setup
	SECRET_KEY=$${SECRET_KEY:-dev-only-32+bytes-please} PANEL_TOOL_DATA_DIR=$${PANEL_TOOL_DATA_DIR:-./data} \
		uv run --frozen python -m app.server

lock:  ## Re-resolve uv.lock after editing pyproject.toml
	uv lock

.PHONY: setup test refresh check clean

setup:
	uv sync

test:
	uv run ruff check .
	uv run pytest

# Monthly manual rerun of the whole data build (see docs/RUNBOOK.md)
refresh:
	uv run python -m pipeline.run all

check:
	uv run python -m pipeline.run check

clean:
	uv run python -m pipeline.run clean

.PHONY: setup test refresh check publish clean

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

publish:
	uv run python -m pipeline.run publish --cycle 2024

clean:
	uv run python -m pipeline.run clean

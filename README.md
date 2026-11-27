# Open Influence Graph

Working title. An open-source, auto-updating site that shows how U.S. federal politicians connect to donors, PACs, companies, and lobbyists, using only public government filings. Every number links to the filing it came from.

Status: early scaffold. See [PLAN.md](PLAN.md) for the full design, data sources, and roadmap.

## Refresh the data

`make refresh` (or `uv run python -m pipeline.run all`) rebuilds everything from the public sources. See [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Develop

```
uv sync
uv run pytest
uv run ruff check .
```

## Licenses

- Code: Apache-2.0 ([LICENSE](LICENSE)).
- Derived data: CC0, with the FEC notice in [DATA_NOTICE.md](DATA_NOTICE.md). The license does not lift the FEC restriction on using contributor information.

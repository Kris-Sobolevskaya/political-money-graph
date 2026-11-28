# Who Funds Congress

An open-source, auto-updating site that shows how U.S. federal politicians connect to donors, PACs, companies, and lobbyists, using only public government filings. Every number links to the filing it came from.

Formerly called Open Influence Graph; the repo keeps its original name, `political-money-graph`.

Domain: whofundscongress.us (not live yet). Rules for contributors and AI agents: [AGENTS.md](AGENTS.md). Planned next: [docs/next-features.md](docs/next-features.md).

Status: the 2024 data build and the website's data files are done; the website is being designed. See [docs/STATUS.md](docs/STATUS.md) for where things stand and [PLAN.md](PLAN.md) for the full design and roadmap.

## Refresh the data

`make refresh` (or `uv run python -m pipeline.run all`) rebuilds everything from the public sources. `make publish` then writes the website's files to `published/`. See [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Docs

- [docs/STATUS.md](docs/STATUS.md): what is built, known gaps, open decisions
- [docs/ui-spec.md](docs/ui-spec.md): what the first version of the site shows
- [docs/published-data.md](docs/published-data.md): the files the site reads
- [docs/measurements.md](docs/measurements.md): counting rules and the checks behind them

## Develop

```
uv sync
uv run pytest
uv run ruff check .
```

## Licenses

- Code: Apache-2.0 ([LICENSE](LICENSE)).
- Derived data: CC0, with the FEC notice in [DATA_NOTICE.md](DATA_NOTICE.md). The license does not lift the FEC restriction on using contributor information.

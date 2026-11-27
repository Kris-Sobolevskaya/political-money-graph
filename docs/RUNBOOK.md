# Runbook: rerun the data build by hand

Run this about once a month, or whenever you want fresh FEC data. Nothing here runs automatically.

## One command

```
uv sync
uv run python -m pipeline.run all
```

`all` runs `fetch`, `stage`, `filings`, `build`, and `check` for the cycles 2020, 2022, 2024, and 2026. Add `--cycle 2024` (repeatable) to limit it. Each step can also be run alone:

| Step | What it does | Safe to repeat |
|---|---|---|
| `fetch` | Downloads FEC files and the congress-legislators lists into `raw/fec` and `raw/legislators`. Complete files are skipped; interrupted downloads resume. | Yes |
| `stage` | Checks every file against its contract in `pipeline/contracts/` and converts it to Parquet in `raw/parquet`. Stops with `SchemaDrift` if the FEC changed a file's format. | Yes |
| `build` | Builds core politician and committee tables, donor-to-committee edges, committee transfers, and independent expenditures. | Yes |
| `check` | Compares the results with the FEC's own summary totals. Exit code 1 if a check fails. | Yes |
| `filings` | Fetches FEC receipt dates through the API (needs `FEC_API_KEY`; slow). | Yes (cached) |
| `registries` | Downloads the GLEIF company-ID golden copy (0.5 GB, about 5 GB unzipped for a few minutes) and the IRS exempt-organization files (0.3 GB), and stages name lists to `raw/parquet/registry_*.parquet`. About 8 minutes in the 2026-11-11 run. Run it again to refresh them. | Yes |
| `resolve` | Employer table per cycle (fetches the SEC company list, and the registries if missing), then donor clusters for each `--state` you list (repeat `--state`; all 60 states and territories took about 6 minutes for 2024). States with fewer than 100 donor records are left unmerged. | Yes |
| `publish` | Writes the website's JSON files to `published/<cycle>/` (committed; see [published-data.md](published-data.md)). Run after `build` and `check`. | Yes |
| `clean` | Deletes downloaded zips and CSVs; keeps Parquet outputs and the filings cache. | Yes |

## Before you run

- Disk: the 2024 individual-contributions file is a 4.2 GB download that unpacks to 11 GB temporarily, so keep about 20 GB free per cycle.
- Time: the 2024 cycle took about 4 minutes to convert on a laptop after download; the download itself depends on your connection.
- API key: `filings` reads `FEC_API_KEY` from the environment or a `.env` file in the repo root. The first 2024 pull took about 24 minutes (77,039 filings, about 770 requests); later runs only fetch filing numbers not already in `raw/filings/`. `resolve` also reads `SEC_USER_AGENT` (project name plus a contact address) to fetch the SEC company list. `.env` is git-ignored; never commit it. Get a free key at api.data.gov/signup.

## Reading the results

- `check` prints PASS or FAIL per cycle for three comparisons with FEC summary files. A FAIL means the counting rules in `docs/measurements.md` no longer match the source; look at the detail printed next to it before using the outputs.
- `build` lists current members of Congress it could not match to an FEC candidate or committee. These are kept unresolved on purpose.
- If `stage` raises `SchemaDrift`, the FEC changed a file. Compare the new header file with the contract in `pipeline/contracts/` and update the contract only after reading the FEC's change notes.

## Outputs (all in `raw/parquet`, git-ignored)

| File | Contents |
|---|---|
| `fec_*_<cycle>.parquet` | Staged FEC files, all columns as text plus `cycle` |
| `legislator_crosswalk.parquet` | ID crosswalk for members of Congress |
| `core_politician_candidate.parquet`, `core_committee.parquet` | Core tables |
| `edges_donor_record_committee_<cycle>.parquet` | Donor-record totals per committee (not yet matched to people) |
| `edges_committee_transfers_<cycle>.parquet` | Outgoing committee transfers |
| `independent_expenditures_<cycle>.parquet` | Independent expenditures with availability dates, supersession, and quality flag |
| `filings_<cycle>.parquet` | FEC receipt date per filing (after `filings`) |
| `registry_gleif.parquet`, `registry_irs.parquet` | Registry names with id, source and vintage (after `registries`) |
| `employers_<cycle>.parquet` | One row per employer string with class, company match tier, SEC CIK, LEI and EIN (after `resolve`) |
| `donor_clusters_<cycle>_<state>.parquet` | Donor records with a cluster ID per state (after `resolve`) |

Counting rules and the evidence for them are in `docs/measurements.md`.

## Employer matching

- Tiers, first match wins: alias file (`pipeline/resolution/employer_aliases.csv`, every row cites evidence and a relation of `same_company` or `subsidiary`), exact name in the SEC company list, then a name that belongs to exactly one GLEIF or IRS entity (two or more words only). Registry ids (`lei`, `ein`) are kept even when an earlier tier decided the match.
- Government employers are classed by name pattern (`employer_class = government`) and are never matched to a company.
- The company sources are current snapshots, not as-of the contribution date. `lei_vintage` and `ein_vintage` give the registry file date. A company's name or owner can differ from what it was when the donor gave.
- To add an alias, add a row with the normalized name, CIK, relation and where you verified it, then rerun `resolve`.

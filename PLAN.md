# Who Funds Congress: Full Plan

Name decided 2026-11-28: Who Funds Congress. Domain: `whofundscongress.us` (chosen 2026-11-28, unregistered when checked that day; not yet bought). Earlier working title: Open Influence Graph.

Policy-issue links, data agents and the network view: [docs/next-features.md](docs/next-features.md). Agent rules: [AGENTS.md](AGENTS.md).

Current state and the changes made for the first version (no dbt, no separate API or search server) are in [docs/STATUS.md](docs/STATUS.md).

An open-source, auto-updating public site that shows how U.S. federal politicians connect to donors, PACs, super PACs, and lobbyists, built only from public government filings.

Status of facts: source details below come from prior knowledge and have not been checked live. Items marked **VERIFY** must be confirmed before they are relied on (Section 17 lists them all).

---

## 1. Goals and non-goals

### Goals
1. Anyone can search a politician, donor, company, PAC, or lobbying firm and see who is connected to whom, in plain language.
2. Every number links to the government filing it came from.
3. The data updates itself on a schedule with no manual steps.
4. All code, schema, and derived data are open source.
5. Runs cheaply enough for one person to host.

### Non-goals (v1)
- State and local politics (planned later, Phase 6).
- Predicting votes or inferring motives. The site shows timing and money, never causation.
- Scoring or ranking politicians as good or bad.
- Anything that needs scraping behind a login or paying for data.

### Principles
- **Source-linked:** no edge in the graph without a filing URL.
- **Two dates on every record:** the event date (what happened) and the filed date (when the public could know).
- **No silent merging:** entity matches carry a confidence score; low-confidence matches stay separate and are labeled.
- **Nonpartisan presentation:** identical layout and wording for every party and politician.

---

## 2. Data sources

| # | Source | What it provides | Access | Update cadence | Join key |
|---|---|---|---|---|---|
| 1 | FEC bulk files (fec.gov/data/browse-data) | Candidates, committees, linkages, individual contributions, committee-to-committee transfers, operating expenditures, independent expenditures | Bulk zip downloads, free | Daily to weekly, varies by file (fec.gov bulk-data page) | FEC candidate ID (`H…/S…/P…`), committee ID (`C…`) |
| 2 | OpenFEC API (api.open.fec.gov) | Same data, plus 24/48-hour independent expenditure reports and filing metadata | Free API key; 1,000 requests/hour per key (api.data.gov default; demo key 30/hour) | Near real time | Same |
| 3 | unitedstates/congress-legislators (GitHub) | Every member of Congress since 1789 with bioguide, FEC, OpenSecrets, GovTrack, and other IDs | Git repo, public domain | Updated by volunteers on each change | `bioguide` |
| 4 | Senate Lobbying Disclosure Act (LDA) database (lda.senate.gov) | Quarterly LD-2 filings (registrant, client, lobbyists, issues, bills, spend) and semiannual LD-203 contribution reports | REST API at lda.gov (v1, docs at lda.gov/api/redoc/v1/). Key optional but use one: 120 requests/min with a key, 15/min anonymous. Terms require citing the access date and a Senate disclaimer; no Senate Seal. **VERIFY XML bulk downloads still exist** | Quarterly filings, files updated continuously | Registrant ID, client ID, lobbyist name |
| 5 | FARA (efile.fara.gov) | Foreign agent registrants, principals, contacts with Congress | Bulk CSV and XML (API also returns JSON). **VERIFY** public access is unaffected by DOJ's 2026 login change for filers | Daily | Registration number |
| 6 | Congress.gov API | Bills, sponsors, cosponsors, actions, roll-call links | Free key | Daily | Bioguide ID, bill ID |
| 7 | Senate and House roll-call votes (senate.gov, clerk.house.gov XML) | Votes by member | Public XML | After each vote | Bioguide / LIS ID |
| 8 | Congressional financial disclosures (House Clerk, Senate eFD) | Stock trades, assets | PDFs and search forms; hard to parse | Rolling | Name (weak key) |
| 9 | USAspending.gov API | Federal contracts and grants to companies | Free API | Daily | UEI / DUNS |
| 10 | GLEIF Golden Copy (gleif.org) | Legal entity identifiers (LEI) and parent/subsidiary relationships for companies | Free bulk files, CC0 **VERIFY** | Daily | LEI |
| 11 | SEC EDGAR (sec.gov) | Company CIK/ticker list, officers and directors (Forms 3/4), subsidiary lists | Free; requires a descriptive User-Agent and rate limiting **VERIFY** | Continuous | CIK |
| 12 | Wikidata | Company aliases, tickers, parent companies, links between identifiers | Free dump and query service, CC0 | Continuous | QID |
| 13 | Candidate websites, party platforms, debate transcripts, press releases | Campaign statements (see Section 20) | Public web; archived by this project | At capture | URL + capture date |
| 14 | Vote Smart, Ballotpedia | Candidate questionnaires, positions, summaries | **VERIFY license and terms before any use** | Varies | Name / ID |

v1 uses sources 1, 3, and 4. Sources 5–7 follow in later phases. Sources 8–9 are optional because parsing is costly and matching keys are weak.

### Known data constraints
- **No donor IDs.** FEC individual contributions have name, city, state, ZIP, employer, occupation, amount, date, and committee, but no stable donor ID. Donor identity must be inferred (Section 5).
- **Itemization threshold.** Only contributions above the FEC itemization threshold appear individually **VERIFY current threshold**. Smaller donations are only in committee totals.
- **Amended filings.** FEC records can be amended; the pipeline must keep the latest version and the filing it came from.
- **Memo and earmark rows.** Some contribution rows are memo entries or conduit pass-throughs. Counting them naively double-counts money. This needs explicit handling in the contribution model (Section 4).
- **Lobbying amounts are self-reported, rounded, and split across clients.** Show them as reported.
- **LDA contribution reports (LD-203)** list contributions from lobbyists and firms to politicians, which gives a direct lobbyist-to-politician money link.

---

## 3. Architecture

```
  ┌─────────────────────────────── Scheduled (GitHub Actions cron) ──────────────────────────────┐
  │                                                                                               │
  │  FEC bulk ─┐                                                                                  │
  │  LDA ──────┼─> Extract ─> Raw files (Parquet, immutable, dated) ─> Object storage (R2/S3)     │
  │  legislators┘            │                                                                    │
  │                          v                                                                    │
  │               Transform (dbt + DuckDB)                                                        │
  │               staging -> entity resolution -> core tables -> graph edges -> API marts         │
  │                          │                                                                    │
  │                          v                                                                    │
  │               Data tests (dbt tests + Great Expectations-style row-count / sanity checks)     │
  │                          │ pass                                                               │
  │                          v                                                                    │
  │            Publish: write static mart files to R2, rebuild search index, rebuild pages │
  └───────────────────────────────────────────────────────────────────────────────────────────────┘
                           │                                │
                           v                                v
                  Static mart files (R2)         Static JSON / Parquet downloads
                           │                      (bulk data page for everyone)
                           v
                 Browser DuckDB-WASM reads  +  Meilisearch (typeahead)
                 (small path-search service only if needed, see below)
                           │
                           v
                  Next.js frontend (SSG + ISR)  ──> CDN
```

Design choices:
- **DuckDB + Parquet for transformation.** It handles multi-GB files on one machine and CI runner, with no cluster.
- **No managed serving database in v1.** Free Postgres tiers are too small (Neon 1 GB, Supabase 500 MB, Cloudflare D1 500 MB per database) or unreliable (Aiven powers off when idle), and the raw individual-contribution Parquet alone is 1.7 GB per cycle. Query-ready marts are written as static Parquet/JSON files on object storage (Cloudflare R2, with Backblaze B2 as fallback), sorted and partitioned by entity so a lookup reads a few KB to a few MB.
- **How pages read them.** Politician, committee, and company pages use pre-aggregated per-entity files (top donors, funding breakdown, top-N neighbors) fetched with plain HTTP range requests, or queried in the browser with DuckDB-WASM. Raw cycle files are for downloads and the pipeline only, never for page queries.
- **Shortest-path search is the exception.** Multi-hop search fans out through large committees and does not fit a browser or a free edge function. v1 precomputes paths for well-known entities and limits live search to 2 hops, served by a small API on a free-tier VM. Decide the cap after measuring edge counts in Phase 2.
- **No graph database in v1.** Nodes and edges are Parquet tables plus precomputed top-N neighbors per node. Revisit Neo4j or Apache AGE only if the precomputed approach cannot cover the path-finder.
- **Storage fallbacks.** Hugging Face Datasets can mirror the raw Parquet (free, best-effort, not a guarantee). Zenodo gives permanent DOI snapshots for yearly releases. AWS Open Data sponsorship can cover storage for an approved public dataset (about two weeks to decide). Free-tier limits are policy, not contract, so every storage choice must be re-checked before launch.
- **Static where possible.** Politician pages are statically generated and refreshed after each pipeline run, which keeps hosting cost near zero and makes pages crawlable.

---

## 4. Data model

### Core entities (`nodes`)
| Column | Notes |
|---|---|
| `node_id` | Internal stable ID (UUID or hash of type + source key) |
| `node_type` | `politician`, `committee`, `person_donor`, `organization`, `lobbying_firm`, `lobbyist`, `bill` |
| `display_name` | Cleaned name |
| `source_ids` | JSON of external IDs (bioguide, FEC, LDA registrant ID, etc.) |
| `attributes` | JSON: party, state, chamber, committee type, industry label, etc. |
| `first_seen`, `last_seen` | Dates |

### Relationships (`edges`)
| Column | Notes |
|---|---|
| `edge_id` | |
| `src_node_id`, `dst_node_id` | Direction = direction of money or action |
| `edge_type` | `contributed_to`, `transferred_to`, `independent_expenditure_for` / `_against`, `lobbied_for_client`, `lobbyist_contributed_to`, `employed_by`, `sponsored`, `voted` |
| `amount` | Nullable; dollars |
| `event_date` | What happened |
| `filed_date` | When it was publicly filed. Used for point-in-time views |
| `cycle` | Two-year election cycle |
| `source_system`, `source_record_id`, `source_url` | Link back to the original filing |
| `confidence` | 1.0 for ID-based links; <1.0 for probabilistic matches |
| `is_memo`, `is_amended`, `superseded_by` | Prevent double counting |

### Precomputed marts (what the API reads)
- `mart_politician_summary`: per politician and cycle, totals by source type (individuals, PACs, party, self-funding), small-dollar share, top 20 donors, top 20 committees, independent expenditures for and against.
- `mart_entity_neighbors`: per node, top N edges per type, per cycle.
- `mart_lobbying_by_client`: per client and quarter.
- `mart_search_index`: name, type, aliases, rank signal (total money), for Meilisearch.
- `mart_freshness`: last successful update per source, shown on every page.

### Grain and unit contract (write this into the repo docs)
- Amounts: nominal USD, no inflation adjustment (offer an inflation toggle in the UI later).
- Cycle: even year ending the two-year cycle.
- A contribution counts once. Memo rows and conduit pass-throughs are flagged in the detail view. Phase 2 result (docs/measurements.md): memo rows (`MEMO_CD` set) and conduit types 24T/24I are excluded; only types 15 and 15E count as `contribution` (type 10 is a separate flagged subtype). FEC advises including memo items in analysis, but including them over-counted against FEC candidate totals.
- Nulls: `amount` null means "not reported", never zero.

---

## 5. Entity resolution

This is the hardest part and decides trust in the whole site.

| Entity | Method | Confidence |
|---|---|---|
| Politician ↔ FEC candidate ID ↔ bioguide | Deterministic crosswalk from congress-legislators; fall back to FEC candidate–committee linkage file | 1.0 |
| Candidate ↔ principal campaign committee | FEC linkage file | 1.0 |
| Committee ↔ committee | FEC committee ID | 1.0 |
| Committee type (candidate, PAC, super PAC, party, leadership PAC) | FEC committee type and designation codes | 1.0 |
| Individual donor ↔ same individual across records | Probabilistic matching with [Splink](https://github.com/moj-analytical-services/splink) on name, ZIP5, employer, occupation, state; blocking on last name + ZIP3 | Score from model; publish threshold in repo |
| Donor employer ↔ company node | Normalize employer string, match to a curated company table; unmatched stays as free text | Score |
| Lobbying client / registrant ↔ company or committee | Normalized name match, manual review file for top-N by spend | Score |
| Lobbyist ↔ donor | Name + state + (employer = registrant); show as "possible match" under 0.9 | Score |

Rules:
- Never merge below the published threshold. Show "possible match" links in the UI with a visible label.
- Keep a `manual_overrides.csv` (reviewed by PR) for corrections, applied after model output. Every override cites evidence.
- Keep a labeled evaluation set (a few hundred hand-checked pairs) in the repo and report precision/recall in CI on every model change.
- Industry labels: build an open employer/occupation-to-industry mapping. Do not copy OpenSecrets sector or industry codes (licensed).

---

## 6. Open-source stack

| Layer | Choice | Why |
|---|---|---|
| Orchestration | GitHub Actions scheduled workflows (start); Dagster if scheduling needs outgrow it | Free for public repos, zero infrastructure |
| Extraction | Python 3.12, `httpx`, `tenacity` for retries; managed with `uv` | Simple, resumable |
| Raw storage | Parquet on Cloudflare R2 (S3-compatible, no egress fees) **VERIFY pricing** | Cheap, public bulk downloads |
| Transform | DuckDB + dbt-duckdb | SQL, testable, runs in CI |
| Entity resolution | Splink (DuckDB backend) | Open source, built for this problem |
| Serving data | Static Parquet/JSON marts on Cloudflare R2; DuckDB-WASM in the browser | No database to run; free tiers too small for Postgres at these sizes |
| Search | Meilisearch | Fast typeahead, simple to run |
| API (only for live path search and meta endpoints) | FastAPI + Pydantic | Typed, auto OpenAPI docs; most `/v1` reads become documented static files |
| Frontend | Next.js (App Router) + TypeScript | Static generation + incremental refresh |
| Styling | Tailwind CSS + Radix UI primitives (accessible components) | Accessibility by default |
| Graph rendering | Cytoscape.js (interactive ego networks) or Sigma.js + graphology (larger graphs) | Mature, open source |
| Charts | D3 + d3-sankey, or Observable Plot | Sankey for money flows, timelines |
| Maps (later) | MapLibre GL | Open-source vector maps |
| Testing | pytest, dbt tests, Vitest, Playwright, axe-core | Backend, data, frontend, accessibility |
| Quality | ruff, mypy, ESLint, Prettier, pre-commit | Consistent code |
| Docs | MkDocs Material (or Docusaurus) | Data dictionary and methodology |
| Hosting | Frontend on Cloudflare Pages or Vercel; API on Fly.io or Railway; scheduled jobs on GitHub Actions | Low cost |

All components are open source or have free tiers. Swap hosting freely; nothing in the design depends on a specific vendor.

---

## 7. Repository layout

```
open-influence-graph/
├─ README.md
├─ LICENSE                       # Apache-2.0 for code (see Section 14)
├─ docs/                         # Methodology, data dictionary, API docs, contributor guide
├─ pipeline/
│  ├─ extract/                   # fec.py, lda.py, legislators.py, congress_gov.py
│  ├─ dbt/                       # models/staging, models/core, models/marts, tests, seeds
│  ├─ resolution/                # splink configs, evaluation set, manual_overrides.csv
│  ├─ publish/                   # load_postgres.py, build_search_index.py, export_bulk.py
│  └─ tests/
├─ api/
│  ├─ app/                       # FastAPI routers, schemas, queries
│  └─ tests/
├─ web/
│  ├─ app/                       # Next.js routes
│  ├─ components/                # Graph, Sankey, Timeline, DataTable, SourceBadge
│  ├─ lib/                       # API client, formatters
│  └─ tests/                     # Vitest, Playwright, axe
├─ .github/workflows/            # ci.yml, update-data.yml, deploy.yml
└─ ops/                          # Docker Compose for local dev, deployment notes
```

---

## 8. Backend implementation steps

Each step has an acceptance check. Do them in order.

### Phase 0: Project setup
1. Create the repo, license, code of conduct, `CONTRIBUTING.md`, issue templates.
2. Set up `uv`, `ruff`, `mypy`, `pre-commit`, and a CI workflow that runs lint and tests.
3. Write a one-page methodology stub and a data dictionary stub.
   - **Check:** CI is green on an empty project; a new contributor can run `make setup` and `make test`.

### Phase 1: Politicians and committees (the skeleton)
1. Extract `legislators-current`, `legislators-historical`, and `legislators-social-media` YAML from congress-legislators into Parquet.
2. Extract FEC `cn` (candidate master), `cm` (committee master), and `ccl` (candidate–committee linkage) bulk files for the last 6 cycles (3 federal election cycles back, enough for a full Senate term).
3. Build staging models, then `core.nodes` for politicians and committees, joined through the crosswalk.
4. dbt tests: unique IDs, every sitting member of Congress has an FEC candidate ID and a principal committee, committee types are in the allowed set.
   - **Check:** 100% of sitting members resolved; unresolved list is empty or documented.

### Phase 2: Contributions and money flows
1. Extract FEC individual contributions (`indiv`), committee-to-committee transfers (`oth`), and committee-to-candidate contributions (`pas2`) per cycle.
2. Stage with the correct column types and header files (FEC bulk files ship without headers; use the official header CSVs).
3. Handle amendments, memo rows, and conduit entries (Section 4 rules).
4. Aggregate in DuckDB: donor-to-committee totals per cycle (keep the top contributors and all donors above a set dollar floor; store the floor as a documented config). Do not load raw rows into Postgres.
5. Build `edges` for `contributed_to` and `transferred_to`, including `source_url` to the FEC filing image/page.
6. Reconciliation test: for a sample of politicians, the sum of itemized receipts from the FEC's own committee totals is within a tolerance of the sum computed from the edges. Document the tolerance and why any gap exists (unitemized small donations).
   - **Check:** reconciliation passes for the sample; each politician's summary totals match fec.gov totals within the documented tolerance.

### Phase 3: Independent expenditures and super PACs
1. Extract FEC Schedule E / independent expenditures (bulk `independent_expenditure_*` file or OpenFEC) **VERIFY file name**.
2. Build `independent_expenditure_for` and `_against` edges from spending committee to candidate, with support/oppose flag.
3. Add the super PAC and leadership PAC labels to committee attributes.
   - **Check:** edge counts and totals per candidate match OpenFEC API spot checks.

### Phase 4: Entity resolution for donors and employers
1. Build the labeled evaluation set (start with 300 hand-checked pairs, from many name shapes: common names, hyphenated, suffixes, nicknames).
2. Train and tune Splink; choose a threshold that maximizes precision first.
3. Create person-donor nodes only above the threshold; below it, keep the record as an unmerged "donor record" node.
4. Build the employer normalization table and company nodes.
5. Add `manual_overrides.csv` support and a CI check that rejects overrides without a cited source.
   - **Check:** precision and recall printed in CI; precision meets the target set in the methodology doc.

### Phase 5: Lobbying
1. Extract LDA LD-2 filings (registrant, client, lobbyists, issues, bills, income/expense) and LD-203 contribution reports **VERIFY endpoint**.
2. Build `lobbied_for_client` edges (firm → client) and `lobbyist_contributed_to` edges (lobbyist or firm → committee/candidate).
3. Link lobbying clients to company nodes through normalized names; review the top 500 by spend by hand.
4. Link bills lobbied on to Congress.gov bill IDs when the filing lists them.
   - **Check:** quarter totals per client match LDA site totals in spot checks.

### Phase 6: Votes, bills, and the timeline (optional for first launch)
1. Extract Congress.gov bills and sponsors, and roll-call vote XML.
2. Build `sponsored` and `voted` edges and a `bill` node type.
3. Build a timeline mart combining donations, lobbying filings on a bill, and the vote, with both event and filed dates.
   - **Check:** vote totals per bill match official roll-call tallies.

### Phase 7: API
Read-only REST, cached at the CDN. Version it under `/v1`.

| Endpoint | Returns |
|---|---|
| `GET /v1/search?q=` | Ranked entities (proxy to Meilisearch) |
| `GET /v1/politicians/{id}` | Profile and summary by cycle |
| `GET /v1/politicians/{id}/funding?cycle=` | Breakdown by source type, top donors, top committees |
| `GET /v1/politicians/{id}/lobbying` | Lobbying clients and firms connected through contributions or issues |
| `GET /v1/entities/{id}/neighbors?type=&cycle=&limit=` | Ego network edges |
| `GET /v1/paths?from=&to=&max_hops=3` | Shortest connection path(s) between two entities, each hop with its filing link |
| `GET /v1/entities/{id}/timeline` | Dated events |
| `GET /v1/meta/freshness` | Last update per source |

Rules: pagination everywhere; hard cap on `max_hops` and result size; every edge in a response includes `source_url`, `event_date`, `filed_date`, and `confidence`. A `as_of=` date parameter filters on `filed_date` for point-in-time views.

   - **Check:** OpenAPI spec generated and published; load test with the expected traffic peak; p95 response time target set in the docs.

### Phase 8: Search
1. Build the Meilisearch index from `mart_search_index` after each run, with synonyms (e.g., "Bernie" → "Bernard Sanders"), typo tolerance, and ranking by total money.
   - **Check:** the top 100 politicians and top 100 donors each return as the first result for their own name.

---

## 9. Auto-update pipeline

### Schedule
| Job | Trigger | Actions |
|---|---|---|
| `update-data` | Weekly cron (daily during election season); also manual dispatch | Check each source for a new file (compare ETag / Last-Modified / file hash to the stored value). If nothing changed, exit. Otherwise run extract → transform → test → publish. |
| `update-ie` | Daily cron | Pull new 24/48-hour independent expenditure reports so super PAC spending appears quickly **VERIFY** |
| `update-legislators` | Weekly | Pull congress-legislators; open a PR if the crosswalk changed |
| `health-check` | Daily | Check site and API up; check data freshness; open an issue if stale beyond a threshold |

### Safety gates (the publish step does not run unless all pass)
1. Row counts for each table are within a set percentage of the previous run (catches truncated downloads).
2. All dbt tests pass.
3. Reconciliation sample passes.
4. Entity-resolution evaluation metrics have not regressed.
5. Schema of each source file matches the expected header (catches silent format changes).

### Publish
1. Write the new mart files under a versioned prefix (`releases/<run_id>/`) on R2, then update one small `current.json` pointer last, so the site never shows a half-updated state.
2. Rebuild the Meilisearch index into a new index and swap.
3. Trigger the frontend rebuild (or ISR revalidation) for changed politicians only.
4. Write `mart_freshness` and a short run summary (rows in/out, changes) as a GitHub Actions summary and a public changelog file.

### Failure handling
- Each extractor is idempotent and resumable (downloads keyed by file hash).
- On failure the previous published data stays live; a GitHub issue is opened automatically with logs.
- Raw files are retained, dated, and never overwritten, so any past state can be rebuilt.

### Runner limits
GitHub-hosted runners for public repos have 4 vCPU, 16 GB RAM, 14 GB disk, and a 6-hour job limit. The 14 GB disk is the binding limit. Scheduled workflows in public repos are disabled after 60 days without repo activity, so the update job must commit a freshness file each run (or a separate check must re-enable it). If the FEC individual-contribution files exceed them, options in order: process one cycle per job and combine Parquet outputs; use a larger runner; or use a small cloud VM started by the workflow. Measure first with one cycle before choosing.

---

## 9b. Ingestion robustness: schema changes and edge cases

Rule: a run either publishes data that passed every check, or publishes nothing and leaves the previous release live. Silent partial publishes are not allowed.

### Source contracts
- Each source has a contract file under `pipeline/contracts/<source>.yaml` listing columns in order, types, nullability, and allowed values. Contracts are written from the source's own header file or documentation, never from memory.
- FEC bulk files are pipe-delimited with no header row, so drift is detected two ways: the field count of every sampled row must equal the contract, and the FEC's published header file must equal the contract's column list.
- Drift outcomes:

| Change observed | Treatment |
|---|---|
| New column appended at the end | Warn, ignore the column, open a GitHub issue; run continues |
| Column missing, reordered, renamed, or field count changed | Fail the run for that source, keep old data live, open an issue |
| Type or format change (for example dates) | Fail if cast failures exceed the contract's threshold |
| New allowed-value code (for example a new committee type) | Load, flag as `unknown_code`, open an issue; never map silently |

### Staging and bad rows
- Land every column as text; cast in dbt with `try_cast`. Rows that fail go to a `quarantine` Parquet file with the reason, and the run fails if quarantined rows exceed a per-source percentage set in the contract.
- Deduplicate on the source's own record key (for example `SUB_ID` for FEC individual contributions) and keep the latest amended version; the filing it came from stays on the row.

### Download integrity
- Check HTTP status, content length, ETag / Last-Modified, and that the zip opens. Reject HTML error pages saved with a `.zip` name.
- Retry with exponential backoff; downloads are resumable and keyed by hash. Raw files are kept dated and never overwritten.
- Compare row counts and total dollars with the previous run; a drop beyond the configured bound fails the run (catches truncated files).

### Snapshot or delta (state per source; confirm each in Phase 1)
- Assumption to verify: FEC cycle files are full snapshots replaced in place. Each download is then diffed against the previous one. Records that disappear are flagged `removed_upstream` and excluded from totals, never silently deleted, and the diff is published in the changelog.
- LDA and FARA are read by filing ID with the filing's own posted date; a re-posted filing replaces the earlier version and takes the earlier availability date.

### Failure isolation
- Sources run independently. A failed source keeps its previous release and shows as stale on the freshness badge; other sources still publish, provided cross-source checks (for example, every edge points to an existing node) pass.
- Each run writes a manifest (source file hashes, row counts, tool versions, results of every gate). The previous release prefix is kept for one run so rollback is a single pointer change.

### Our own schema changes
- dbt model contracts are enforced on the marts. API changes follow `/v1` versioning, with additions only inside a version.

### Proving it works
- CI includes drift drills: fixtures with a renamed column, an extra column, a truncated file, a zero-byte file, a bad date, and a vanished record. Each must produce the expected outcome from the table above.
- Failures open one deduplicated GitHub issue per source with logs and the manifest.

---

## 10. Frontend implementation steps

### Design principles
- Plain language first: "This candidate's campaign received $X from individuals, $Y from PACs" before any chart.
- Progressive disclosure: summary → chart → detail table → filing link.
- Same layout for every politician and party. Neutral color palette; party color appears only as a small label.
- The graph is an exploration tool, not the only way in. Everything on the graph is also in a table.

### Pages
| Route | Content |
|---|---|
| `/` | Search box, three example journeys ("Follow a senator's money", "Who funds this PAC?", "How are these two connected?"), freshness badge |
| `/politician/[slug]` | Summary sentence, funding breakdown, top donors, top PACs, lobbying connections, Sankey, mini connection map, timeline, "view filings" links |
| `/committee/[slug]` | Type, who funds it, who it spends for and against |
| `/donor/[slug]` and `/org/[slug]` | Who they give to, lobbying activity, connected committees |
| `/lobbying/[slug]` | Firm or client, spend by quarter, bills, lobbyists, contributions |
| `/explore` | Full-screen connection map with filters |
| `/connect?from=&to=` | "How are A and B connected?" path finder |
| `/data` | Bulk downloads (Parquet/CSV), API docs, changelog |
| `/about`, `/methodology`, `/sources` | How data is built, limits, match confidence, legal notice |

### Components
- `SearchBox`: typeahead, keyboard navigable, groups results by type.
- `FundingSummary`: sentence + stacked bar of source types.
- `MoneyFlowSankey`: sources → committee → candidate; click a node to drill down.
- `ConnectionGraph`: Cytoscape.js; starts at about 15 nodes, expands on click, edge width = amount, node shape = type (shape plus color so it works without color vision), legend always visible.
- `GraphTable`: the same data as a sortable table; toggled with one button and used as the default for screen-reader users.
- `PathFinder`: two search boxes, then a hop-by-hop list with a filing link at each hop, plus the graph.
- `Timeline`: donations, lobbying filings, votes on one axis; permanent caption "Timing is shown for context. It does not show cause."
- `SourceBadge`: on every number; opens the original filing.
- `ConfidenceTag`: "possible match" label for sub-threshold links with an explanation tooltip.
- `FreshnessBadge`: "Data updated {date}; FEC filings through {date}".
- `ShareButton`: copies a permalink; every view state lives in the URL.

### Implementation steps
1. **Foundations:** Next.js + TypeScript + Tailwind + Radix; design tokens (type scale, spacing, neutral palette with accessible contrast); light and dark modes; layout shell; typed API client generated from the OpenAPI spec.
2. **Search and politician page:** `SearchBox`, `FundingSummary`, top-donor and top-PAC tables with `SourceBadge`. Statically generate pages for all current members of Congress.
   - **Check:** Lighthouse performance and accessibility scores ≥ 90 on a mid-range mobile profile; axe reports zero critical violations.
3. **Sankey and tables:** `MoneyFlowSankey`, sortable/filterable `DataTable`, CSV download of any table.
4. **Connection graph:** `ConnectionGraph` with expand-on-click, filters (cycle, edge type, minimum dollars), `GraphTable` toggle, keyboard navigation (arrow keys move between nodes, Enter expands, Esc closes).
5. **Path finder:** `/connect` with hop-by-hop list and graph.
6. **Committees, donors, organizations, lobbying pages:** reuse components.
7. **Timeline:** after Phase 6 data lands.
8. **Social cards:** auto-generated Open Graph images per page (name, top-line figure, freshness date) using `@vercel/og` or Satori, so shared links look good.
9. **Embeds:** `/embed/politician/[slug]` iframe-friendly summary widget for newsrooms and blogs, with attribution link.
10. **Polish:** loading and empty states, error states ("We couldn't load this; here's the filing source"), print stylesheet, i18n scaffolding (English first; Spanish next).

### Accessibility requirements (WCAG 2.2 AA)
- Every chart has a text equivalent and a data table.
- Full keyboard operation; visible focus; no keyboard traps in the graph.
- Color is never the only encoding (shape, pattern, label).
- Text contrast ≥ 4.5:1; respects `prefers-reduced-motion` (no animated force layout when set) and `prefers-color-scheme`.
- Plain-language reading level target (aim for roughly 8th grade on summary text); define terms (PAC, super PAC, independent expenditure) inline on first use with a tooltip.
- Automated checks (axe) in CI, plus a manual screen-reader pass (NVDA/VoiceOver) before each release.

### Performance
- Static generation with revalidation after each data publish.
- Graph payloads capped (about 100 nodes on screen); larger neighborhoods are paged or filtered.
- Lazy-load the graph and Sankey libraries on interaction.
- CDN caching on API responses; `Cache-Control` tied to the data publish time.

---

## 11. Testing and data quality

| Layer | Tests |
|---|---|
| Extract | Header/schema checks; checksum of downloads; retry behavior |
| Transform | dbt tests: unique, not null, accepted values, relationships; custom tests for memo/amendment handling |
| Reconciliation | Totals vs. fec.gov committee totals for a fixed sample (documented tolerance) |
| Entity resolution | Precision/recall on the labeled set; fail CI on regression |
| API | pytest contract tests against the OpenAPI spec; `as_of` boundary tests (a record filed exactly on, before, and after the cutoff date) |
| Frontend | Vitest components; Playwright end-to-end for search → page → graph → path; axe on every route |
| Production | Daily synthetic check of the top 20 pages; freshness alarm |

Keep scans targeted: tests use fixtures or a single cycle, not full history.

---

## 12. Legal, privacy, and ethics

- **FEC use restriction:** federal law (52 U.S.C. §30111(a)(4)) prohibits using contributor names and addresses from FEC reports to solicit contributions or for commercial purposes. Show the notice on the site and on the `/data` page. Do not publish street addresses. Do not offer donor lists as downloads. **VERIFY with a lawyer or a civic-tech legal clinic before launch** because the bulk-data page is where this matters most.
- **Non-commercial operation:** the project is non-commercial and free to use, which fits the FEC rule. The rule still bans using donor names or addresses to solicit contributions, so nothing on the site or in the data files may support fundraising outreach. Do not add paid tiers, ads, or sponsored placements later without redoing this review.
- **Individual donor privacy:** show name, city/state, employer, amount, date. Offer a published takedown/correction process for mismatched identities (a wrong match attaches one person's donation to another).
- **Misinformation risk:** never imply causation. Captions on the timeline, plain methodology page, and "possible match" labels reduce the chance of the site being used to mislead.
- **Nonpartisan rule:** the codebase has no per-party logic; ranking and defaults are by data only. Publish this rule in `/about`.
- **No tracking:** use privacy-friendly, cookie-free analytics (Plausible self-hosted or Umami).
- **Licensing:**
  - Code: Apache-2.0 (permissive, includes a patent grant). **Confirmed by project owner.**
  - Derived data: CC0 (public-domain dedication), with the FEC notice carried alongside it. **Assumed from the owner's approval; confirm CC0 vs. ODbL.** A license cannot override the FEC use restriction, so the notice travels with every data download.
  - Promise records (Section 20) are original work by this project; they cite sources by link and short quote only.
  - Third-party data (OpenSecrets, Wikipedia text) is not included unless its license allows it.

---

## 13. Hosting and cost

| Component | Option | Expected cost |
|---|---|---|
| Frontend | Cloudflare Pages (default); Vercel Hobby is non-commercial only | $0 |
| Marts, raw Parquet, downloads | Cloudflare R2: 10 GB free, free egress. Above 10 GB the per-GB rate was not found; Backblaze B2 is $6.95/TB/month with free egress up to 3x stored data. **VERIFY R2 paid rate and terms for large public files** | $0 for the first cycles; about $0.07–1/month at 10–20 GB |
| Live path search and search index | One small VM running Meilisearch (MIT, no limits) and a small path-search API: Oracle Cloud Always Free (2 Arm cores, 12 GB RAM; can be reclaimed if idle 7 days, capacity sometimes unavailable), or Railway Hobby (about $5/month) as the reliable fallback | $0–5/month |
| Search alternative | Algolia for Open Source: 200k records free, needs approval above that; the plan's ~1M names exceeds it | $0 if approved |
| Public mirrors | Hugging Face Datasets (best-effort), Zenodo (yearly DOI snapshots), AWS Open Data sponsorship (apply, about 2 weeks) | $0 |
| Pipeline | GitHub Actions (free for public repos) | $0 within limits |
| Domain | `whofundscongress.us` (.us requires a US connection: citizen, resident or US organization) | About $10–15 per year |

Estimated total: roughly a coffee-per-month range to start. Measure actual database size and traffic after the first full load before upgrading plans. Set cost alerts on every paid service.

---

## 14. Open-source project setup

- Repo on GitHub under a neutral organization name (not a personal account) so it can be handed off later.
- `README` with a screenshot, a 3-command local setup, and a one-paragraph "why".
- `CONTRIBUTING.md`: how to run the pipeline on one cycle, how to add a data source (checklist: extractor, staging model, tests, docs page), how to add an override.
- Labels: `good first issue`, `data-quality`, `accessibility`, `new-source`.
- Public roadmap as a GitHub Project board.
- A `docs/adding-a-source.md` guide so contributors can add state-level or other federal sources without touching core code.
- Governance: short `GOVERNANCE.md` (maintainers, decision process, how corrections to match errors are handled).
- Security policy (`SECURITY.md`) and a public data-correction form (GitHub issue template).

---

## 15. Roadmap

| Milestone | Scope | Exit criteria |
|---|---|---|
| M0 Setup | Phase 0 | CI green; repo public |
| M1 Skeleton | Phase 1 + frontend foundations + search | Every sitting member of Congress has a page with name, party, state, committees |
| M2 Money | Phase 2–3 + politician page funding views | Funding totals reconcile with fec.gov; Sankey and tables live |
| M3 People, lobbying, companies | Phase 4–5 + Phase 5b (Section 19) + connection graph | Graph, table toggle, and "possible match" labels live; entity-resolution metrics published |
| M4 Auto-update | Section 9 fully on | Two consecutive scheduled runs succeed unattended; failure path tested by breaking a source on purpose |
| M5 Path finder + embeds + social cards | `/connect`, embeds, OG images | Public beta |
| **Launch** | After M5 and a legal review | Marketing plan (Section 16) starts |
| M6 Votes, bills, promises | Phase 6 + Phase 6b (Section 20) | Timeline and promises-vs-votes panel live for the pilot topics, with equal coverage across parties |
| M7 State level | Open States + state campaign finance portals (one state at a time) | One pilot state |

Do not start M(n+1) until M(n) exit criteria are met. Each milestone ships to production behind the real domain so there is always something usable.

---

## 16. Marketing plan

### Positioning
One line: **"See who funds your representatives, using only public records."**
Differentiators to state plainly: free, open source, every number links to the filing, updates itself, no ads, no tracking, nonpartisan.

### Audiences
| Audience | What they need | Channel |
|---|---|---|
| Curious voters | A quick, understandable answer about their own representatives | Search, social, shared links |
| Journalists and local newsrooms | A fast lead generator with citations | Direct outreach, embeds, journalism communities |
| Students and teachers (civics, political science, data courses) | A tool and data for assignments | Educator communities, lesson-plan page |
| Civic technologists and researchers | Clean bulk data and an API | GitHub, civic-tech groups, academic lists |
| Watchdog and advocacy groups (all sides) | Reliable, citable data | Direct outreach; emphasize nonpartisan design |

### Pre-launch (4–6 weeks before)
1. Build in public: short progress posts (Bluesky, Mastodon, LinkedIn) with one screenshot or GIF each, not a feed of announcements.
2. Recruit 10–20 beta users across the audiences: at least a couple of journalists, a civics teacher, a researcher, and several ordinary voters. Collect feedback on clarity, not features.
3. Ask 3–5 respected people in civic tech or data journalism to review the methodology page. Fix what they find. Their review is also your credibility proof.
4. Prepare launch assets (below).
5. Complete the legal review (Section 12).

### Launch assets
- A 60-second screen-recorded demo (silent with captions) showing: search a senator → funding summary → click a node → "how are A and B connected?".
- 3–4 "story" examples, each a shareable page with a plain-language headline, built with the tool (for example, "Who funds the biggest super PAC of the cycle"). Choose examples across parties and keep wording factual.
- Press kit: one-paragraph description, three screenshots, logo, methodology link, contact.
- Auto-generated social images for every page.
- A short launch post for the repo README, `/about`, and a long-form write-up of how it was built (technical audiences love this).

### Launch week
| Day | Action |
|---|---|
| Tue | **Show HN** post (title: plain description, no hype) with the repo and a live link; be present in comments for several hours |
| Tue–Wed | Post to relevant communities with their rules respected: r/dataisbeautiful, r/opensource, r/datasets, r/civictech-style communities; a Mastodon/Bluesky thread; LinkedIn post |
| Wed | Email 15–30 journalists and newsroom data teams individually: one specific example relevant to their beat, link, offer to answer questions. No mass blasts |
| Thu | Submit to civic-tech and data-journalism newsletters and aggregators (for example, Journalist's Resource-style roundups, Data Is Plural, Hacker Newsletter) |
| Fri | Post a "what we learned from launch week" thread; fix top reported issues publicly |

Use days that avoid major news events; check the calendar for elections and major political news that could drown out or politicize the launch.

### Ongoing growth (the part that lasts)
1. **Search traffic (SEO):** every politician, committee, and major donor has a static, crawlable page with a plain-language title ("Who funds Senator X? Campaign donors, PACs and lobbying") and structured data (schema.org). This is the biggest long-term channel because people search names right before elections.
2. **Auto-generated updates:** a bot account (Mastodon/Bluesky) posts neutral new-filing facts, for example "A super PAC filed a $X independent expenditure supporting Candidate Y", each linking to the page. Use identical templates for every candidate and party. Rate-limit it so it never spams.
3. **Newsletter:** a short, monthly, auto-drafted digest (largest new filings, new data sources, fixes). Draft with the pipeline, edit by hand, send via a free/open-source tool.
4. **Embeds for newsrooms and bloggers:** the embeddable widget carries an attribution link, which creates backlinks.
5. **Educator pack:** a page with a lesson plan, three classroom exercises, and a CSV for each. Contact civics and political-science instructors and library networks.
6. **Civic-tech community:** present at or submit to local civic-tech meetups, Code for America brigades, open-data and open-source conferences, and journalism-technology events.
7. **Contributions as marketing:** `good first issue` tickets, a contributors page, and a short "how I added state X" guide bring new contributors who each bring their own network.
8. **Election-season pushes:** a "check your ballot" style flow (enter state or ZIP → your representatives and the candidates on the ballot, with funding summaries) in the 8–10 weeks before each federal election.
9. **Partnerships:** offer data and embeds, free, to nonprofits, libraries, and campus groups. Do not accept sponsorship that could compromise nonpartisanship.

### Guardrails for credibility
- Never add editorial claims. The site states facts and links to filings.
- Respond to corrections within a stated time (target in `/about`) and log them in the public changelog.
- Treat accusations of bias as a reason to publish more detail: show the rule, the code, and the data.
- Be explicit about limits: small donations are not itemized, matches can be wrong, lobbying amounts are rounded and self-reported.

### Metrics
| Metric | Why | Tool |
|---|---|---|
| Unique visitors; share from search vs. direct vs. referral | Which channel works | Privacy-friendly analytics |
| Searches per visit; share of visits that reach a politician page and then a graph or filing link | Whether the product is engaging | Event counts (no personal identifiers) |
| GitHub stars, forks, contributors, merged outside PRs | Open-source health | GitHub |
| Embeds in the wild; citations by news outlets | Real-world use | Referrer logs, manual search |
| Data corrections received and time to resolve | Trust | GitHub issues |
| Data freshness (days since last source update) | Reliability | `mart_freshness` |

Set targets only after the first 4 weeks of real data; do not invent numbers in advance.

### Budget
Near zero. Optional small spends: domain, a few dollars per month of hosting, and (if wanted) a modest amount for accessibility testing by users of assistive technology. Do not buy ads; they conflict with the trust positioning.

### Marketing timeline
| When | Action |
|---|---|
| T-6 weeks | Beta recruit, methodology review requests, building in public begins |
| T-2 weeks | Assets finished, legal review done, press outreach list ready |
| T-0 | Launch week (table above) |
| T+1 month | First newsletter, educator pack, first retrospective |
| T+2–3 months | SEO review (which pages rank), embed outreach, bot account live |
| Before each election | Ballot-flow feature and pushes |

---

## 17. Risks and open decisions

### Risks
| Risk | Mitigation |
|---|---|
| Wrong donor matches attach a donation to the wrong person | Conservative threshold, "possible match" labels, correction process, evaluation set in CI |
| Source file format changes break the pipeline | Header checks, failure keeps old data live, alert via GitHub issue |
| Source API changes or rate limits | Prefer bulk files; cache raw downloads; retry with backoff |
| CI runners too small for FEC bulk files | Measure one cycle first; split by cycle or use a larger runner |
| Perceived partisanship | Identical templates, no ranking by party, public methodology and code |
| Legal exposure from FEC use restriction | Legal review before launch; no addresses, no donor-list downloads, notice displayed |
| Maintainer burnout (single-person project) | Small scope per milestone, automation, contributor docs, neutral org so it can be transferred |
| Hosting costs rise with traffic | CDN caching, static pages, cost alerts |

### Decisions needed
1. Register `whofundscongress.us` (name and domain chosen 2026-11-28).
2. Derived-data license: CC0 assumed; confirm (code license is settled as Apache-2.0).
3. Dollar floor for stored donor edges (set after measuring data size).
4. Whether Phase 6 (votes and timeline) is in the first public launch or follows it.
5. Who does the legal review.

### Items to VERIFY before building
- FEC bulk file names, headers, and update cadence; independent expenditure file names.
- OpenFEC API rate limit and key process.
- Current FEC itemization threshold.
- LDA (lobbying) data access endpoint and any key requirement.
- FARA bulk data format and cadence.
- GitHub Actions runner disk, memory, and time limits.
- Free-tier limits and pricing for each hosting service named.
- Whether OpenSecrets terms prohibit anything this project plans to do (it plans to use none of their data).
- FEC contributor-data restriction wording and how it applies to an open bulk-data page.

---

## 18. First two weeks (concrete start)

1. Day 1: create the organization and repo; add license, README, CI with lint and a placeholder test.
2. Day 2: write the extractor for congress-legislators; load to Parquet.
3. Day 3: download one FEC cycle's `cn`, `cm`, `ccl` files; check headers; stage in DuckDB.
4. Day 4–5: dbt project with staging models and the tests from Phase 1. Reach the Phase 1 exit check.
5. Day 6–7: measure one cycle of `indiv` file size, row count, and DuckDB processing time on a laptop and on a CI runner. Write the numbers in `docs/measurements.md`. Use them to set the dollar floor and the CI strategy.
6. Day 8–10: Next.js skeleton, search over politicians, a politician page showing name, party, state, committees.
7. Day 11–14: Phase 2 aggregation for one cycle for one politician; reconcile with fec.gov; show the first funding summary on the page. Share a screenshot with 2–3 people for early feedback.

---

## 19. Linking donors to corporations (Phase 5b)

Goal: for any company, show who connected to it gave to which politicians, which bills it lobbied on, and how those politicians voted. Corporate links are inferred from filings, so each one carries its path and a confidence label.

### Link paths

| # | Path | Source | Edge | Reliability |
|---|---|---|---|---|
| 1 | Employee giving: the employer field on an FEC contribution record | FEC individual contributions | `donor -employed_by-> company` (dated, taken from the filing), rolled up to `company -employee_giving-> politician/committee` | Medium. Free text, often blank or placeholder |
| 2 | Corporate PAC: the committee's connected organization | FEC committee master (connected organization name, organization type) | `committee -pac_connected_to-> company` | High |
| 3 | Lobbying client or registrant | Senate LDA | `company -lobbied_for-> ...` (existing edges) mapped to the company node | High for top clients, medium after normalization |
| 4 | Executives and directors | SEC Forms 3/4 (reporting owner, officer/director flags) matched to donors by name and state | `donor -officer_of-> company` | Low. Always shown as "possible match" |
| 5 | Federal contracts | USAspending recipient UEI | `government -awarded-> company` | High, optional |
| 6 | Parent/subsidiary roll-up | GLEIF relationship records, Wikidata | `company -subsidiary_of-> company` | Medium. Shown as a toggle ("include subsidiaries") |

### Company identity
- One `company` node per legal entity or corporate group, keyed through a `company_identifiers` table (LEI, SEC CIK, ticker, USAspending UEI, LDA client ID, Wikidata QID, FEC connected-organization name).
- Seed it from GLEIF, the SEC company/ticker list, and Wikidata (all open). Do not use OpenCorporates data unless its share-alike terms and API limits are checked **VERIFY**.
- Employer strings are normalized in this order: case-fold and strip punctuation and legal suffixes; drop placeholders (`N/A`, `NONE`, `RETIRED`, `SELF`, `SELF-EMPLOYED`, `NOT EMPLOYED`, `INFORMATION REQUESTED`); apply alias table; fuzzy match (rapidfuzz or Splink) against company names; manual review of the top 1,000 employers by dollars (reviewed through PRs to a CSV in `pipeline/resolution/`). The unmatched tail stays as free text.

### Reporting rules (non-negotiable)
- Three channels are always shown separately and never added together: employee giving, the company's PAC, and lobbying spend.
- Wording is "Employees of X gave $N". It never says "X gave" for individual contributions. An employee's gift is not the company's money or position.
- Each company page shows coverage: the share of employee-giving dollars whose employer field could be matched.
- Rolled-up subsidiary figures state which subsidiaries are included.

### Chain that connects donors to policy
`donor -> employer (company) -> bills the company lobbied on (LDA) -> how each politician voted on that bill`
Every hop is a filing link. The UI presents it as context with the standing caption "Shown for context. It does not show cause."

### Steps
1. Build `company_identifiers` from GLEIF, SEC, and Wikidata; load to Parquet; dbt tests for unique keys.
2. Employer normalization and alias table; evaluation set of 300 hand-labeled employer strings; report precision and recall in CI.
3. Link corporate PACs through the FEC connected-organization field.
4. Map LDA clients to company nodes; hand-review the top 500 by spend.
5. Build the `employee_giving` rollup by company, cycle, and recipient.
6. Add SEC officer/director matching as low-confidence "possible match" edges only.
7. Add the subsidiary roll-up toggle from GLEIF.
8. API: `GET /v1/companies/{id}` (identifiers, channels, coverage), `/v1/companies/{id}/recipients`, `/v1/companies/{id}/bills`.
9. Frontend: `/company/[slug]` with three separate money panels, coverage badge, bills lobbied with votes, and the subsidiary toggle. Donor pages show "Employer: X (as reported on the filing)".
   - **Check:** for 20 randomly chosen companies, employee-giving totals match a manual recount from the raw FEC rows; precision on the labeled employer set meets the target in the methodology doc.

---

## 20. Campaign statements versus votes (Phase 6b)

Goal: for each politician, show what they said they would do next to how they voted on related bills, in a way that is accurate and not accusatory.

### The data problem
No structured open database of campaign promises exists. This project builds one, from public primary sources, with every record reviewed by a person.

### Sources for statements
Candidate campaign websites, party platforms, debate and forum transcripts, candidate-signed pledges, and official press releases. Prefer primary sources the candidate controls. Use Vote Smart and Ballotpedia only after their licenses are checked **VERIFY**.

### Data model
- `promises`: `promise_id`, `politician_node_id`, `cycle`, `quote` (short, verbatim), `paraphrase`, `source_url`, `archive_url` (Internet Archive snapshot) plus own stored copy and content hash, `captured_at`, `topic_ids`, `specificity` (`specific` or `general`), `proposed_by` (`human` or `model:<name+version>`), `review_status`, `reviewers`.
- `topics`: Congress.gov Policy Areas (top level) plus CRS Legislative Subject Terms **VERIFY current taxonomy**. Bills get topics from Congress.gov directly (no inference needed).
- `promise_bill_links`: `promise_id`, `bill_id` or `vote_id`, `direction` (`yes_supports` or `no_supports`), `evidence_note`, `review_status`, `reviewers`.
- `votes`: from Senate and House roll-call XML, joined by bioguide ID; each vote typed as final passage, amendment, motion, or procedural.

### Rules for what gets shown
1. A statement appears next to a vote only through a reviewed `promise_bill_links` row. No automatic matching reaches production.
2. A link needs two independent reviewers who agree. A disagreement goes to a third or is dropped.
3. Prefer final-passage votes. Show amendments and procedural votes only when the reviewer note explains why they bear on the statement.
4. The panel shows the quote, the archived source, the bill, the vote (Yes / No / Not voting / Present), and a reviewer note. It also shows a column "Matches stated position?" with values Yes, No, Mixed, and Can't tell. There is no "broke promise" language anywhere.
5. Bill context is always visible: whether the bill bundled several provisions, and a link to the text.
6. A politician with no tracked statements shows "No statements tracked yet" and how to contribute one. The absence is never presented as a finding.

### Fairness rule
Statements are added in equal rounds across both parties and all chambers. A topic does not launch publicly until coverage is balanced within a stated threshold (published in the methodology page). Coverage by party and chamber is shown on a public stats page.

### How statements get collected (open source, low cost)
1. **Contribution by pull request:** a YAML file per politician under `data/promises/`, using a template that requires quote, source URL, and capture date. A CI job fetches the URL, saves an archive snapshot, verifies the quote appears on the page, and rejects the PR if not.
2. **Model-assisted proposals:** a script crawls campaign sites and proposes candidate statements and topic tags. Use an open-weight model run locally (for example through Ollama or vLLM) so the project stays free and open. Proposals go into the same PR review flow; a model never publishes anything. Store the model name and version on each record.
3. **Measure quality first:** hand-label 100 statements, run the proposer, report precision and recall in the repo before scaling.
4. **Pilot:** start with a small set of topics that have clear single-subject bills, one per policy area, applied identically to every member of the chosen chamber. Report the time and compute cost of the pilot before expanding.

### Overlay with money
On a bill page and in the politician panel, show (as context): companies that lobbied on the bill (LDA), and employee-giving and PAC totals from those companies to the politician, using the Section 19 channels kept separate. The standing caption applies: "Shown for context. It does not show cause."

### Steps (Phase 6b)
1. Ingest bills, sponsors, and roll-call votes (Phase 6).
2. Tag bills with Congress.gov policy areas.
3. Define the promise YAML schema, the PR template, and the CI archive-and-verify job.
4. Build the `promises` and `promise_bill_links` models and dbt tests (every link has two reviewers, a quote that was verified, and an archived source).
5. Build the model-assisted proposer and its evaluation report.
6. Run the balanced pilot; publish the coverage stats page.
7. API: `GET /v1/politicians/{id}/promises`, `GET /v1/bills/{id}` (votes, lobbying companies, linked statements).
8. Frontend: "Promises and votes" tab on the politician page (table with quote, archived source, bill, vote, reviewer note, match column; topic filter; "How we decide" link), bill page, and company bill list.
   - **Check:** every published row has a verified quote, an archive link, and two reviewer approvals; a reviewer-agreement rate is published; automated accessibility checks pass on the new views.

### Risks specific to this feature
| Risk | Mitigation |
|---|---|
| A statement is quoted out of context or misread | Short verbatim quote, archived source link, two reviewers, reviewer note, easy error report with a stated response time |
| A vote is judged against a statement it does not really test (bundled bills, procedural votes) | Final-passage preference, bundled-bill flag, "Mixed" and "Can't tell" outcomes |
| The feature looks partisan | Balanced rollout rule, published coverage stats, identical templates, public review log |
| Defamation or false-light claims | Neutral wording only, no "broke promise" labels, legal review of this feature before launch (separate from the FEC review) |
| Model proposals introduce errors | Models only propose; verified-quote CI check; people approve everything |
| Reviewer capacity is small | Start with a small pilot; contributions by PR; expand only as review capacity allows |

### Marketing note
This feature makes the strongest launch stories and needs the most care. Stories use the same template for any politician and state only what the record shows. Add neutral press materials explaining the review process.

### Additional items to VERIFY
- Whether campaign websites expose terms that restrict archiving; Internet Archive capture policy.
- Vote Smart and Ballotpedia licenses.
- Current Congress.gov policy area and subject taxonomy.
- GLEIF relationship data coverage and license; SEC rate limits and User-Agent rules.
- Whether the roll-call XML covers all vote types needed.

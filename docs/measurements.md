# Measurements: FEC individual contributions, 2024 cycle

Measured 2026-11-09 on the project owner's Windows laptop with DuckDB, over `indiv24.zip` (server `Last-Modified` 2026-11-08 21:37 GMT). Figures describe that one snapshot only.

| Measure | Value |
|---|---|
| Zip download size | 4,244,364,507 bytes |
| Zip contents | 33 files, 22,082,087,818 bytes unpacked. `itcont.txt` (11,041,043,909 bytes) plus `by_date/` split files that repeat the same rows |
| Extract `itcont.txt` | 1 min 52 s |
| Convert to Parquet (zstd, all columns text) | 108.5 s, 1,709,503,957 bytes |
| Aggregate query over the Parquet file (count, distinct, sums) | 15.7 s |
| Rows | 58,210,203 |
| Rows rejected by the CSV reader (field count or parse errors) | 0 |
| Distinct committees | 9,284 |
| Distinct `SUB_ID` (equals row count, so unique in this snapshot) | 58,210,203 |
| Rows with `MEMO_CD = 'X'` | 199,118 |
| Rows with `AMNDT_IND` other than `N` | 16,421,657 |
| Raw sum of `TRANSACTION_AMT` | 15,419,466,663 (not reconciled; includes memo and refund rows) |

Implications for the pipeline:
- The 14 GB GitHub runner disk cannot hold the zip (4.2 GB) plus the unpacked `itcont.txt` (11 GB) together. Stream the file or avoid keeping both. Streaming straight into Parquet was not tested.
- Only `itcont.txt` is needed; the `by_date/` files duplicate it.
- The Parquet output (1.7 GB) already exceeds the Neon (1 GB) and Supabase (500 MB) free database limits, which confirms raw rows must stay out of Postgres and only aggregates are served.
- Amended-record share (about 28% of rows) means amendment handling must be settled in Phase 2 before any totals are published.

# Phase 2 reconciliation: counting rule for itemized individual contributions (2024 cycle)

Measured 2026-11-09 over the same `indiv24.zip` snapshot (server `Last-Modified` 2026-11-08 21:37 GMT) against FEC's candidate summary file `webl24` and PAC/party summary file `webk24`. Itemized contributions cover only gifts over the itemization threshold, so the itemized sum should be at or below the FEC total; a ratio above 1.0 means over-counting.

Candidate committees (authorized committees from the 2024 linkage file, candidates with at least $1M total individual contributions in `webl24`):

| Rule | Candidates matched | Median itemized / FEC total | Over 1.0 |
|---|---|---|---|
| All rows | 404 | 0.812 | 30 |
| Exclude conduit types 24T/24I | 404 | 0.812 | 30 |
| Also exclude memo rows | 404 | 0.807 | 17 |
| Types 15 and 15E only, memo rows excluded | 403 | 0.785 | 0 |
| Same, plus type 22Y refunds | 403 | 0.789 | 8 |

Chosen rule: types 15 and 15E, memo rows excluded, entity type IND only (`pipeline/edges.py`). 414 candidates met the $1M test; 403 matched. Zero over-counts shows the rule does not double count; it does not prove nothing is missing.

PAC and party committees (`webk24`, at least $1M individual contributions, 785 committees):

| Rule | Committees matched | Median | Over 1.0 | Over 1.05 |
|---|---|---|---|---|
| Types 15, 15E | 570 | 0.704 | 3 | 0 |
| Types 15, 15E, 10 | 778 | 0.866 | 132 | 100 |
| Types 15, 15E, 10, 11 | 778 | 0.867 | 133 | 100 |
| All except 24T/24I | 778 | 0.872 | 169 | 108 |

Type 10 (gifts to independent-expenditure-only committees, including super PACs) reaches 208 more committees but overshoots the FEC totals for 132 of 778. Cause not found. Type 10 is therefore a separate edge subtype (`ie_only_committee`), not merged into `contribution`, and stays flagged until reconciled.

Findings that shape later phases:
- Earmarked gifts appear twice: as type 15E on the recipient's report and as type 24T on the conduit's. ActBlue (`C00401224`) alone has 6.1M type 24T rows. Counting both double counts.
- Of 58,210,203 rows, 16.4M have `AMNDT_IND = A`, 33,947 have `T`, and 41.8M have `N`. Whether an `A` row replaces an earlier row in the bulk file was not established. Within one committee and `TRAN_ID` there are 78,158 repeated keys, 18,355 of them within the same `FILE_NUM`.
- The bulk file has no filing date. Rows carry event dates only (`TRANSACTION_DT`), so availability time needs another source before any point-in-time use. Open item.
- Entity type ORG rows total $2.27B and are excluded from donor edges; they belong to the corporate edge type (Plan Section 19).
- Committee-to-candidate (`pas2`, 703,163 rows) and committee-to-committee (`oth`, 18.7M rows) files repeat the same 24A/24E/24K transactions (for example 24A: 19,251 vs 19,295 rows). Deduplicate on `SUB_ID` across the two files before summing.

Donor edge sizes (rule above, grouped on name, city, state, ZIP5, employer, occupation; not yet entity-resolved):
- 8,029,099 donor-record by committee groups, $9.53B, 197 MB Parquet, built in 31 s.
- Groups at or above $1,000: 1,424,980 (82% of dollars). At or above $2,500: 500,594 (69%). At or above $5,000: 205,377 (59%).

Extraction of the three large 2024 files to Parquet took 212 s total (indiv 1.7 GB, oth 370 MB, pas2 17 MB).

# Phase 3: committee transfers and independent expenditures (2024 cycle)

Measured 2026-11-09. Independent expenditure file `independent_expenditure_2024.csv` (server `Last-Modified` 2026-11-09 10:13 GMT, 19.5 MB, 73,449 rows); transfers from the same `oth24`/`pas224` snapshot as above.

Committee transfers (`pipeline/transfers.py`):
- `pas2` is a strict subset of `oth`: all 703,163 `pas2` `SUB_ID` values appear in `oth`. `oth` is the single source; `pas2` only adds the recipient candidate ID.
- Only the paying committee's outgoing records count (types 24K and 24G, memo rows excluded). Against FEC's PAC summary (`webk24`, committees with at least $1M): 24K within 5% for 225 of 266 committees (median 0.997); 24G within 5% for 189 of 244 (median 1.000). These checks included all `AMNDT_IND` values.
- Output: 24K 181,120 groups, $1.66B (138,755 with a candidate ID); 24G 5,865 groups, $3.63B.

Independent expenditures:
- Amendments: original rows stay in the file after an amendment (FEC documents this for this file). An amendment row names the filing it replaces in `prev_file_num`; 10,880 original rows are superseded. Rows are kept and marked (`superseded_by_file_num`), not deleted, so as-of queries still see what was known earlier.
- The file contains joke registrations reporting billions (largest single row $9.98B, `THE COURT OF DIVINE JUSTICE`). The raw file sums to $49.7B against $4.34B in FEC's PAC summary (`IND_EXP`).
- Quality flag: a spender is `unreconciled` when FEC's own total for it is missing or zero, or when the spender's current total exceeds 5 times FEC's total. The threshold of 5 is a judgment, not derived. Rows are flagged, not dropped.
- Result: current `ok` rows total $4.376B (52,092 rows) against FEC's $4.340B; `unreconciled` current rows total $43.99B (10,477 rows), covering joke registrations and individual filers FEC does not summarize. Of `ok` current dollars, support $1.83B and oppose $2.55B.
- Availability: every row has a receipt date (`receipt_dat`, 0 blank), ranging 2022-09-25 to 2026-04-29. 25,780 rows have no expenditure date.

Filing dates for contributions (research by agent, from FEC pages and 5 OpenFEC calls; not independently re-checked):
- The OpenFEC `/filings/` endpoint gives `receipt_date` per `file_number` ("Date the FEC received the electronic or paper record"), plus `previous_file_number`, `amendment_chain`, and `most_recent`. Each amendment keeps its own receipt date; the original's is not restated.
- No free flat bulk file of filing dates was found. Join to the bulk files is by `file_number` = `FILE_NUM`; this join was not tested on an `indiv` row.
- The FEC description pages do not say whether an `A` row replaces the original in `indiv`/`oth`. `TRAN_ID` is the same across an original and its amendments, and 78,158 repeated (committee, `TRAN_ID`) keys exist in `indiv`, consistent with both versions being present.
- The registered-key rate limit and maximum page size were not verified.

# Filing receipt dates joined to contributions (2024 cycle)

Measured 2026-11-09 with an OpenFEC key. The `/filings/` endpoint was queried by batches of 100 `file_number` values for the 77,039 distinct `FILE_NUM` values in `indiv24` and `oth24` (about 770 requests, about 24 minutes). The unfiltered 2024 filings list holds millions of rows (an API count of 3.7M, not exact), so batching by file number is the only practical pull. 76,925 filings came back. The rate limit header showed 60; the pull sustained about 3,000 filings per minute without being throttled.

- Join: 58,210,096 of 58,210,203 `indiv24` rows matched a filing; 107 rows have a negative `FILE_NUM` and no record. Receipt dates run 2022-11-18 to 2026-10-16.
- Form types of matched rows: F3X 43.3M, F3 10.7M, F3P 4.2M, F5 10,748, F4 23.
- Lag from transaction date to receipt date (rows with a date): 5th percentile 17 days, median 55, 95th 277, 99th 547. 93 rows have a transaction date after the receipt date; 224 have no transaction date.
- Amended reports: the bulk file holds the latest version only. 58,170,446 rows ($15.41B) sit in the latest version of their filing; 39,650 rows ($9.3M) sit in filings later replaced. Of 39,075 such rows of types 15/15E, none also appear in the replacing filing under the same committee and `TRAN_ID`. So `A` rows (16.3M) are replacements, not duplicates, and amendments do not double count. The bulk `AMNDT_IND` equals the filing's own amendment indicator for all but 39,046 rows.
- Availability rule used: `available_at` is the receipt date of the filing that contains the row. For rows in an amended report this is the amendment's receipt date, later than when the original made them public, so a point-in-time query never sees a row early. The original report's date for those rows was not recovered because the original rows are not in the file.
- Edge grain is now donor record by committee by filing: 17.5M groups (439 MB Parquet), up from 8.0M, so an as-of query can keep only filings received by a decision date.

# Phase 4: employers and donor matching (2024 cycle)

Measured 2026-11-09 over `edges_donor_record_committee_2024` (types 15/15E, individuals, as built above).

Employers (`pipeline/resolution/employers.py`, no company seed list loaded yet):
- 870,690 distinct employer strings classed `named`, covering 50.0% of contribution dollars ($3.23B). `not_employed` 16.6%, `retired` 15.7%, `self_employed` 9.5% (includes the self-description `ENTREPRENEUR`), `placeholder` 8.2%. The class lists are my own and were extended after seeing the data; `NOT-EMPLOYED` and `ENTREPRENEUR` were not in the first list.
- The 1,000 largest named employers by dollars cover only 26.0% of named dollars. The plan's idea of hand-reviewing the top 1,000 employers therefore covers about 13% of all contribution dollars; matching has to be automatic with exact normalized names plus evidence-backed aliases.
- Company matching needs a seed list. The SEC list (`company_tickers.json`) returned HTTP 403 without contact details in the User-Agent. Set `SEC_USER_AGENT` (project name and a contact address) in `.env`, then `employers.fetch_company_seed`. Matches are exact normalized name or an alias row that cites its evidence; there is no fuzzy matching.

Donor matching (`pipeline/resolution/donors.py`, Splink 5.0.0, Wyoming only):
- Wyoming has 11,590 distinct filed donor records ($26.6M). At a 0.99 match threshold they form 7,481 clusters. Repeated runs give identical results (single thread, fixed seed, ordered record IDs); before that, cluster counts varied by about 4% between runs.
- Pilot labels: I labeled sampled candidate pairs by reading names, places, and employers. They are provisional, were not checked by another person, and are kept locally (`raw/resolution/eval_pairs_WY.csv`, not committed, because they contain donor names). First model, 12 pairs per band: match probability 0.5 to 0.9, 1 of 12 the same person; 0.9 to 0.99, 3 of 12; 0.99 to 0.999, 12 of 12; above 0.999, 12 of 12. Final model, 12 random pairs at or above 0.99: 12 of 12. Total 36 of 36 same person at or above 0.99, which puts the 95% lower bound on precision near 92% (rule of three); the sample is small and from one state.
- Typical errors below 0.99 are spouses and relatives sharing last name, ZIP, and city (for example two different people with the same surname and employer). The model scores such pairs as high as 0.91, so a lower threshold would merge them. 12 of the 7,481 clusters contain different first-name initials; they are valid for nicknames (Henry and "Tad") but were not all inspected. The largest clusters have 24 to 37 records.
- Recall was not measured. Wyoming was the only state run; a national run has not been started.

## National donor clustering, 2024 cycle (run 2026-11-09)

- Command: `uv run python -m pipeline.run resolve --cycle 2024 --state XX ...` for every state or territory code in the 2024 contribution edges (67 codes), single thread, threshold 0.99.
- Time: about 6 minutes for 60 states after earlier single-state timings (WV 7 s, NV 9 s, MN 10 s, PA 17 s, CA 100 s); one thread throughout.
- Result: 5,698,542 distinct filed donor records became 3,741,466 clusters. Dollars in the outputs (6.45 billion) equal the dollars in the donor edges for the same records.
- Codes with fewer than 100 donor records are left unmerged (one cluster per record), because the model cannot be trained on them.
- Recall and cross-state duplicates (a donor who moved) were not measured. Matching is within one state only.

## Employer-to-company matching, 2024 cycle (run 2026-11-09)

- Seed: SEC `company_tickers.json` (public filers only), saved to `raw/sec/`. Titles lose their trailing state-of-incorporation tag before normalizing.
- Of $3,226.6M filed under a named employer (870,690 distinct strings): exact normalized match 7,264 strings / $245.6M; alias match 38 strings / $26.0M (6 evidence-backed aliases, subsidiary links labeled as such); unmatched $2,954.9M.
- Matched share of named-employer dollars: 8.4%. Private firms (law, venture capital, private equity), government employers and unions are not in the SEC list, so they stay unmatched by design.

## Company-source evaluation for employer matching, 2024 cycle (run 2026-11-11)

Question: how many of the dollars that the SEC public-company list leaves unmatched ($2,954.9M across 756,853 normalized named-employer strings) could another free registry link by exact normalized name? Names only; no identity check beyond the name.

| Source (downloaded 2026-11-11) | Records used | Strings matched | $M matched | Strings with one registry entity | $M (one entity) |
|---|---|---|---|---|---|
| SEC all filers, `cik-lookup-data.txt` | 1,066,902 | 26,689 | 460.0 | 24,393 | 386.2 |
| IRS exempt-organization master file (`eo1`-`eo4`) | all rows | 33,060 | 175.1 | 27,600 | 135.6 |
| GLEIF LEI golden copy, US, active, category GENERAL (legal and first two other names) | 303,337 | 25,764 | 522.6 | 24,874 | 491.5 |
| Any of the three | | | 845.9 (28.6% of unmatched) | | |

- Of the 845.9M, 219.5M comes from single-word names (STEWART, CDI, LSI, PPS, ARK, MADISON). A single word shared by many firms is a weak basis for a match. GLEIF matches with two or more words and one registry entity cover 19,604 strings and $381.4M.
- Precision was checked by eye on a seeded random sample of 40 GLEIF single-entity matches over $20k. The multi-word names looked right; the single-word ones were doubtful. No labeled set exists, so precision is not measured.
- The SEC all-filers file does not fix the brand problem: `META` matched an unrelated filer named META CO, not Meta Platforms.
- The GLEIF parent-relationship file (`rr`, 23 MB zipped, 492,856 records) was not downloaded or tested.
- Not evaluated: Wikidata, OpenCorporates (its license terms were not checked), SAM.gov.
- The 5 GB uncompressed GLEIF CSV was scanned for four columns only. All downloaded files and scripts were kept outside the repo.

## Wikidata evaluation for employer matching, 2024 cycle (run 2026-11-11)

Test set: the 1,000 largest unmatched normalized named-employer strings ($790.9M of the $2,954.9M left after the SEC step). Each string was searched through the Wikidata `wbsearchentities` API (English labels and aliases); a hit counted only if its label or alias normalized to the same string. Properties read: CIK (P5531), LEI (P1278), parent organization (P749), owned by (P127). Items were filtered by a keyword list on their description to drop family names, given names, disambiguation pages and similar.

| Result | Strings | $M |
|---|---|---|
| Any exact label or alias hit (unfiltered) | 520 | 442.1 |
| Exactly one hit that is not a name or disambiguation page | 318 | 278.6 |
| ...of which carries an SEC CIK | 35 | 29.5 |
| ...of which has a parent organization but no CIK | 49 | 40.1 |
| More than one non-name hit (ambiguous) | 190 | 150.4 |

- The CIK links fix brand-to-company cases the registries did not: RAYTHEON TECHNOLOGIES to RTX, AMERICAN AIRLINES, BNSF RAILWAY, DELTA AIRLINES, JP MORGAN CHASE, LOWE S COMPANIES.
- Wikidata CIKs are not all the same kind of link, so none can be used without review: PNC BANK and HUNTINGTON NATIONAL BANK point to their holding companies (subsidiary), SCIENCE APPLICATIONS INTL points to Leidos (the 2013 split makes this wrong for 2024), WARNER MEDIA points to a Time Warner CIK, ALASKA AIRLINES carries two CIKs.
- Generic names still collide (META to a Colombian department, HARRIS and STEPHENS to family names), so exact label match alone is unsafe; the filter above was a keyword list, not a verified classification.
- Government and university parents (FAA, Harvard, University of California) are present as parent links but have no CIK.
- Coverage is measured on the top 1,000 strings only; the long tail was not tested. Precision was checked by eye on the CIK list above, not against labels.
- Requests used a User-Agent with the project contact; about 1,100 requests over a few minutes.

## Tiered employer matching, 2024 cycle (run 2026-11-11, after the registry build)

Rebuilt `employers_2024.parquet` with the alias file (37 reviewed rows), the SEC list, GLEIF (published 2026-11-11) and the IRS exempt-organization list (last modified 2026-11-09). Dollars are individual contributions to committees counted under the rules above.

| Class | Match tier | Strings | $M |
|---|---|---|---|
| named | alias | 168 | 53.7 |
| named | SEC exact name | 7,264 | 245.6 |
| named | GLEIF, one entity, 2+ words | 29,289 | 367.5 |
| named | IRS, one entity, 2+ words | 24,052 | 77.2 |
| named | none | 800,777 | 2,427.0 |
| government (by name pattern) | not matched | 9,140 | 55.5 |
| not employed, retired, self-employed, placeholder | not matched | 144 | 3,221.9 |

- Matched named-employer dollars: $744.0M of $3,171.0M (23.5%), up from 8.4% with the SEC list alone. Counting government as its own class, named-plus-government dollars are $3,226.5M.
- Precision was checked by eye on seeded random samples of 25 IRS and 25 GLEIF matches over $20k. All looked like the same organization; the sample is small and unlabeled, so precision is not measured. Names that are short generic phrases (IRS: SUBJECT MATTER, COOL EFFECT, PATIENT ALWAYS FIRST) were not checked.
- Government classification was checked on the 40 largest government strings; all are government bodies. It misses agencies not in the pattern (for example SACRAMENTO COUNTY without "of"), which stay named.
- Alias rows come from the Wikidata evaluation above; each CIK was confirmed against the SEC submissions API on 2026-11-11 and labeled same company or subsidiary. A subsidiary link means the CIK is the parent filer, not the employer itself.
- Output sizes: `registry_gleif.parquet` 11.9 MB, `registry_irs.parquet` 53.0 MB, `employers_2024.parquet` 31.2 MB. Every query reads these whole files locally; no per-query cost.
- The registries step took about 8 minutes (0.5 GB GLEIF download, 5 GB unzipped briefly then deleted, 0.3 GB IRS download).

## Committee overviews and transfer filing dates, 2024 cycle (run 2026-11-28)

- Transfer edges now keep one row per filing with its FEC receipt date. Every one of the 1,392,068 non-memo 24K and 24G rows in `oth` matched a filing in `filings_2024` by file number. The rebuilt edges hold 306,591 rows (186,985 before, at the coarser grain) with the same total, $5,291,138,780, and all four `check` comparisons still pass.
- Rows from filings later amended (`filing_is_latest_version` false): 148 of 289,908 24K rows, $444,576 of $1,664,686,991 (0.03%). They are counted, as before; deduplicating amended transfer reports is not done.
- Published committees: 4,411 (gave directly to, or spent on, a sitting member's main 2024 campaign); 101,422 committee-to-member gift links. Files total 34.9 MB as written and about 5.7 MB compressed; the largest is 107 KB.
- The committee files and the member files agree exactly: gifts $387,110,404 and outside spending $995,804,181.03 from either side.
- 443 published committees have no row in the PAC and party summary file (`webk`); 427 of them are candidate committees (House 371, Senate 56), which that file does not cover.
- 79 of 3,968 committees with a summary row gave sitting members more than 105% of their FEC "contributions to other committees" figure; 46 of them report zero there. Together they gave $4,277,700 (1.1% of the $387 million). Not investigated further.

## IRS type and category for PAC sponsors, 2024 cycle (run 2026-11-29)

IRS exempt-organization file last modified 2026-11-09 (1,984,891 name and EIN rows, 1,408,850 with a category code), matched to the sponsors of the 4,411 published committees.

- 2,904 committees name a sponsor. 406 sponsor names belong to exactly one EIN; 4 of those are 501(c)(9) employee benefit plans carrying a company's name (for example a United Airlines plan) and are not matched. That leaves 402 committees with an IRS record: 393 `exact_name` and 9 `possible_match` (sponsor filed with the FEC as a corporation).
- Types: 501(c)(6) business leagues and trade groups 305, 501(c)(4) social welfare 48, 501(c)(5) labor and agricultural 41, 501(c)(3) 5, others 3.
- 123 of the 402 have a category code. Most 501(c)(6) records have none (77 of 305 do). Largest major group: S, Community Improvement and Capacity Building (60), which is the code the IRS gives most business leagues (S41), so it says little about policy interest.
- Labor sponsors rarely match: unions share names across many locals, each with its own EIN, so the name is ambiguous and stays unmatched.
- The matched committees gave sitting members $67.4 million of the $387.1 million in direct gifts ($66.5 million `exact_name`, $0.9 million `possible_match`).
- Not checked: the 9 possible matches were read by eye during design (for example a corporation matching a same-name 501(c)(3) historical society); precision of the exact matches is not measured.

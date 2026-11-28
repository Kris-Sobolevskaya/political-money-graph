# Status

Last checked 2026-11-28. The first version covers the 2024 cycle: search, one page per sitting member and one per committee that funded them (PLAN.md milestones M1 and M2), plus the data for a network view, with the pages served from `published/`.

## Done

| Area | State | Evidence |
|---|---|---|
| Members and committees | 536 of 539 sitting members matched to FEC candidate and committee IDs; 3 kept unresolved with reasons | `meta.json` `unresolved_members` |
| 2024 money | Individual contributions, committee transfers, independent expenditures | `pipeline/edges.py`, `pipeline/transfers.py` |
| Checks against FEC totals, 2024 | All four pass: itemized individual contributions exceed the FEC total for 0 of 403 candidates; independent expenditures ratio 1.008; committee transfers within 5% for 225 of 266 committees; 0 of 49,512,827 contribution rows lack a filing date | `uv run python -m pipeline.run check --cycle 2024` |
| Donor and employer matching | Built for 2024; not used on the site yet | docs/measurements.md |
| Website data | 539 member files, index and meta for 2024; 4,411 committee (PAC) overviews with every committee-to-member link, which also feed the network view | `published/2024/`, docs/published-data.md, docs/measurements.md |
| UI spec | Pages, states, components and rules for design | docs/ui-spec.md |

## Next, for the first version

1. Design the screens in docs/ui-spec.md section 8, now including the committee page and the network view.
2. Build the website in `web/` (Next.js, pages built ahead of time from `published/`).
3. Test the member page with about five people (voters, students, a journalist).
4. Deploy.

After the first version: policy-issue links, funders' stated goals and data agents, designed in [next-features.md](next-features.md). The policy links need the lobbying disclosure data; its API refused a script request on 2026-11-28, so access (a free key, or confirming its terms) comes first.

## Known gaps

- 83 sitting members have no 2024 campaign summary, mostly senators not on the 2024 ballot and members elected after 2024. The FEC file used (`webl`) lists current campaigns only. The FEC all-candidates file (`weball`) would cover their 2024-cycle fundraising; it is not added yet.
- Only the 2024 cycle is built. The 2026 cycle needs the full download (the 2024 contributions file alone is 4.2 GB) and is not started.
- Donor matching recall is not measured, and precision was sampled in one state only. Individual donors stay off the site until that and the legal review are done.

## Decisions still open (PLAN.md section 17)

1. Register `whofundscongress.us`. Name and domain chosen on 2026-11-28; the domain was unregistered when checked that day.
2. Derived-data licence (CC0 assumed).
3. Dollar floor for stored donor edges.
4. Who does the legal review before launch.

## Plan changes made for the first version

- No dbt: the build is Python and DuckDB SQL in `pipeline/`, which already works. `pipeline/dbt/` is an unused placeholder.
- No separate API or search server: 539 members fit in one small index searched in the browser. PLAN.md Phases 7 and 8 return if the site grows past what static files can serve.
- Lobbying, the connection graph, the path finder, votes, promises and scheduled refresh are after the first version.

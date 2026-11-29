# UI spec: first version (2024 cycle)

What to design for the first public version: search, one page per sitting member of Congress, and an "About this data" page. The data behind every element already exists in `published/2024/` (contract: [published-data.md](published-data.md)). Figures in this spec were measured on those files on 2026-11-27.

## 1. What makes this different

Several sites already show campaign money. This one differs in how open the sourcing is and how visible the arithmetic is.

| Product | What it does well | What it leaves out |
|---|---|---|
| FEC.gov candidate pages | The official totals: raised, spent, cash on hand, debts, rolled up across a candidate's committees | Written for filers; little explanation; no outside spending on the same page |
| OpenSecrets | Readable profiles with industry and donor breakdowns | Industry codes are its own judgement and cannot be rebuilt from the filings; it stopped issuing API keys in April 2025 (secondary sources, not confirmed with OpenSecrets) |
| ProPublica FEC Itemizer | Fast browsing of raw filings | No summaries; the reader does the adding up |
| LittleSis | Maps of who is connected to whom | Hand-curated; inclusion rules are not always clear |

This site's twist, which every screen should make visible:

1. Every number has a source. A small link on each figure opens the FEC page it came from.
2. The arithmetic is shown. Each total can open a "How this is calculated" panel naming the FEC fields and the rule (for example, "Other = total receipts minus the parts above").
3. Our count is checked against the FEC's. Where we add up itemized records ourselves, the page shows our sum next to the FEC's reported total.
4. Two dates. The page says what period the money covers and when the public could first see it (filing received dates).
5. Gaps are shown, not hidden. Members with no 2024 summary, amounts we excluded, and members we could not match all appear on the page with the reason.
6. Same treatment for everyone. Identical layout, order and colours for every party.

## 2. Pages

| Page | Purpose | Main content |
|---|---|---|
| Home `/` | Get a reader to a member in one step | Search box, "Browse all members" link, three example questions, freshness line |
| Browse `/members` | Find by state or chamber | List of 539 members with filters: chamber, state, party; sort by name or total raised |
| Member `/members/[bioguide]` | Answer "where did their 2024 campaign money come from?" | See section 3 |
| Committee `/committees/[committee_id]` | Answer "who is this PAC, who funds it, and who does it fund?" | See section 3b |
| Committees `/committees` | Find a PAC by name or sponsor | List of 4,411 committees from `committees/index.json`: name, type, sponsor, total given to members; sort by amount or name |
| Network `/members/[bioguide]/network` | See a member's funders and who else they fund | See section 3c |
| About this data `/about` | Explain scope, rules and limits | What FEC figures cover and do not, counting rules, the FEC notice on reuse of donor details, unmatched members, download links |
| 404 | Same style | Link back to search |

## 3. Member page, top to bottom

1. Header: name, chamber, state and district, party as a small text label (no party colour on the page), link to the FEC candidate page.
2. Summary sentence (template): "In the 2024 cycle, {name}'s campaign raised {receipts}. {share}% came from individual donors and {share}% from committees such as PACs." Shares come from the breakdown below.
3. Totals row: raised, spent, cash on hand at end of period, debts. Under it: "Covers activity through {coverage_end_date}. Filings received through {filings_received_through}."
4. Where the money came from: one horizontal stacked bar plus a table with six rows, in this fixed order: individuals, committees (PACs and others), party, the candidate's own money, transfers from their other committees, other. Each row has amount, share and a source link. A "How this is calculated" toggle lists the FEC fields per row.
5. Committees that gave directly: table of the top 10 (name, type, connected organisation, amount, number of gifts, date range, source link). Above it: "{n_committees} committees gave {itemized_total} in itemized gifts. The FEC reports {fec_reported_total} from committees and parties." Link to "Why these can differ".
6. Outside spending: two columns, "Spent to support" and "Spent to oppose", each with a total, number of committees and top 10 spenders. Under it, when non-zero: "{excluded_unreconciled_total} reported by filers whose totals do not match the FEC's own summary is not included."
7. Other campaigns this person had in 2024 (for example a House campaign before winning a Senate seat): short list with links.
8. Footer note: sources, last update, link to About this data.

## 3b. Committee (PAC) page, top to bottom

1. Header: committee name, link to its FEC page.
2. Who they are, in the FEC's words, from the committee's own registration: committee type (for example "PAC - qualified" or "Independent expenditure-only (Super PACs)"), designation (for example "Leadership PAC" or "Lobbyist/Registrant PAC"), organization type (corporation, labor organization, trade association and so on) and connected organization (the sponsor). One plain-language line under each term explains it. When the sponsor is tax-exempt, the same block shows its IRS type and category (for example "501(c)(6) Business league, chamber of commerce or real estate board" and "S: Community Improvement and Capacity Building"), with the line "From the IRS exempt-organization list (updated {vintage}). The IRS assigns the category." A `possible_match` shows the label "Possible match" and the IRS name beside the FEC name. About 9% of committees have an IRS record and 3% a category, so the empty state is the usual one: show nothing, not a placeholder. Later layers (what the sponsor lobbies on, a nonprofit's stated mission) go in this block; see next-features.md.
3. Money in and out: receipts, disbursements, contributions to candidates and committees, outside spending, cash on hand, debts. "Covers activity through {coverage_end_date}."
4. Where its money came from: the same bar plus table as the member page, with four rows: individuals, other committees, affiliated committees, other. Individual donors are not listed.
5. Committees that paid it: top 10, with "contribution" or "transfer from an affiliate".
6. Members of Congress it gave to: every sitting member, sortable by amount or name, with dates and a link to each member page. Link to the network view.
7. Outside spending on members: support and oppose columns, as on the member page.

## 3c. Network view

Starts from one member, with the committees that gave directly and the groups that spent for or against them around it (about 15 nodes). Selecting a committee adds the other members it gave to. Link width is the amount; node shape and a text label show the type. No party colours; party is a text label. A table of the same links sits beside or below the drawing and is the default on phones and for screen readers. Every link opens the committee page and its FEC source. Data: the member file's top committees and each committee file's `gave_to_members` (docs/published-data.md).

## 4. States to design

| State | When | How many (2024 data) |
|---|---|---|
| Full page | Member has a 2024 campaign summary | 456 of 539 |
| No 2024 summary | Not on the 2024 ballot (most senators elected in 2020 or 2022) or elected after 2024; `campaign` is null | 83 |
| Not matched | Member not matched to FEC records; listed in `meta.unresolved_members` | 3 |
| No outside spending | Both totals zero | 168 of 456 |
| "Other" above 5% of receipts | Show the "How this is calculated" toggle open by default | 27 |
| Search with no results | Typo or former member | n/a |
| Loading and error | Site is static, so only search needs these | n/a |
| Committee with no FEC summary row | `finances` is null; mostly members' own campaign committees giving to colleagues | 443 of 4,411 committees |
| Committee with outside spending only | No direct gifts to members | 378 |
| Committee with no committee funders | `funded_by_committees` empty | 2,472 |
| Committee with unreconciled outside spending | Show the excluded amount note | 59 |
| Committee that gave to many members | Long member list; paginate or collapse | up to 415 members |

## 5. Content that stresses the layout

- Committee names: median 54 characters, longest 163. Tables must wrap names, not truncate them.
- Member names: up to 30 characters.
- Money: raised ranges from about $65 thousand to $74 million per member; outside spending on one member reaches about $152 million. Use compact figures in summaries ($2.3M) and full figures in tables ($2,261,035).
- Number of committees giving to one member: median about 200, highest 695. Only the top 10 are listed; the count is shown.

Committee names reach 178 characters, and connected organizations are free text as filed (some are just a sponsor's surname for leadership PACs).

## 6. Components

| Component | Notes |
|---|---|
| `SearchBox` | Type-ahead over `index.json` (539 rows, searched in the browser); keyboard navigable; shows chamber and state per result |
| `MemberRow` | For browse and search results: name, chamber, state, party label, total raised |
| `SummarySentence` | Generated from the template above |
| `StatTile` | Figure, label, source link |
| `BreakdownBar` and `BreakdownTable` | Bar is decorative; the table carries the data. Same six colours for every member, not party colours |
| `CalculationPanel` | Lists FEC fields and the rule; collapsed by default |
| `ReconciliationNote` | Our sum next to the FEC total, with a link to the explanation |
| `CommitteeTable` | Sortable; long names wrap |
| `SupportOpposeColumns` | Side by side on desktop, stacked on a phone |
| `SourceLink` | Small "FEC" link on every figure; opens the FEC page in a new tab |
| `FreshnessLine` | Coverage end date and filings received date |
| `GapNotice` | For the "No 2024 summary" and "Not matched" states, with the reason in plain words |

## 7. Rules for every screen

- Neutral: no party colours, no rankings by party, no labels such as "most bought". Default sort is by amount or name only.
- Plain language: define PAC, super PAC and outside spending inline the first time they appear.
- No causation: never place money next to a vote or claim it influenced one.
- Accessible (WCAG 2.2 AA): text contrast 4.5:1, every chart has a table, colour is never the only signal, full keyboard use, respects reduced motion.
- No individual donors in this version. Pages show committees and totals only.
- Phone first: design at 375px and at desktop width.

## 8. Screens to design first

1. Member page, full state, desktop and phone
2. Member page, "No 2024 summary" state, phone
3. Home with search open, phone
4. Browse list with filters, desktop
5. Committee page, desktop and phone
6. Network view with its table, desktop

## 9. Open questions

1. The site name is Who Funds Congress (decided 2026-11-28). A tagline is still open; "Show the math" was a shortlisted name and could serve.
2. Should the 83 members without a 2024 summary show their 2024-cycle fundraising from the FEC's all-candidates file (`weball`)? It is a small download, not yet added; see STATUS.md.
3. Should the page show the 2026 cycle once it is loaded, with a cycle switch?

## Sources consulted for section 1 (2026-11-27)

- FEC candidate summary file description: https://www.fec.gov/campaign-finance-data/candidate-summary-file-description
- ProPublica FEC Itemizer: https://projects.propublica.org/itemizer
- LittleSis about page: https://littlesis.org/database/about
- OpenSecrets API status (secondary): https://bellingcat.gitbook.io/toolkit/more/all-tools/opensecrets

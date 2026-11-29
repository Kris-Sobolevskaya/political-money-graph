# Published data for the website

`uv run python -m pipeline.run publish --cycle 2024` writes `published/<cycle>/`. The website reads only these files, so it builds without the raw FEC data. They are committed: they are small (size per cycle under Files), derived (CC0, see DATA_NOTICE.md), and hold no individual donor names or addresses.

## Files

| File | Grain | Key |
|---|---|---|
| `politicians/<bioguide>.json` | One sitting member of Congress, one cycle | `bioguide` |
| `index.json` | One row per sitting member (for search and browse) | `bioguide` |
| `meta.json` | One per cycle | `cycle` |
| `committees/<committee_id>.json` | One committee linked to a sitting member, one cycle | `committee_id` |
| `committees/index.json` | One row per published committee (for search, browse and the network view) | `committee_id` |

"Sitting" means `is_current` in congress-legislators at the time of the run. Former members are not published.

## Member file

| Field | Meaning |
|---|---|
| `chamber`, `state`, `district`, `party` | From congress-legislators. `district` is null for senators. |
| `campaign` | The 2024 campaign for the member's current chamber, from the FEC candidate summary file (`webl`). Null when the member has no summary for that office in the cycle (not on the ballot, elected later, or not matched). |
| `campaign.totals` | `receipts`, `disbursements`, `cash_on_hand_end`, `debts_owed`, in US dollars, as reported by the FEC. |
| `campaign.receipts_breakdown` | Six parts in fixed order. Each lists the FEC fields it sums. `other` is computed as receipts minus the other five and has a `rule` instead of fields. `breakdown_adds_up` is false if `other` is below minus one dollar. |
| `campaign.coverage_end_date` | Last day covered by the FEC summary (event time). |
| `committee_contributions` | Direct contributions (FEC type 24K) to the campaign's candidate ID, from the paying committees' records. Each committee has `first_date`/`last_date` (when the gifts were made) and `first_available_at`/`last_available_at` (when the filings reporting them reached the FEC). `itemized_total` is our sum; `fec_reported_total` is the FEC's `OTHER_POL_CMTE_CONTRIB + POL_PTY_CONTRIB`. They can differ because of timing, refunds and how each side reports. `top` holds the largest 10. |
| `outside_spending` | Independent expenditures naming the candidate, current versions only (superseded amendments removed). `support_*` and `oppose_*` cover rows flagged `ok`; `excluded_unreconciled_total` is the sum of rows the build flagged `unreconciled` (see `pipeline/transfers.py`). Dates are filing received dates (when the public could see them). |
| `other_campaigns` | Any other 2024 FEC summaries for the same person (for example a House campaign before a Senate win). |

All amounts are US dollars rounded to cents. Missing FEC summary fields count as zero. Every committee and candidate carries an `fec_url` to its FEC page for the cycle.

## Committee file

A committee is published when, in the cycle, it gave directly (24K) to a sitting member's main campaign (the one in `campaign`) or reported outside spending for or against it. Together with the member files these are the links of the network view: a member file lists its top committees, and each committee file lists every sitting member it gave to or spent on.

| Field | Meaning |
|---|---|
| `registration` | What the committee registered as with the FEC: `committee_type`, `designation` and `organization_type`, each as the FEC code and the FEC's own label, and `connected_organization` (the company, union or association that sponsors a PAC). Any field can be null. |
| `registration.irs_exempt_organization` | The sponsor's record in the IRS exempt-organization file, or null. Matched when the sponsor's name, normalized by the employer rules (case, punctuation, legal suffixes), has two or more words and belongs to exactly one IRS EIN (employer identification number). `match` is `exact_name`, or `possible_match` when the FEC lists the sponsor as a corporation, since a same-name exempt record may be a different entity. 501(c)(9) records (employee benefit plans that carry the employer's name) are never matched. Fields: `ein`, `name` as the IRS lists it, `subsection` (the 501(c) paragraph and its IRS Publication 557 title), `ntee` (the category code the IRS assigned, with its major group; null when the IRS gives none), `vintage` (the IRS file's last-modified date; a current snapshot, not as of the gifts) and `source_url`. |
| `finances` | From the FEC PAC and party summary file (`webk`): receipts with a four-part breakdown that adds up like the member page's, disbursements, contributions to candidates and committees, independent expenditures, cash on hand and debts. Null when the FEC file has no row for the committee; this is a gap, not zero. |
| `funded_by_committees` | Committees that paid this one: `contribution` (24K) or `transfer_from_affiliate` (24G). Largest 10 in `top`. Individual donors are not listed. |
| `gave_to_members` | Every sitting member this committee gave to directly, by `bioguide` (name, chamber, state and party are in `index.json`), with both date pairs. Amounts match the member file's `committee_contributions` for the same committee. |
| `outside_spending_on_members` | Support and oppose spending naming sitting members, rows flagged `ok` only; `excluded_unreconciled_total` holds the rest. Dates are filing received dates. |

## Meta file

`filings_received_through` is the latest FEC receipt date among the filings used: the point in time the data reflects. `unresolved_members` lists sitting members not matched to FEC records, with the reason. There is no build timestamp, so rebuilding unchanged inputs changes no file.

## Changes

Bump `SCHEMA_VERSION` in `pipeline/publish/politicians.py` and note it here when a field changes meaning or is removed.

- 3 (2026-11-29): committee `registration` gains `irs_exempt_organization`.
- 2 (2026-11-28): committee files added; member committee gifts gain `first_available_at` and `last_available_at`.

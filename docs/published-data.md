# Published data for the website

`uv run python -m pipeline.run publish --cycle 2024` writes `published/<cycle>/`. The website reads only these files, so it builds without the raw FEC data. They are committed: they are small (4.2 MB for 2024), derived (CC0, see DATA_NOTICE.md), and hold no individual donor names or addresses.

## Files

| File | Grain | Key |
|---|---|---|
| `politicians/<bioguide>.json` | One sitting member of Congress, one cycle | `bioguide` |
| `index.json` | One row per sitting member (for search and browse) | `bioguide` |
| `meta.json` | One per cycle | `cycle` |

"Sitting" means `is_current` in congress-legislators at the time of the run. Former members are not published.

## Member file

| Field | Meaning |
|---|---|
| `chamber`, `state`, `district`, `party` | From congress-legislators. `district` is null for senators. |
| `campaign` | The 2024 campaign for the member's current chamber, from the FEC candidate summary file (`webl`). Null when the member has no summary for that office in the cycle (not on the ballot, elected later, or not matched). |
| `campaign.totals` | `receipts`, `disbursements`, `cash_on_hand_end`, `debts_owed`, in US dollars, as reported by the FEC. |
| `campaign.receipts_breakdown` | Six parts in fixed order. Each lists the FEC fields it sums. `other` is computed as receipts minus the other five and has a `rule` instead of fields. `breakdown_adds_up` is false if `other` is below minus one dollar. |
| `campaign.coverage_end_date` | Last day covered by the FEC summary (event time). |
| `committee_contributions` | Direct contributions (FEC type 24K) to the campaign's candidate ID, from the paying committees' records. `itemized_total` is our sum; `fec_reported_total` is the FEC's `OTHER_POL_CMTE_CONTRIB + POL_PTY_CONTRIB`. They can differ because of timing, refunds and how each side reports. `top` holds the largest 10. |
| `outside_spending` | Independent expenditures naming the candidate, current versions only (superseded amendments removed). `support_*` and `oppose_*` cover rows flagged `ok`; `excluded_unreconciled_total` is the sum of rows the build flagged `unreconciled` (see `pipeline/transfers.py`). Dates are filing received dates (when the public could see them). |
| `other_campaigns` | Any other 2024 FEC summaries for the same person (for example a House campaign before a Senate win). |

All amounts are US dollars rounded to cents. Missing FEC summary fields count as zero. Every committee and candidate carries an `fec_url` to its FEC page for the cycle.

## Meta file

`filings_received_through` is the latest FEC receipt date among the filings used: the point in time the data reflects. `unresolved_members` lists sitting members not matched to FEC records, with the reason. There is no build timestamp, so rebuilding unchanged inputs changes no file.

## Changes

Bump `SCHEMA_VERSION` in `pipeline/publish/politicians.py` and note it here when a field changes meaning or is removed.

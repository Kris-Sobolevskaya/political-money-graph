"""Donor-record to committee edges from FEC itemized individual contributions (Phase 2).

Counting rule, chosen by reconciling against the FEC candidate summary file (docs/measurements.md):
- Transaction types 15 and 15E only count as 'contribution'. 15E is the recipient's own record of an
  earmarked gift; the conduit's matching 24T/24I record is excluded to avoid counting it twice.
- Memo rows (MEMO_CD set) are excluded.
- Type 10 (gifts to independent-expenditure-only committees) is kept as its own subtype because its
  totals do not reconcile cleanly with FEC committee summaries.
- Only entity type IND is included; organization, PAC, and committee rows are a separate edge type.
- Donor records are grouped on the filing's name, city, state, ZIP5, employer, and occupation, per
  filing. This is not entity resolution: the same person can appear as several records.
"""

from pathlib import Path

import duckdb

EDGE_SQL = """
COPY (
    SELECT upper(trim(i.NAME)) AS name, upper(trim(i.CITY)) AS city, i.STATE AS state,
           substr(i.ZIP_CODE, 1, 5) AS zip5, upper(trim(i.EMPLOYER)) AS employer,
           upper(trim(i.OCCUPATION)) AS occupation, i.CMTE_ID AS committee_id,
           CASE WHEN i.TRANSACTION_TP = '10' THEN 'ie_only_committee'
                ELSE 'contribution' END AS subtype,
           i.FILE_NUM AS file_num,
           f.receipt_date AS available_at, f.most_recent AS filing_is_latest_version,
           sum(try_cast(i.TRANSACTION_AMT AS DOUBLE)) AS amount, count(*) AS n_transactions,
           min(try_strptime(i.TRANSACTION_DT, '%m%d%Y')) AS first_event_date,
           max(try_strptime(i.TRANSACTION_DT, '%m%d%Y')) AS last_event_date
    FROM read_parquet('{src}') i
    LEFT JOIN read_parquet('{filings}') f ON f.file_number = try_cast(i.FILE_NUM AS BIGINT)
    WHERE i.TRANSACTION_TP IN ('15', '15E', '10') AND i.MEMO_CD IS NULL AND i.ENTITY_TP = 'IND'
    GROUP BY ALL
) TO '{out}' (FORMAT parquet, COMPRESSION zstd)
"""


def donor_committee_edges(indiv_parquet, filings_parquet, out_path):
    """Write donor-record totals per committee and filing from the staged contributions file.

    The grain includes the filing so an as-of query can keep only filings received by a decision
    date. available_at is the FEC receipt date of the filing that contains the rows. The bulk file
    holds the latest version of each amended report, so for rows in an amendment this is the
    amendment's receipt date: later than when the original report made them public, never earlier.
    Rows whose FILE_NUM has no filing record get a null available_at and must be excluded from
    as-of queries.
    """
    duckdb.connect().execute(
        EDGE_SQL.format(
            src=Path(indiv_parquet).as_posix(),
            filings=Path(filings_parquet).as_posix(),
            out=Path(out_path).as_posix(),
        )
    )
    return Path(out_path)

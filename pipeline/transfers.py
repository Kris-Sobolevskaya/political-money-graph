"""Committee-to-committee transfers and independent expenditures (Phase 3).

Rules come from reconciling against FEC committee summary totals (docs/measurements.md).
"""

from pathlib import Path

import duckdb

# FEC's pas2 file is a strict subset of oth (same SUB_ID values), so oth is the single source of
# transfers; pas2 only supplies the recipient candidate ID. Only the paying committee's outgoing
# records count; the recipient's matching incoming records (18K, 18G) are not summed.
# Rows are kept per filing so each carries the filing's FEC receipt date (available_at).
TRANSFER_SQL = """
COPY (
    SELECT o.CMTE_ID AS src_committee_id, o.OTHER_ID AS dst_committee_id,
           p.CAND_ID AS dst_candidate_id, o.TRANSACTION_TP AS subtype,
           o.FILE_NUM AS file_num, f.receipt_date AS available_at,
           f.most_recent AS filing_is_latest_version,
           sum(try_cast(o.TRANSACTION_AMT AS DOUBLE)) AS amount, count(*) AS n_transactions,
           min(try_strptime(o.TRANSACTION_DT, '%m%d%Y')) AS first_event_date,
           max(try_strptime(o.TRANSACTION_DT, '%m%d%Y')) AS last_event_date
    FROM read_parquet('{oth}') o
    LEFT JOIN read_parquet('{pas2}') p USING (SUB_ID)
    LEFT JOIN read_parquet('{filings}') f ON f.file_number = try_cast(o.FILE_NUM AS BIGINT)
    WHERE o.TRANSACTION_TP IN ('24K', '24G') AND o.MEMO_CD IS NULL
    GROUP BY ALL
) TO '{out}' (FORMAT parquet, COMPRESSION zstd)
"""

# One row per reported expenditure. A row is kept even when a later amendment replaces it, with
# superseded_by_file_num set, so as-of queries can still see what was known earlier; default
# consumers filter superseded_by_file_num IS NULL and quality_flag = 'ok'.
# quality_flag compares each spender's current total with the FEC's own independent-expenditure
# total for that committee: 'unreconciled' when the FEC total is missing or zero, or when the
# spender's total is more than UNRECONCILED_RATIO times the FEC total.
UNRECONCILED_RATIO = 5

INDEPENDENT_EXPENDITURE_SQL = """
COPY (
    WITH ie AS (
        SELECT *, try_cast(exp_amo AS DOUBLE) AS amt FROM read_csv('{csv}', all_varchar=true)
    ),
    marked AS (
        SELECT i.*,
               (SELECT min(a.file_num) FROM ie a
                 WHERE a.spe_id = i.spe_id AND a.tran_id = i.tran_id
                   AND a.prev_file_num = i.file_num) AS superseded_by_file_num
        FROM ie i
    ),
    spender_totals AS (
        SELECT spe_id, sum(amt) AS total FROM marked
        WHERE superseded_by_file_num IS NULL GROUP BY spe_id
    ),
    fec AS (
        SELECT CMTE_ID AS spe_id, try_cast(IND_EXP AS DOUBLE) AS fec_total
        FROM read_parquet('{summary}')
    )
    SELECT m.spe_id AS spender_committee_id, m.cand_id AS candidate_id,
           m.sup_opp AS support_oppose, m.amt AS amount,
           try_strptime(m.exp_date, '%d-%b-%y') AS expenditure_date,
           try_strptime(m.dissem_dt, '%d-%b-%y') AS dissemination_date,
           try_strptime(m.receipt_dat, '%d-%b-%y') AS available_at,
           m.file_num AS file_num, m.prev_file_num AS prev_file_num,
           m.amndt_ind AS amendment_indicator, m.tran_id AS tran_id,
           m.superseded_by_file_num AS superseded_by_file_num,
           CASE WHEN coalesce(f.fec_total, 0) <= 0
                  OR coalesce(t.total, 0) > {ratio} * f.fec_total
                THEN 'unreconciled' ELSE 'ok' END AS quality_flag
    FROM marked m
    LEFT JOIN spender_totals t USING (spe_id)
    LEFT JOIN fec f USING (spe_id)
) TO '{out}' (FORMAT parquet, COMPRESSION zstd)
"""


def committee_transfer_edges(oth_parquet, pas2_parquet, filings_parquet, out_path):
    """Write outgoing transfers (types 24K and 24G) per filing, with the recipient candidate ID
    when known and the filing's receipt date."""
    duckdb.connect().execute(
        TRANSFER_SQL.format(
            oth=Path(oth_parquet).as_posix(),
            pas2=Path(pas2_parquet).as_posix(),
            filings=Path(filings_parquet).as_posix(),
            out=Path(out_path).as_posix(),
        )
    )
    return Path(out_path)


def independent_expenditures(ie_csv, summary_parquet, out_path):
    """Write independent expenditures with availability dates, supersession, and a quality flag.

    Rows are flagged, never dropped. In 2024 'unreconciled' covers joke registrations reporting
    billions of dollars and individual filers the FEC does not summarize. available_at is the FEC
    receipt date of the filing that contains the row.
    """
    duckdb.connect().execute(
        INDEPENDENT_EXPENDITURE_SQL.format(
            csv=Path(ie_csv).as_posix(),
            summary=Path(summary_parquet).as_posix(),
            ratio=UNRECONCILED_RATIO,
            out=Path(out_path).as_posix(),
        )
    )
    return Path(out_path)

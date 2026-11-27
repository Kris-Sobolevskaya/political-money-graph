"""Reconciliation checks against the FEC's own summary files.

Each check returns (name, passed, detail). The thresholds are the ones chosen in
docs/measurements.md; a failing check means the counting rules no longer match the source.
"""

import duckdb


def candidate_contributions(parquet_dir, cycle):
    """Itemized individual contributions must never exceed the FEC candidate total (webl)."""
    p = f"{parquet_dir}/"
    over, matched = duckdb.connect().execute(
        f"""WITH auth AS (
              SELECT DISTINCT CAND_ID, CMTE_ID FROM read_parquet('{p}fec_ccl_{cycle}.parquet')
              WHERE CMTE_DSGN IN ('P', 'A') AND FEC_ELECTION_YR = '{cycle}'),
            s AS (
              SELECT a.CAND_ID, sum(e.amount) AS itemized FROM auth a
              JOIN read_parquet('{p}edges_donor_record_committee_{cycle}.parquet') e
                ON e.committee_id = a.CMTE_ID
              WHERE e.subtype = 'contribution' GROUP BY 1),
            w AS (SELECT CAND_ID, try_cast(TTL_INDIV_CONTRIB AS DOUBLE) AS total
                  FROM read_parquet('{p}fec_webl_{cycle}.parquet')
                  WHERE try_cast(TTL_INDIV_CONTRIB AS DOUBLE) >= 1000000)
            SELECT count(*) FILTER (WHERE s.itemized > w.total), count(*)
            FROM w JOIN s USING (CAND_ID)"""
    ).fetchone()
    name = "candidate itemized contributions never exceed FEC total"
    return name, over == 0 and matched > 0, f"{over} of {matched} candidates over"


def independent_expenditures(parquet_dir, cycle):
    """Reconciled independent expenditures should land within 5% of the FEC PAC summary total."""
    p = f"{parquet_dir}/"
    ours, fec = duckdb.connect().execute(
        f"""SELECT
              (SELECT sum(amount) FROM read_parquet('{p}independent_expenditures_{cycle}.parquet')
               WHERE quality_flag = 'ok' AND superseded_by_file_num IS NULL),
              (SELECT sum(try_cast(IND_EXP AS DOUBLE))
               FROM read_parquet('{p}fec_webk_{cycle}.parquet'))"""
    ).fetchone()
    ratio = ours / fec if fec else 0
    name = "independent expenditures within 5% of FEC total"
    return name, 0.95 <= ratio <= 1.05, f"ours {ours:,.0f} vs FEC {fec:,.0f} (ratio {ratio:.3f})"


def committee_transfers(parquet_dir, cycle):
    """For 80% of large committees, outgoing 24K transfers should be within 5% of FEC's total."""
    p = f"{parquet_dir}/"
    within, matched = duckdb.connect().execute(
        f"""WITH s AS (SELECT src_committee_id AS id, sum(amount) AS a
                       FROM read_parquet('{p}edges_committee_transfers_{cycle}.parquet')
                       WHERE subtype = '24K' GROUP BY 1),
            w AS (SELECT CMTE_ID AS id, try_cast(CONTRIB_TO_OTHER_CMTE AS DOUBLE) AS f
                  FROM read_parquet('{p}fec_webk_{cycle}.parquet')
                  WHERE try_cast(CONTRIB_TO_OTHER_CMTE AS DOUBLE) >= 1000000)
            SELECT count(*) FILTER (WHERE s.a / w.f BETWEEN 0.95 AND 1.05), count(*)
            FROM w JOIN s USING (id)"""
    ).fetchone()
    share = within / matched if matched else 0
    name = "committee transfers within 5% of FEC total for 80% of committees"
    return name, share >= 0.8, f"{within} of {matched} ({share:.0%})"


def contribution_availability(parquet_dir, cycle):
    """Almost every contribution row must map to a filing with a receipt date (point in time)."""
    p = f"{parquet_dir}/"
    missing, total = duckdb.connect().execute(
        f"""SELECT coalesce(sum(n_transactions) FILTER (WHERE available_at IS NULL), 0),
                   sum(n_transactions)
            FROM read_parquet('{p}edges_donor_record_committee_{cycle}.parquet')"""
    ).fetchone()
    share = missing / total if total else 1
    name = "contribution rows without a filing receipt date are under 0.001%"
    return name, share < 1e-5, f"{int(missing)} of {int(total)} rows"


def run_all(parquet_dir, cycle):
    return [
        candidate_contributions(parquet_dir, cycle),
        independent_expenditures(parquet_dir, cycle),
        committee_transfers(parquet_dir, cycle),
        contribution_availability(parquet_dir, cycle),
    ]

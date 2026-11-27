"""Build core politician and committee tables from the extracted Parquet files (Phase 1).

Politicians come from the congress-legislators crosswalk. Each FEC candidate ID listed for a
legislator is looked up in the candidate master; the principal campaign committee comes from the
candidate master and the candidate-committee linkage file. Unresolved legislators are kept and
reported, never dropped or guessed.
"""

from pathlib import Path

import duckdb

POLITICIAN_SQL = """
CREATE OR REPLACE TABLE core_politician_candidate AS
WITH ids AS (
    SELECT bioguide, full_name, is_current, latest_term_type, latest_state, latest_party,
           unnest(fec_ids) AS cand_id
    FROM read_parquet('{p}/legislator_crosswalk.parquet')
),
cand AS (
    SELECT CAND_ID AS cand_id, cycle, CAND_OFFICE AS office, CAND_OFFICE_ST AS state,
           CAND_PTY_AFFILIATION AS party, NULLIF(CAND_PCC, '') AS pcc
    FROM read_parquet('{p}/fec_cn_*.parquet')
),
principal AS (
    SELECT CAND_ID AS cand_id, FEC_ELECTION_YR::INTEGER AS cycle, CMTE_ID AS cmte_id
    FROM read_parquet('{p}/fec_ccl_*.parquet')
    WHERE CMTE_DSGN = 'P'
)
SELECT i.bioguide, i.full_name, i.is_current, i.cand_id, c.cycle, c.office, c.party,
       coalesce(c.pcc, pr.cmte_id) AS principal_committee_id
FROM ids i
LEFT JOIN cand c USING (cand_id)
LEFT JOIN principal pr ON pr.cand_id = i.cand_id AND pr.cycle = c.cycle
"""

COMMITTEE_SQL = """
CREATE OR REPLACE TABLE core_committee AS
SELECT CMTE_ID AS committee_id, arg_max(CMTE_NM, cycle) AS name,
       arg_max(CMTE_TP, cycle) AS committee_type, arg_max(CMTE_DSGN, cycle) AS designation,
       arg_max(NULLIF(ORG_TP, ''), cycle) AS org_type,
       arg_max(NULLIF(CONNECTED_ORG_NM, ''), cycle) AS connected_org_name,
       arg_max(NULLIF(CAND_ID, ''), cycle) AS candidate_id, max(cycle) AS last_cycle
FROM read_parquet('{p}/fec_cm_*.parquet')
GROUP BY CMTE_ID
"""

# A current legislator is resolved when at least one of their FEC candidate IDs appears in the
# candidate master and at least one cycle has a principal campaign committee.
UNRESOLVED_SQL = """
SELECT l.bioguide, l.full_name,
       CASE WHEN len(l.fec_ids) = 0 THEN 'no_fec_id_in_crosswalk'
            WHEN count(c.cand_id) = 0 THEN 'fec_id_not_in_candidate_master'
            ELSE 'no_principal_committee' END AS reason
FROM read_parquet('{p}/legislator_crosswalk.parquet') l
LEFT JOIN core_politician_candidate c ON c.bioguide = l.bioguide AND c.cycle IS NOT NULL
WHERE l.is_current
GROUP BY l.bioguide, l.full_name, l.fec_ids
HAVING count(c.principal_committee_id) = 0
ORDER BY 1
"""


def build(parquet_dir, db_path=":memory:"):
    """Create core tables in a DuckDB database and return (connection, unresolved rows)."""
    p = Path(parquet_dir).as_posix()
    con = duckdb.connect(str(db_path))
    con.execute(POLITICIAN_SQL.format(p=p))
    con.execute(COMMITTEE_SQL.format(p=p))
    unresolved = con.execute(UNRESOLVED_SQL.format(p=p)).fetchall()
    return con, unresolved


def write_core(parquet_dir):
    """Build the core tables, save them next to the inputs, return unresolved legislators."""
    con, unresolved = build(parquet_dir)
    out = Path(parquet_dir).as_posix()
    for table in ("core_politician_candidate", "core_committee"):
        con.execute(f"COPY {table} TO '{out}/{table}.parquet' (FORMAT parquet)")
    return unresolved

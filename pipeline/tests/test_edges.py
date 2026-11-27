import datetime

import duckdb

from pipeline.edges import donor_committee_edges

COLUMNS = (
    "CMTE_ID, TRANSACTION_TP, ENTITY_TP, MEMO_CD, NAME, CITY, STATE, ZIP_CODE, EMPLOYER, OCCUPATION, "
    "TRANSACTION_DT, TRANSACTION_AMT, FILE_NUM"
)


def test_counting_rule(tmp_path):
    src = tmp_path / "indiv.parquet"
    out = tmp_path / "edges.parquet"
    con = duckdb.connect()
    filings = tmp_path / "filings.parquet"
    con.execute(
        f"""COPY (SELECT * FROM (VALUES (1, DATE '2024-02-01', true), (2, DATE '2024-04-01', true))
            t(file_number, receipt_date, most_recent)) TO '{filings.as_posix()}' (FORMAT parquet)"""
    )
    con.execute(
        f"""COPY (SELECT * FROM (VALUES
          ('C1','15', 'IND', NULL, 'Ann Lee', 'Reno', 'NV', '895010001', 'Acme', 'Eng', '01022024', '100', '1'),
          ('C1','15E','IND', NULL, 'ann lee', 'RENO', 'NV', '89501',     'ACME', 'ENG', '03152024', '50',  '2'),
          ('C1','15', 'IND', 'X',  'Ann Lee', 'Reno', 'NV', '89501',     'Acme', 'Eng', '01022024', '999', '1'),
          ('C9','24T','IND', NULL, 'Ann Lee', 'Reno', 'NV', '89501',     'Acme', 'Eng', '01022024', '100', '1'),
          ('C1','15', 'ORG', NULL, 'Acme Inc', 'Reno', 'NV', '89501',    NULL,   NULL,  '01022024', '500', '1'),
          ('C2','10', 'IND', NULL, 'Ann Lee', 'Reno', 'NV', '89501',     'Acme', 'Eng', '05012024', '1000', '-7')
        ) t({COLUMNS})) TO '{src.as_posix()}' (FORMAT parquet)"""
    )
    donor_committee_edges(src, filings, out)
    rows = con.execute(
        f"select committee_id, subtype, file_num, available_at, amount, n_transactions "
        f"from '{out.as_posix()}' order by 1, 3"
    ).fetchall()
    d = datetime.date
    assert rows == [
        ("C1", "contribution", "1", d(2024, 2, 1), 100.0, 1),
        ("C1", "contribution", "2", d(2024, 4, 1), 50.0, 1),
        ("C2", "ie_only_committee", "-7", None, 1000.0, 1),
    ]

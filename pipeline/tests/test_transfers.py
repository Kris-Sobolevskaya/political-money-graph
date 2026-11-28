import datetime

import duckdb

from pipeline.transfers import committee_transfer_edges, independent_expenditures


def test_transfers_use_outgoing_records_and_add_candidate_id(tmp_path):
    con = duckdb.connect()
    oth, pas2 = tmp_path / "oth.parquet", tmp_path / "pas2.parquet"
    filings, out = tmp_path / "filings.parquet", tmp_path / "out.parquet"
    con.execute(
        f"""COPY (SELECT * FROM (VALUES
          ('C1','24K','C2',NULL,'100','01022024','1','70'),
          ('C1','24K','C2',NULL,'50', '02022024','2','70'),
          ('C1','24K','C2',NULL,'25', '04022024','6','71'),
          ('C1','24K','C2','X', '999','02022024','3','70'),
          ('C2','18K','C1',NULL,'100','01022024','4','72'),
          ('C3','24G','C4',NULL,'700','03032024','5','73'))
          t(CMTE_ID,TRANSACTION_TP,OTHER_ID,MEMO_CD,TRANSACTION_AMT,TRANSACTION_DT,SUB_ID,FILE_NUM))
          TO '{oth.as_posix()}' (FORMAT parquet)"""
    )
    con.execute(
        f"""COPY (SELECT * FROM (VALUES ('1','H1'),('2','H1'),('6','H1')) t(SUB_ID,CAND_ID))
          TO '{pas2.as_posix()}' (FORMAT parquet)"""
    )
    con.execute(
        f"""COPY (SELECT * FROM (VALUES (70, TIMESTAMP '2024-03-01', true),
          (71, TIMESTAMP '2024-05-01', true)) t(file_number, receipt_date, most_recent))
          TO '{filings.as_posix()}' (FORMAT parquet)"""
    )
    committee_transfer_edges(oth, pas2, filings, out)
    rows = con.execute(
        f"select src_committee_id, dst_committee_id, dst_candidate_id, subtype, file_num, "
        f"available_at, amount, n_transactions from '{out.as_posix()}' order by 1, 5"
    ).fetchall()
    # Gifts are kept per filing with its receipt date; a filing missing from the receipt-date
    # table keeps a null date rather than a guessed one.
    assert rows == [
        ("C1", "C2", "H1", "24K", "70", datetime.datetime(2024, 3, 1), 150.0, 2),
        ("C1", "C2", "H1", "24K", "71", datetime.datetime(2024, 5, 1), 25.0, 1),
        ("C3", "C4", None, "24G", "73", None, 700.0, 1),
    ]


def test_independent_expenditures_flag_and_supersede(tmp_path):
    csv = tmp_path / "ie.csv"
    csv.write_text(
        "cand_id,spe_id,sup_opp,exp_amo,exp_date,dissem_dt,receipt_dat,file_num,prev_file_num,"
        "amndt_ind,tran_id\n"
        "H1,C1,S,100,01-FEB-24,02-FEB-24,05-FEB-24,10,,N,SE.1\n"
        "H1,C1,S,120,01-FEB-24,02-FEB-24,09-FEB-24,11,10,A1,SE.1\n"
        "H1,C9,S,9000000000,01-FEB-24,02-FEB-24,05-FEB-24,12,,N,SE.1\n"
    )
    summary, out = tmp_path / "webk.parquet", tmp_path / "out.parquet"
    con = duckdb.connect()
    con.execute(f"COPY (SELECT 'C1' AS CMTE_ID, '200' AS IND_EXP) TO '{summary.as_posix()}' (FORMAT parquet)")
    independent_expenditures(csv, summary, out)
    rows = con.execute(
        f"select file_num, amount, available_at, superseded_by_file_num, quality_flag "
        f"from '{out.as_posix()}' order by file_num"
    ).fetchall()
    assert rows == [
        ("10", 100.0, datetime.datetime(2024, 2, 5), "11", "ok"),
        ("11", 120.0, datetime.datetime(2024, 2, 9), None, "ok"),
        ("12", 9e9, datetime.datetime(2024, 2, 5), None, "unreconciled"),
    ]

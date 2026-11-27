import json

import duckdb

from pipeline.publish import politicians


def _table(con, path, sql):
    con.execute(f"COPY ({sql}) TO '{path.as_posix()}' (FORMAT parquet)")


def _fixture(p):
    con = duckdb.connect()
    _table(con, p / "legislator_crosswalk.parquet", """
        SELECT * FROM (VALUES
          ('A', 'Ann Senator', true, 'sen', 'MA', NULL, 'Democrat'),
          ('B', 'Bob Newmember', true, 'rep', 'TX', 7, 'Republican'),
          ('C', 'Cat Candidate', true, 'rep', 'CA', 12, 'Independent'),
          ('D', 'Dan Former', false, 'rep', 'NY', 3, 'Democrat'))
        t(bioguide, full_name, is_current, latest_term_type, latest_state, latest_district,
          latest_party)""")
    _table(con, p / "core_politician_candidate.parquet", """
        SELECT * FROM (VALUES
          ('A', true, 'S1', 2024, 'S', 'CA1'),
          ('A', true, 'H1', 2024, 'H', 'CH1'),
          ('B', true, 'H2', 2024, 'H', 'CB1'),
          ('C', true, 'S2', 2024, 'S', 'CC1'),
          ('D', false, 'H3', 2024, 'H', 'CD1'))
        t(bioguide, is_current, cand_id, cycle, office, principal_committee_id)""")
    _table(con, p / "core_committee.parquet", """
        SELECT * FROM (VALUES
          ('CA1', 'ANN FOR SENATE', 'S', NULL),
          ('C1', 'WIDGET WORKERS PAC', 'Q', 'WIDGET WORKERS UNION'),
          ('C2', 'STATE PARTY', 'Y', NULL),
          ('C3', 'FRIENDS OF ANN', 'O', NULL),
          ('C4', 'AGAINST ANN', 'O', NULL))
        t(committee_id, name, committee_type, connected_org_name)""")
    _table(con, p / "fec_webl_2024.parquet", """
        SELECT * FROM (VALUES
          ('S1', '1000', '600', '100', '50', '20', '30', '100', '800', '200', '0', '12/31/2024'),
          ('H1', '40', '40', '0', '0', '0', '0', '0', '40', '0', '0', '12/31/2024'),
          ('S2', '70', '70', '0', '0', '0', '0', '0', '10', '60', '5', '06/30/2024'),
          ('H3', '90', '90', '0', '0', '0', '0', '0', '90', '0', '0', '12/31/2024'))
        t(CAND_ID, TTL_RECEIPTS, TTL_INDIV_CONTRIB, OTHER_POL_CMTE_CONTRIB, POL_PTY_CONTRIB,
          CAND_CONTRIB, CAND_LOANS, TRANS_FROM_AUTH, TTL_DISB, COH_COP, DEBTS_OWED_BY,
          CVG_END_DT)""")
    _table(con, p / "edges_committee_transfers_2024.parquet", """
        SELECT src AS src_committee_id, cand AS dst_candidate_id, sub AS subtype, amt AS amount,
               n AS n_transactions, d1::DATE AS first_event_date, d2::DATE AS last_event_date
        FROM (VALUES
          ('C1', 'S1', '24K', 100.0, 2, '2024-01-02', '2024-03-04'),
          ('C2', 'S1', '24K', 300.0, 1, '2024-05-06', '2024-05-06'),
          ('C1', 'S1', '24G', 999.0, 1, '2024-05-06', '2024-05-06'),
          ('C1', 'H9', '24K', 50.0, 1, '2024-05-06', '2024-05-06'))
        t(src, cand, sub, amt, n, d1, d2)""")
    _table(con, p / "independent_expenditures_2024.parquet", """
        SELECT cand AS candidate_id, so AS support_oppose, sp AS spender_committee_id,
               q AS quality_flag, amt AS amount, d::TIMESTAMP AS available_at,
               sup AS superseded_by_file_num FROM (VALUES
          ('S1', 'S', 'C3', 'ok', 500.0, '2024-09-01', NULL),
          ('S1', 'S', 'C3', 'ok', 999.0, '2024-08-01', '77'),
          ('S1', 'O', 'C4', 'ok', 200.0, '2024-10-01', NULL),
          ('S1', 'S', 'C5', 'unreconciled', 1e9, '2024-10-01', NULL))
        t(cand, so, sp, q, amt, d, sup)""")
    _table(con, p / "filings_2024.parquet",
           "SELECT * FROM (VALUES ('2024-11-01'::DATE), ('2025-02-03'::DATE)) t(receipt_date)")


def test_member_records_show_the_arithmetic_and_keep_gaps_visible(tmp_path):
    _fixture(tmp_path)
    unresolved = [("Z", "Zed Unmatched", "no_fec_id_in_crosswalk")]
    pols, meta = politicians.build(tmp_path, 2024, unresolved)
    by_id = {r["bioguide"]: r for r in pols}

    assert sorted(by_id) == ["A", "B", "C"]  # former members are not published
    ann = by_id["A"]
    assert ann["campaign"]["candidate_id"] == "S1"
    parts = {p["key"]: p["amount"] for p in ann["campaign"]["receipts_breakdown"]}
    assert parts == {"individuals": 600, "committees": 100, "party": 50, "candidate": 50,
                     "own_committees": 100, "other": 100}
    assert sum(parts.values()) == ann["campaign"]["totals"]["receipts"]
    assert ann["campaign"]["breakdown_adds_up"]
    assert ann["campaign"]["coverage_end_date"] == "2024-12-31"
    assert [c["candidate_id"] for c in ann["other_campaigns"]] == ["H1"]

    gifts = ann["committee_contributions"]
    assert (gifts["itemized_total"], gifts["fec_reported_total"], gifts["n_committees"]) == (
        400, 150, 2)
    assert [g["committee_id"] for g in gifts["top"]] == ["C2", "C1"]  # 24G transfers excluded
    assert gifts["top"][1]["connected_organization"] == "WIDGET WORKERS UNION"

    outside = ann["outside_spending"]
    assert (outside["support_total"], outside["oppose_total"]) == (500, 200)  # superseded dropped
    assert outside["excluded_unreconciled_total"] == 1e9
    assert outside["top_support"][0]["first_available_at"] == "2024-09-01"

    assert by_id["B"]["campaign"] is None and by_id["B"]["other_campaigns"] == []
    # A House member whose only 2024 summary is a Senate run gets no main campaign.
    assert by_id["C"]["campaign"] is None
    assert [c["office"] for c in by_id["C"]["other_campaigns"]] == ["S"]

    assert meta["filings_received_through"] == "2025-02-03"
    assert (meta["n_members"], meta["n_with_campaign"]) == (3, 1)
    assert meta["unresolved_members"][0]["bioguide"] == "Z"


def test_write_is_repeatable_and_holds_no_donor_level_fields(tmp_path):
    _fixture(tmp_path)
    out = tmp_path / "published"
    politicians.write(tmp_path, 2024, out)
    first = {f: f.read_bytes() for f in out.rglob("*.json")}
    politicians.write(tmp_path, 2024, out)
    assert {f: f.read_bytes() for f in out.rglob("*.json")} == first
    assert len(list((out / "2024" / "politicians").glob("*.json"))) == 3

    index = json.loads((out / "2024" / "index.json").read_text(encoding="utf-8"))
    assert [r["receipts"] for r in index] == [1000, None, None]
    text = " ".join(b.decode("utf-8") for b in first.values()).lower()
    for field in ("contributor", "employer", "occupation", "zip_code", "address"):
        assert field not in text

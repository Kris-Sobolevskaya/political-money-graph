import json

import duckdb

from pipeline.publish import committees, politicians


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
          ('CA1', 'ANN FOR SENATE', 'S', 'P', NULL, NULL),
          ('C1', 'WIDGET WORKERS PAC', 'Q', 'U', 'L', 'WIDGET WORKERS UNION'),
          ('C2', 'STATE PARTY', 'Y', 'U', NULL, 'NONE'),
          ('C3', 'FRIENDS OF ANN', 'O', 'U', 'C', 'ACME AIRLINES, INC.'),
          ('C4', 'AGAINST ANN', 'O', 'U', 'C', 'BETA BUILDERS INC.'),
          ('C5', 'JOKE PAC', 'O', 'U', NULL, 'SAME NAME'),
          ('C6', 'WIDGET LOCAL 7 PAC', 'Q', 'U', 'L', 'WIDGET WORKERS LOCAL 7'))
        t(committee_id, name, committee_type, designation, org_type, connected_org_name)""")
    _table(con, p / "registry_irs.parquet", """
        SELECT * FROM (VALUES
          ('Widget Workers Union', '111', '05', 'J40'),
          ('ACME AIRLINES INC', '222', '09', 'Y43'),
          ('BETA BUILDERS INC', '333', '06', NULL),
          ('SAME NAME', '444', '04', NULL),
          ('SAME NAME', '555', '04', NULL))
        t(name, id, subsection, ntee_code), (SELECT 'irs' AS source, '2026-11-09' AS vintage)""")
    _table(con, p / "fec_webk_2024.parquet", """
        SELECT * FROM (VALUES
          ('C1', '500', '300', '50', '100', '450', '400', '0', '50', '0', '12/31/2024'))
        t(CMTE_ID, TTL_RECEIPTS, INDV_CONTRIB, OTHER_POL_CMTE_CONTRIB, TRANS_FROM_AFF, TTL_DISB,
          CONTRIB_TO_OTHER_CMTE, IND_EXP, COH_COP, DEBTS_OWED_BY, CVG_END_DT)""")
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
        SELECT src AS src_committee_id, dst AS dst_committee_id, cand AS dst_candidate_id,
               sub AS subtype, amt AS amount, n AS n_transactions,
               d1::DATE AS first_event_date, d2::DATE AS last_event_date,
               av::TIMESTAMP AS available_at
        FROM (VALUES
          ('C1', 'CA1', 'S1', '24K', 60.0, 1, '2024-01-02', '2024-01-02', '2024-04-15'),
          ('C1', 'CA1', 'S1', '24K', 40.0, 1, '2024-03-04', '2024-03-04', '2024-07-15'),
          ('C2', 'CA1', 'S1', '24K', 300.0, 1, '2024-05-06', '2024-05-06', '2024-07-15'),
          ('C1', 'C2', NULL, '24G', 999.0, 1, '2024-05-06', '2024-05-06', '2024-07-15'),
          ('C6', 'C1', NULL, '24G', 80.0, 1, '2024-02-01', '2024-02-01', '2024-04-15'),
          ('C1', 'CH9', 'H9', '24K', 50.0, 1, '2024-05-06', '2024-05-06', '2024-07-15'))
        t(src, dst, cand, sub, amt, n, d1, d2, av)""")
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
    # Both dates: when the gifts were made and when their filings reached the FEC.
    assert (gifts["top"][1]["first_date"], gifts["top"][1]["first_available_at"],
            gifts["top"][1]["last_available_at"]) == ("2024-01-02", "2024-04-15", "2024-07-15")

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
    runs = []
    for _ in range(2):
        records, _meta = politicians.write(tmp_path, 2024, out)
        committees.write(tmp_path, 2024, out, records)
        runs.append({f: f.read_bytes() for f in out.rglob("*.json")})
    first = runs[0]
    assert runs[1] == first
    assert len(list((out / "2024" / "politicians").glob("*.json"))) == 3

    index = json.loads((out / "2024" / "index.json").read_text(encoding="utf-8"))
    assert [r["receipts"] for r in index] == [1000, None, None]
    text = " ".join(b.decode("utf-8") for b in first.values()).lower()
    for field in ("contributor", "employer", "occupation", "zip_code", "address"):
        assert field not in text


def test_committee_overviews_show_registration_money_and_links_to_members(tmp_path):
    _fixture(tmp_path)
    pols, _ = politicians.build(tmp_path, 2024)
    cmtes, index = committees.build(tmp_path, 2024, pols)
    by_id = {c["committee_id"]: c for c in cmtes}

    # Only committees that gave to or spent on a sitting member's main campaign; C6 only paid
    # another PAC, and the gift to H9 is not a sitting member's.
    assert sorted(by_id) == ["C1", "C2", "C3", "C4", "C5"]

    pac = by_id["C1"]
    assert pac["registration"] == {
        "committee_type": {"code": "Q", "label": "PAC - qualified"},
        "designation": {"code": "U", "label": "Unauthorized"},
        "organization_type": {"code": "L", "label": "Labor organization"},
        "connected_organization": "WIDGET WORKERS UNION",
        "irs_exempt_organization": {
            "ein": "111", "name": "Widget Workers Union", "match": "exact_name",
            "subsection": {"code": "501(c)(5)",
                           "label": "Labor, agricultural or horticultural organization"},
            "ntee": {"code": "J40", "major_group": "J", "major_group_label": "Employment"},
            "vintage": "2026-11-09", "source_url": committees.IRS_SOURCE_URL,
        },
    }
    irs = {cid: by_id[cid]["registration"]["irs_exempt_organization"] for cid in by_id}
    assert irs["C3"] is None  # a same-name employee benefit plan is not the sponsor
    assert (irs["C4"]["match"], irs["C4"]["ntee"]) == ("possible_match", None)  # a corporation
    assert irs["C5"] is None  # two EINs share the name: left unmatched
    parts = {p["key"]: p["amount"] for p in pac["finances"]["receipts_breakdown"]}
    assert parts == {"individuals": 300, "other_committees": 50, "affiliated_committees": 100,
                     "other": 50}
    assert sum(parts.values()) == pac["finances"]["receipts"]
    assert pac["funded_by_committees"]["top"][0]["committee_id"] == "C6"
    assert pac["funded_by_committees"]["top"][0]["kind"] == "transfer_from_affiliate"

    [ann] = pac["gave_to_members"]["members"]
    assert (ann["bioguide"], ann["amount"], ann["n_transactions"]) == ("A", 100, 2)
    assert (ann["first_available_at"], ann["last_available_at"]) == ("2024-04-15", "2024-07-15")
    # The member page and the committee page agree on the same gift.
    member_side = next(g for g in pols[0]["committee_contributions"]["top"]
                       if g["committee_id"] == "C1")
    assert member_side["amount"] == ann["amount"]

    assert by_id["C2"]["finances"] is None  # no PAC summary row: shown as a gap, not zero
    assert by_id["C2"]["registration"]["connected_organization"] is None  # filed as NONE
    outside = by_id["C3"]["outside_spending_on_members"]
    assert (outside["support_total"], outside["support"][0]["bioguide"]) == (500, "A")
    joke = by_id["C5"]["outside_spending_on_members"]
    assert (joke["excluded_unreconciled_total"], joke["support"]) == (1e9, [])

    assert {r["committee_id"]: r["n_members_funded"] for r in index}["C1"] == 1

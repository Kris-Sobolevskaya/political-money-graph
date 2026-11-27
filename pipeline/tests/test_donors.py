import duckdb

from pipeline.resolution import donors


def test_prepare_records_parses_names(tmp_path):
    edges = tmp_path / "edges.parquet"
    con = duckdb.connect()
    con.execute(
        f"""COPY (SELECT * FROM (VALUES
            ('FLITNER, PAULA MRS.', 'CODY', 'WY', '82414', 'Ranch Co, Inc.', 'OWNER', 10.0, 'contribution'),
            ('SAWYER, RANDY KENT MR.', 'JACKSON', 'WY', '83001', NULL, NULL, 5.0, 'contribution'),
            ('LEE, ANN', 'RENO', 'NV', '89501', NULL, NULL, 7.0, 'contribution'),
            ('SMITH, BOB', 'CODY', 'WY', '82414', NULL, NULL, 99.0, 'ie_only_committee'))
            t(name, city, state, zip5, employer, occupation, amount, subtype))
            TO '{edges.as_posix()}' (FORMAT parquet)"""
    )
    donors.prepare_records(con, edges, state="WY")
    rows = con.execute(
        "select last_name, first_name, middle_initial, employer_norm from donor_records order by 1"
    ).fetchall()
    assert rows == [
        ("FLITNER", "PAULA", None, "RANCH CO INC"),
        ("SAWYER", "RANDY", "K", None),
    ]


def test_tiny_state_is_left_unmerged(tmp_path):
    import duckdb

    from pipeline.resolution import donors

    edges = tmp_path / "edges.parquet"
    duckdb.connect().execute(
        f"""COPY (SELECT * FROM (VALUES
              ('Lee, Ann', 'Apia', 'ZZ', '00001', 'Acme', 'Eng', 10.0, 'contribution'))
              t(name, city, state, zip5, employer, occupation, amount, subtype))
            TO '{edges.as_posix()}' (FORMAT parquet)"""
    )
    out = donors.resolve_state(edges, "ZZ", tmp_path / "work", tmp_path / "out.parquet")
    rows = duckdb.connect().execute(f"select cluster_id from '{out.as_posix()}'").fetchall()
    assert len(rows) == 1

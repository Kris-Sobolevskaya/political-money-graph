import duckdb
import pytest

from pipeline.resolution import employers


@pytest.mark.parametrize(
    ("raw", "norm", "cls"),
    [
        ("Google, LLC", "GOOGLE", "named"),
        ("THE Boeing Co.", "BOEING", "named"),
        ("AT&T Inc", "AT AND T", "named"),
        ("NOT-EMPLOYED", "NOT EMPLOYED", "not_employed"),
        ("N/A", "N A", "placeholder"),
        ("Retired", "RETIRED", "retired"),
        ("U.S. Army", "U S ARMY", "government"),
        ("State of Ohio", "STATE OF OHIO", "government"),
        ("USPS", "USPS", "government"),
        ("City of Hope", "CITY OF HOPE", "named"),
        ("Federal Express", "FEDERAL EXPRESS", "named"),
        ("Self-Employed", "SELF EMPLOYED", "self_employed"),
        (None, "", "placeholder"),
    ],
)
def test_normalize_and_classify(raw, norm, cls):
    assert employers.normalize(raw) == norm
    assert employers.classify(norm) == cls


def test_alias_with_unknown_relation_is_rejected(tmp_path):
    path = tmp_path / "aliases.csv"
    path.write_text("employer_norm,cik,relation,evidence\nGOOGLE,1652044,cousin,some evidence\n")
    with pytest.raises(ValueError):
        employers.load_aliases(path)


def test_shipped_aliases_are_normalized_and_documented():
    aliases = employers.load_aliases()
    assert aliases
    assert all(employers.normalize(name) == name for name in aliases)


def test_alias_without_evidence_is_rejected(tmp_path):
    path = tmp_path / "aliases.csv"
    path.write_text("employer_norm,cik,evidence\nGOOGLE,1652044,\n")
    with pytest.raises(ValueError):
        employers.load_aliases(path)


def test_match_is_exact_or_alias_only(tmp_path):
    con = duckdb.connect()
    edges = tmp_path / "edges.parquet"
    con.execute(
        f"""COPY (SELECT * FROM (VALUES
              ('Acme Corp', 100.0, 'contribution'), ('ACME, INC.', 50.0, 'contribution'),
              ('Acmee Corporation', 10.0, 'contribution'), ('Gizmo', 5.0, 'contribution'),
              ('RETIRED', 20.0, 'contribution'), ('Acme Corp', 999.0, 'ie_only_committee'))
              t(employer, amount, subtype)) TO '{edges.as_posix()}' (FORMAT parquet)"""
    )
    seed = [(1, "ACM", "Acme Inc.", "ACME")]
    out = employers.build_employer_table(
        edges.as_posix(), tmp_path / "out.parquet", seed_rows=seed, aliases={"GIZMO": (2, "subsidiary")}
    )
    rows = {
        r[0]: r[1:]
        for r in con.execute(
            f"select employer_raw, match_type, cik, dollars from '{out.as_posix()}'"
        ).fetchall()
    }
    assert rows["Acme Corp"] == ("exact_normalized", 1, 100.0)
    assert rows["ACME, INC."] == ("exact_normalized", 1, 50.0)
    assert rows["Acmee Corporation"][0] == "none"
    assert rows["Gizmo"] == ("alias", 2, 5.0)
    assert rows["RETIRED"][0] == "none"


def test_sql_normalization_matches_python():
    samples = ["Google, LLC", "THE Boeing Co.", "AT&T Inc", "Acme Co Inc", "NOT-EMPLOYED", "X", None, "A. B. Smith LLP"]
    con = duckdb.connect()
    for raw in samples:
        got = con.execute(f"select {employers.normalize_sql('?')}", [raw]).fetchone()[0]
        assert got == employers.normalize(raw), raw


def test_seed_titles_lose_state_tag(tmp_path):
    seed = tmp_path / "seed.json"
    seed.write_text(
        '{"0": {"cik_str": 1133421, "ticker": "NOC", "title": "NORTHROP GRUMMAN CORP /DE/"},'
        ' "1": {"cik_str": 5, "ticker": "TM", "title": "TOYOTA MOTOR CORP/"}}'
    )
    assert [r[3] for r in employers.load_company_seed(seed)] == ["NORTHROP GRUMMAN", "TOYOTA MOTOR"]


def _write_registry(tmp_path, name, source, rows):
    path = tmp_path / f"{name}.parquet"
    con = duckdb.connect()
    con.execute("CREATE TABLE r (name VARCHAR, id VARCHAR, source VARCHAR, vintage VARCHAR)")
    con.executemany("INSERT INTO r VALUES (?,?,?,?)", [(n, i, source, "2026-11-11") for n, i in rows])
    con.execute(f"COPY r TO '{path.as_posix()}' (FORMAT parquet)")
    return path


def test_registry_tiers(tmp_path):
    con = duckdb.connect()
    edges = tmp_path / "edges.parquet"
    names = [
        "Bain Capital", "Stewart", "Dup Partners", "Yale Foundation", "Gizmo Works",
        "State of Ohio", "City of Hope",
    ]  # fmt: skip
    values = ", ".join(f"('{n}', 10.0, 'contribution')" for n in names)
    con.execute(
        f"COPY (SELECT * FROM (VALUES {values}) t(employer, amount, subtype)) "
        f"TO '{edges.as_posix()}' (FORMAT parquet)"
    )
    gleif = _write_registry(
        tmp_path,
        "gleif",
        "gleif",
        [
            ("BAIN CAPITAL, LP", "LEI1"),
            ("THE STEWART, LLC", "LEI2"),  # one word: too generic to match
            ("Dup Partners LLC", "LEI3"),
            ("Dup Partners LP", "LEI4"),  # same normalized name, two entities: ambiguous
            ("Gizmo Works Inc", "LEI5"),
            ("State of Ohio", "LEI6"),
        ],
    )
    irs = _write_registry(
        tmp_path, "irs", "irs", [("YALE FOUNDATION", "EIN1"), ("Gizmo Works", "EIN2")]
    )
    seed = [(7, "GZM", "Gizmo Works Inc.", "GIZMO WORKS")]
    out = employers.build_employer_table(
        edges.as_posix(),
        tmp_path / "out.parquet",
        seed_rows=seed,
        aliases={},
        gleif_parquet=gleif,
        irs_parquet=irs,
    )
    rows = {
        r[0]: r[1:]
        for r in con.execute(
            f"select employer_raw, employer_class, match_type, cik, lei, ein, lei_vintage "
            f"from '{out.as_posix()}'"
        ).fetchall()
    }
    assert rows["Bain Capital"] == ("named", "registry_gleif", None, "LEI1", None, "2026-11-11")
    assert rows["Stewart"][1] == "none"
    assert rows["Dup Partners"][1] == "none"
    assert rows["Yale Foundation"] == ("named", "registry_irs", None, None, "EIN1", None)
    # The SEC tier decides; registry ids stay visible next to it.
    assert rows["Gizmo Works"] == ("named", "exact_normalized", 7, "LEI5", "EIN2", "2026-11-11")
    assert rows["State of Ohio"][:2] == ("government", "none")
    assert rows["State of Ohio"][3] is None  # no registry id on a government employer
    assert rows["City of Hope"][0] == "named"

import io
import zipfile

import duckdb
import httpx
import pytest

from pipeline import core
from pipeline.contracts import SchemaDrift
from pipeline.extract import fec, legislators

CCL_HEADER = [
    "CAND_ID", "CAND_ELECTION_YR", "FEC_ELECTION_YR", "CMTE_ID", "CMTE_TP", "CMTE_DSGN",
    "LINKAGE_ID",
]

LEGISLATORS_YAML = """
- id: {bioguide: A1, govtrack: 1, opensecrets: N1, fec: [H1]}
  name: {first: Ann, last: One, official_full: Ann One}
  terms: [{type: rep, start: '2025-01-03', end: '2027-01-03', state: WA, district: 1, party: Democrat}]
- id: {bioguide: B1, govtrack: 2}
  name: {first: Bob, last: Two}
  terms: [{type: sen, start: '2026-03-24', end: '2031-01-03', state: OK, party: Republican}]
- id: {bioguide: C1, fec: [H3]}
  name: {first: Cy, last: Three}
  terms: [{type: rep, start: '2026-09-01', end: '2027-01-03', state: GA, district: 13, party: Democrat}]
"""


def _write(con, path, query):
    con.execute(f"COPY ({query}) TO '{path.as_posix()}' (FORMAT parquet)")


@pytest.fixture
def parquet_dir(tmp_path):
    (tmp_path / "current.yaml").write_text(LEGISLATORS_YAML)
    (tmp_path / "historical.yaml").write_text("[]")
    original = dict(legislators.FILES)
    legislators.FILES.update(current="current.yaml", historical="historical.yaml")
    try:
        legislators.write_crosswalk(tmp_path, tmp_path / "legislator_crosswalk.parquet")
    finally:
        legislators.FILES.update(original)
    con = duckdb.connect()
    _write(
        con,
        tmp_path / "fec_cn_2024.parquet",
        """SELECT 2024 AS cycle, * FROM (VALUES
             ('H1','REP','H','WA','CMTE1'), ('H3','DEM','H','GA',NULL))
           t(CAND_ID, CAND_PTY_AFFILIATION, CAND_OFFICE, CAND_OFFICE_ST, CAND_PCC)""",
    )
    _write(
        con,
        tmp_path / "fec_ccl_2024.parquet",
        """SELECT * FROM (VALUES ('H1','2024','CMTE1','P'))
           t(CAND_ID, FEC_ELECTION_YR, CMTE_ID, CMTE_DSGN)""",
    )
    _write(
        con,
        tmp_path / "fec_cm_2024.parquet",
        """SELECT 2024 AS cycle, * FROM (VALUES ('CMTE1','Committee','C','P','','ORGCO','H1'))
           t(CMTE_ID, CMTE_NM, CMTE_TP, CMTE_DSGN, ORG_TP, CONNECTED_ORG_NM, CAND_ID)""",
    )
    return tmp_path


def test_unresolved_current_legislators_are_reported_with_reason(parquet_dir):
    _, unresolved = core.build(parquet_dir)
    assert {(bioguide, reason) for bioguide, _, reason in unresolved} == {
        ("B1", "no_fec_id_in_crosswalk"),
        ("C1", "no_principal_committee"),
    }


def _zip_bytes(member, text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member, text)
    return buffer.getvalue()


def test_load_master_rejects_extra_field(tmp_path):
    header = CCL_HEADER
    path = tmp_path / "ccl24.zip"
    path.write_bytes(_zip_bytes("ccl.txt", "H1|2024|2024|C1|H|P|1|EXTRA\n"))
    with pytest.raises(SchemaDrift):
        fec.load_master("ccl", 2024, path, tmp_path, header)


def test_load_master_writes_parquet_with_cycle(tmp_path):
    header = CCL_HEADER
    path = tmp_path / "ccl24.zip"
    path.write_bytes(_zip_bytes("ccl.txt", "H1|2024|2024|C1|H|P|1\n"))
    out = fec.load_master("ccl", 2024, path, tmp_path, header)
    rows = duckdb.sql(f"select cycle, CMTE_DSGN from '{out.as_posix()}'").fetchall()
    assert rows == [(2024, "P")]


def test_download_rejects_non_zip(tmp_path, monkeypatch):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=b"<html>error</html>")
    )
    monkeypatch.setattr(fec.time, "sleep", lambda s: None)
    with pytest.raises(ValueError):
        fec.download(
            "http://example.test/x.zip",
            tmp_path / "x.zip",
            client=httpx.Client(transport=transport),
        )


def test_download_skips_complete_file(tmp_path):
    dest = tmp_path / "x.zip"
    dest.write_bytes(_zip_bytes("a.txt", "x"))
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(200, headers={"content-length": str(dest.stat().st_size)})

    fec.download("http://example.test/x.zip", dest, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert calls == ["HEAD"]

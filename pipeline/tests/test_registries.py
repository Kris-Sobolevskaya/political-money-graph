import zipfile

import duckdb

from pipeline.extract import registries

GLEIF_HEADER = (
    '"LEI","Entity.LegalName","Entity.OtherEntityNames.OtherEntityName.1",'
    '"Entity.OtherEntityNames.OtherEntityName.2","Entity.OtherEntityNames.OtherEntityName.3",'
    '"Entity.OtherEntityNames.OtherEntityName.4","Entity.OtherEntityNames.OtherEntityName.5",'
    '"Entity.LegalAddress.Country","Entity.EntityStatus","Entity.EntityCategory"\n'
)


def test_stage_gleif_keeps_us_active_general_and_all_names(tmp_path):
    rows = (
        '"L1","Acme LLC","Acme Brand","","","","","US","ACTIVE","GENERAL"\n'
        '"L2","Beta Fund LP","","","","","","US","ACTIVE","FUND"\n'
        '"L3","Gamma SA","","","","","","FR","ACTIVE","GENERAL"\n'
        '"L4","Delta Inc","","","","","","US","INACTIVE","GENERAL"\n'
    )
    zip_path = tmp_path / "gleif.csv.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("golden.csv", GLEIF_HEADER + rows)
    out = registries.stage_gleif(zip_path, "2026-11-11", tmp_path / "gleif.parquet")
    got = duckdb.connect().execute(
        f"select name, id, source, vintage from '{out.as_posix()}' order by name"
    ).fetchall()
    assert got == [
        ("Acme Brand", "L1", "gleif", "2026-11-11"),
        ("Acme LLC", "L1", "gleif", "2026-11-11"),
    ]
    assert not (tmp_path / "golden.csv").exists()  # the large CSV is removed after staging


def test_stage_irs_reads_every_part(tmp_path):
    for part, name, ntee in ((1, "Alpha Foundation", "B20"), (2, "Beta Union", "")):
        (tmp_path / f"eo{part}.csv").write_text(
            f"EIN,NAME,SUBSECTION,NTEE_CD\n00000000{part},{name},0{part + 2},{ntee}\n")
    out = registries.stage_irs(
        [tmp_path / "eo1.csv", tmp_path / "eo2.csv"], "2026-11-09", tmp_path / "irs.parquet"
    )
    sql = f"select name, id, subsection, ntee_code from '{out.as_posix()}' order by id"
    got = duckdb.connect().execute(sql).fetchall()
    assert got == [("Alpha Foundation", "000000001", "03", "B20"),
                   ("Beta Union", "000000002", "04", None)]  # a blank code stays missing

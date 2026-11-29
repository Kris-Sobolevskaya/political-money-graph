"""Company-name registries used to link employer strings: GLEIF (LEI) and the IRS exempt-org list.

Both are public snapshots of today's registry, not as-of the contribution date, so every staged row
carries the vintage (publish or last-modified date) of the file it came from. Names are stored as
published; normalization and matching happen in pipeline/resolution/employers.py.

Output columns (one Parquet file per registry): name, id, source, vintage. The IRS file also keeps
`subsection` (the 501(c) paragraph) and `ntee_code` (the IRS category code), used on PAC pages.
"""

import zipfile
from email.utils import parsedate_to_datetime
from pathlib import Path

import duckdb
import httpx

from pipeline.extract.fec import download

GLEIF_LATEST = "https://goldencopy.gleif.org/api/v2/golden-copies/publishes/lei2/latest"
IRS_URL = "https://www.irs.gov/pub/irs-soi/eo{part}.csv"
IRS_PARTS = (1, 2, 3, 4)
GLEIF_NAME_COLUMNS = ["Entity.LegalName"] + [
    f"Entity.OtherEntityNames.OtherEntityName.{i}" for i in range(1, 6)
]


def fetch_gleif(raw_dir, client=None):
    """Download the latest LEI golden copy (CSV, zipped); returns (zip path, publish date)."""
    client = client or httpx.Client(follow_redirects=True, timeout=120)
    response = client.get(GLEIF_LATEST)
    response.raise_for_status()
    data = response.json()["data"]
    vintage = data["publish_date"][:10]
    url = data["full_file"]["csv"]["url"]
    dest = Path(raw_dir) / f"gleif_lei2_{vintage}.csv.zip"
    return download(url, dest, client=client), vintage


def stage_gleif(zip_path, vintage, out_path):
    """Keep US, active, general-category entities: legal name and up to five other names per LEI.

    The unzipped CSV is several GB; it is deleted as soon as the slim Parquet is written.
    """
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path) as archive:
        member = archive.namelist()[0]
        csv_path = Path(archive.extract(member, zip_path.parent))
    try:
        quoted = ", ".join(f'"{c}"' for c in GLEIF_NAME_COLUMNS)
        con = duckdb.connect()
        con.execute(
            f"""COPY (
                  SELECT DISTINCT name, id, 'gleif' AS source, '{vintage}' AS vintage FROM (
                    SELECT LEI AS id, unnest([{quoted}]) AS name
                    FROM read_csv('{csv_path.as_posix()}', all_varchar=true, ignore_errors=true)
                    WHERE "Entity.LegalAddress.Country" = 'US'
                      AND "Entity.EntityStatus" = 'ACTIVE'
                      AND "Entity.EntityCategory" = 'GENERAL')
                  WHERE name IS NOT NULL AND name <> ''
                ) TO '{Path(out_path).as_posix()}' (FORMAT parquet)"""
        )
    finally:
        csv_path.unlink(missing_ok=True)
    return Path(out_path)


def fetch_irs(raw_dir, client=None):
    """Download the four IRS exempt-organization files; returns (paths, last-modified date)."""
    client = client or httpx.Client(follow_redirects=True, timeout=120)
    paths = [
        download(
            IRS_URL.format(part=p),
            Path(raw_dir) / f"irs_eo{p}.csv",
            expect_zip=False,
            client=client,
        )
        for p in IRS_PARTS
    ]
    head = client.head(IRS_URL.format(part=IRS_PARTS[0]))
    head.raise_for_status()
    vintage = parsedate_to_datetime(head.headers["last-modified"]).date().isoformat()
    return paths, vintage


def stage_irs(paths, vintage, out_path):
    """One row per (organization name, EIN) , with its 501(c) subsection and category code."""
    files = "[" + ", ".join(f"'{Path(p).as_posix()}'" for p in paths) + "]"
    con = duckdb.connect()
    con.execute(
        f"""COPY (
              SELECT DISTINCT NAME AS name, EIN AS id, 'irs' AS source, '{vintage}' AS vintage,
                     SUBSECTION AS subsection, NULLIF(NTEE_CD, '') AS ntee_code
              FROM read_csv({files}, header=true, all_varchar=true, ignore_errors=true)
              WHERE NAME IS NOT NULL AND NAME <> ''
            ) TO '{Path(out_path).as_posix()}' (FORMAT parquet)"""
    )
    return Path(out_path)

"""Extract the congress-legislators ID crosswalk to Parquet."""

from pathlib import Path

import duckdb
import httpx
import yaml

BASE_URL = "https://unitedstates.github.io/congress-legislators"
FILES = {"current": "legislators-current.yaml", "historical": "legislators-historical.yaml"}


def fetch(raw_dir):
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    for filename in FILES.values():
        response = httpx.get(f"{BASE_URL}/{filename}", follow_redirects=True, timeout=120)
        response.raise_for_status()
        (raw_dir / filename).write_bytes(response.content)


def rows(path, is_current):
    """One row per legislator with external IDs and the most recent term."""
    for person in yaml.load(Path(path).read_text(encoding="utf-8"), Loader=yaml.CSafeLoader):
        ids = person["id"]
        term = person["terms"][-1]
        yield (
            ids["bioguide"],
            ids.get("govtrack"),
            ids.get("opensecrets"),
            [str(i) for i in ids.get("fec", [])],
            person["name"].get("official_full")
            or f"{person['name'].get('first', '')} {person['name']['last']}".strip(),
            person["name"]["last"],
            is_current,
            term["type"],
            term["state"],
            str(term["district"]) if "district" in term else None,
            term.get("party"),
            term["start"],
            term["end"],
        )


def write_crosswalk(raw_dir, out_path):
    """Write legislator_crosswalk.parquet from the downloaded YAML files."""
    con = duckdb.connect()
    con.execute(
        """
        CREATE TABLE legislators (
            bioguide VARCHAR, govtrack INTEGER, opensecrets VARCHAR, fec_ids VARCHAR[],
            full_name VARCHAR, last_name VARCHAR, is_current BOOLEAN, latest_term_type VARCHAR,
            latest_state VARCHAR, latest_district VARCHAR, latest_party VARCHAR,
            latest_term_start DATE, latest_term_end DATE)
        """
    )
    for key, filename in FILES.items():
        batch = list(rows(Path(raw_dir) / filename, key == "current"))
        if batch:
            con.executemany("INSERT INTO legislators VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
    con.execute(f"COPY legislators TO '{Path(out_path).as_posix()}' (FORMAT parquet)")
    return Path(out_path)

"""Filing receipt dates from the OpenFEC /filings/ endpoint.

The FEC bulk files carry FILE_NUM but no filing date; the date the FEC received each filing
(receipt_date) is the availability time for every row in that filing. Results are cached as JSON
lines so an interrupted or repeated run only fetches filing numbers it does not have yet.
"""

import json
import time
from pathlib import Path

import duckdb
import httpx

URL = "https://api.open.fec.gov/v1/filings/"
BATCH = 100  # API maximum per_page
FIELDS = (
    "file_number", "receipt_date", "committee_id", "form_type", "report_type",
    "amendment_indicator", "amendment_version", "previous_file_number", "most_recent",
    "most_recent_file_number", "is_amended", "coverage_start_date", "coverage_end_date",
)  # fmt: skip


def _get(client, params, retries=5):
    """GET with backoff on rate limiting; sleeps until the allowance recovers when it runs low."""
    for _ in range(retries):
        response = client.get(URL, params=params, timeout=60)
        if response.status_code == 429:
            time.sleep(int(response.headers.get("retry-after", 60)))
            continue
        response.raise_for_status()
        if int(response.headers.get("x-ratelimit-remaining", "10")) <= 2:
            time.sleep(60)
        return response.json()
    raise RuntimeError("OpenFEC rate limit did not recover after retries")


def fetch_filings(file_numbers, api_key, cache_path, pause=0.5, client=None):
    """Fetch filing records into a JSON-lines cache; returns the file numbers found.

    Negative file numbers in the bulk files are not looked up (they are reported by the caller).
    """
    cache_path = Path(cache_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    known = set()
    if cache_path.exists():
        known = {json.loads(line)["file_number"] for line in cache_path.read_text().splitlines()}
    wanted = sorted({int(n) for n in file_numbers if int(n) > 0} - known)
    client = client or httpx.Client()
    with cache_path.open("a", encoding="utf-8") as cache:
        for start in range(0, len(wanted), BATCH):
            batch = wanted[start : start + BATCH]
            body = _get(client, {"api_key": api_key, "per_page": BATCH, "file_number": batch})
            for record in body["results"]:
                cache.write(json.dumps({k: record.get(k) for k in FIELDS}) + "\n")
            cache.flush()
            time.sleep(pause)
    return {json.loads(line)["file_number"] for line in cache_path.read_text().splitlines()}


def write_parquet(cache_path, out_path):
    """Convert the JSON-lines cache to Parquet, one row per filing."""
    duckdb.connect().execute(
        f"""COPY (SELECT DISTINCT * FROM read_json('{Path(cache_path).as_posix()}',
                format='newline_delimited')) TO '{Path(out_path).as_posix()}' (FORMAT parquet)"""
    )
    return Path(out_path)

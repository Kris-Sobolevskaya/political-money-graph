"""Extract FEC master files (candidates, committees, linkages) to Parquet."""

import time
import zipfile
from pathlib import Path

import duckdb
import httpx

from pipeline.contracts import check_columns, check_field_counts, load_contract

BASE_URL = "https://www.fec.gov/files/bulk-downloads"
CONTRACT_DIR = Path(__file__).resolve().parents[1] / "contracts"
MASTER_FILES = ("cn", "cm", "ccl")
# Large per-cycle files: bulk name -> member inside the zip that holds the data.
CYCLE_FILES = {"indiv": "itcont.txt", "pas2": "itpas2.txt", "oth": "itoth.txt"}
# Committee summary files used to reconcile totals; the FEC publishes no header file for them.
SUMMARY_FILES = ("webl", "webk")


def download(url, dest, expect_zip=True, attempts=4, client=None):
    """Stream a file to disk, resuming a partial download and skipping a complete one.

    A complete file is one whose size equals the server's Content-Length (and which opens as a zip
    when expect_zip). Anything that is not a valid zip (such as an error page) is rejected.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    client = client or httpx.Client(follow_redirects=True, timeout=120)
    for attempt in range(attempts):
        try:
            head = client.head(url)
            head.raise_for_status()
            size = int(head.headers.get("content-length", -1))
            if dest.exists() and dest.stat().st_size == size:
                if not expect_zip or zipfile.is_zipfile(dest):
                    return dest
            part = dest.with_name(dest.name + ".part")
            have = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={have}-"} if have else {}
            with client.stream("GET", url, headers=headers) as response:
                response.raise_for_status()
                mode = "ab" if response.status_code == 206 else "wb"
                with part.open(mode) as handle:
                    for chunk in response.iter_bytes(1 << 20):
                        handle.write(chunk)
            part.replace(dest)
            if expect_zip and not zipfile.is_zipfile(dest):
                dest.unlink()
                raise ValueError(f"{url} did not return a zip file")
            return dest
        except (httpx.HTTPError, ValueError):
            if attempt == attempts - 1:
                raise
            time.sleep(2**attempt)


def fetch_header_columns(name):
    """Column names from the FEC's own header file for a bulk file."""
    url = f"{BASE_URL}/data_dictionaries/{name}_header_file.csv"
    response = httpx.get(url, follow_redirects=True, timeout=60)
    response.raise_for_status()
    return response.text.strip().split(",")


def load_master(name, cycle, zip_path, out_dir, header_columns=None, member=None):
    """Validate one master file against its contract and write it to Parquet.

    header_columns is None when the FEC publishes no header file for the source; the contract's
    field count check still applies. member names the data file inside the zip when the zip
    holds more than one file. Returns the Parquet path. Raises SchemaDrift on any format change.
    """
    contract = load_contract(CONTRACT_DIR / f"fec_{name}.yaml")
    if header_columns is not None:
        check_columns(contract, header_columns)

    with zipfile.ZipFile(zip_path) as archive:
        if member is None:
            (member,) = archive.namelist()
        with archive.open(member) as handle:
            sample = (line.decode("utf-8") for line in handle)
            check_field_counts(contract, sample)
        extracted = archive.extract(member, Path(out_dir) / f"_tmp_{name}_{cycle}")

    out = Path(out_dir) / f"fec_{name}_{cycle}.parquet"
    columns = ", ".join(f"'{c}': 'VARCHAR'" for c in contract.columns)
    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
            SELECT *, {int(cycle)} AS cycle FROM read_csv(
                '{Path(extracted).as_posix()}', delim='|', header=false, quote='', escape='',
                columns={{{columns}}}, ignore_errors=false)
        ) TO '{out.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
        """
    )
    Path(extracted).unlink()
    Path(extracted).parent.rmdir()
    return out


def fetch_cycle(cycle, raw_dir):
    """Download every FEC file one cycle needs; returns {name: path}."""
    yy = str(cycle)[-2:]
    raw_dir = Path(raw_dir)
    paths = {}
    for name in (*MASTER_FILES, *CYCLE_FILES, *SUMMARY_FILES):
        paths[name] = download(f"{BASE_URL}/{cycle}/{name}{yy}.zip", raw_dir / f"{name}{yy}.zip")
    ie = f"independent_expenditure_{cycle}.csv"
    paths["ie"] = download(f"{BASE_URL}/{cycle}/{ie}", raw_dir / ie, expect_zip=False)
    return paths


def stage_cycle(cycle, raw_dir, out_dir):
    """Validate and convert one cycle's downloaded files to Parquet; returns the output paths."""
    yy = str(cycle)[-2:]
    outputs = []
    for name in MASTER_FILES:
        zip_path = Path(raw_dir) / f"{name}{yy}.zip"
        outputs.append(load_master(name, cycle, zip_path, out_dir, fetch_header_columns(name)))
    outputs += extract_cycle_files(cycle, raw_dir, out_dir)
    for name in SUMMARY_FILES:
        outputs.append(load_master(name, cycle, Path(raw_dir) / f"{name}{yy}.zip", out_dir))
    return outputs


def extract_masters(cycles, raw_dir, out_dir):
    """Download and convert cn, cm, and ccl for each two-digit-year cycle (e.g. 2024)."""
    outputs = []
    for name in MASTER_FILES:
        header = fetch_header_columns(name)
        for cycle in cycles:
            yy = str(cycle)[-2:]
            zip_path = download(
                f"{BASE_URL}/{cycle}/{name}{yy}.zip", Path(raw_dir) / f"{name}{yy}.zip"
            )
            outputs.append(load_master(name, cycle, zip_path, out_dir, header))
    return outputs


def extract_cycle_files(cycle, raw_dir, out_dir, names=tuple(CYCLE_FILES)):
    """Convert the large per-cycle files (already downloaded to raw_dir) to Parquet."""
    yy = str(cycle)[-2:]
    outputs = []
    for name in names:
        outputs.append(
            load_master(
                name,
                cycle,
                Path(raw_dir) / f"{name}{yy}.zip",
                out_dir,
                header_columns=fetch_header_columns(name),
                member=CYCLE_FILES[name],
            )
        )
    return outputs

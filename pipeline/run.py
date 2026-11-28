"""Rerun the whole data build by hand: python -m pipeline.run all --cycle 2024

Steps are independent and safe to repeat: downloads resume and skip complete files, staging and
building overwrite their outputs. See docs/RUNBOOK.md.
"""

import argparse
import sys
import time

import duckdb

from pipeline import checks, config, core, edges, transfers
from pipeline.extract import fec, filings, legislators, registries
from pipeline.publish import committees, politicians
from pipeline.resolution import donors, employers

RAW = config.ROOT / "raw"
FEC_RAW = RAW / "fec"
LEGISLATORS_RAW = RAW / "legislators"
PARQUET = RAW / "parquet"
REGISTRIES_RAW = RAW / "registries"
GLEIF_PARQUET = PARQUET / "registry_gleif.parquet"
IRS_PARQUET = PARQUET / "registry_irs.parquet"
PUBLISHED = config.ROOT / "published"
DEFAULT_CYCLES = (2020, 2022, 2024, 2026)


def log(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def fetch(cycles):
    """Download source files (complete downloads are skipped, partial ones resume)."""
    for cycle in cycles:
        log(f"fetching FEC files for {cycle}")
        fec.fetch_cycle(cycle, FEC_RAW)
    log("fetching legislators")
    legislators.fetch(LEGISLATORS_RAW)


def stage(cycles):
    """Check files against their contracts and convert to Parquet."""
    PARQUET.mkdir(parents=True, exist_ok=True)
    for cycle in cycles:
        log(f"staging {cycle}")
        fec.stage_cycle(cycle, FEC_RAW, PARQUET)
    legislators.write_crosswalk(LEGISLATORS_RAW, PARQUET / "legislator_crosswalk.parquet")


def build(cycles):
    """Build core tables, donor and transfer edges, and independent expenditures."""
    unresolved = core.write_core(PARQUET)
    log(f"core tables written; {len(unresolved)} current legislators unresolved")
    for row in unresolved:
        log(f"  unresolved: {row}")
    for cycle in cycles:
        edges.donor_committee_edges(
            PARQUET / f"fec_indiv_{cycle}.parquet",
            PARQUET / f"filings_{cycle}.parquet",
            PARQUET / f"edges_donor_record_committee_{cycle}.parquet",
        )
        transfers.committee_transfer_edges(
            PARQUET / f"fec_oth_{cycle}.parquet",
            PARQUET / f"fec_pas2_{cycle}.parquet",
            PARQUET / f"filings_{cycle}.parquet",
            PARQUET / f"edges_committee_transfers_{cycle}.parquet",
        )
        transfers.independent_expenditures(
            FEC_RAW / f"independent_expenditure_{cycle}.csv",
            PARQUET / f"fec_webk_{cycle}.parquet",
            PARQUET / f"independent_expenditures_{cycle}.parquet",
        )
        log(f"built edges for {cycle}")


def check(cycles):
    """Run reconciliation checks; returns False if any fail."""
    ok = True
    for cycle in cycles:
        for name, passed, detail in checks.run_all(PARQUET.as_posix(), cycle):
            ok &= passed
            log(f"{cycle} {'PASS' if passed else 'FAIL'} {name}: {detail}")
    return ok


def filing_dates(cycles):
    """Fetch FEC receipt dates for every filing the contribution files reference (slow: API)."""
    api_key = config.fec_api_key()
    for cycle in cycles:
        p = PARQUET.as_posix()
        numbers = [
            r[0]
            for r in duckdb.connect()
            .execute(
                f"SELECT FILE_NUM FROM read_parquet('{p}/fec_indiv_{cycle}.parquet') "
                f"UNION SELECT FILE_NUM FROM read_parquet('{p}/fec_oth_{cycle}.parquet')"
            )
            .fetchall()
        ]
        cache = RAW / "filings" / f"filings_{cycle}.jsonl"
        log(f"fetching receipt dates for {len(numbers)} filings ({cycle}); cache {cache}")
        filings.fetch_filings(numbers, api_key, cache)
        filings.write_parquet(cache, PARQUET / f"filings_{cycle}.parquet")


def fetch_registries():
    """Download and stage the GLEIF and IRS name registries (5 GB of temporary disk)."""
    PARQUET.mkdir(parents=True, exist_ok=True)
    log("fetching GLEIF golden copy")
    zip_path, vintage = registries.fetch_gleif(REGISTRIES_RAW)
    registries.stage_gleif(zip_path, vintage, GLEIF_PARQUET)
    log(f"GLEIF staged (published {vintage})")
    paths, vintage = registries.fetch_irs(REGISTRIES_RAW)
    registries.stage_irs(paths, vintage, IRS_PARQUET)
    log(f"IRS exempt organizations staged (last modified {vintage})")


def resolve(cycles, states):
    """Employer table per cycle, then donor clusters for the listed states (slow nationally)."""
    if not (GLEIF_PARQUET.exists() and IRS_PARQUET.exists()):
        fetch_registries()
    seed_path = RAW / "sec" / "company_tickers.json"
    if not seed_path.exists():
        seed_path.parent.mkdir(parents=True, exist_ok=True)
        employers.fetch_company_seed(config.sec_user_agent(), seed_path)
    seed_rows = employers.load_company_seed(seed_path)
    for cycle in cycles:
        edges_file = PARQUET / f"edges_donor_record_committee_{cycle}.parquet"
        employers.build_employer_table(
            edges_file.as_posix(),
            PARQUET / f"employers_{cycle}.parquet",
            seed_rows=seed_rows,
            gleif_parquet=GLEIF_PARQUET,
            irs_parquet=IRS_PARQUET,
        )
        log(f"employer table written for {cycle}")
        for state in states:
            out = PARQUET / f"donor_clusters_{cycle}_{state}.parquet"
            donors.resolve_state(edges_file, state, RAW / "resolution", out)
            log(f"donor clusters written for {cycle} {state}")


def publish(cycles):
    """Write the website's per-member JSON files to published/ (see docs/published-data.md)."""
    _, unresolved = core.build(PARQUET)
    for cycle in cycles:
        records, meta = politicians.write(PARQUET, cycle, PUBLISHED, unresolved)
        n_committees = committees.write(PARQUET, cycle, PUBLISHED, records)
        log(f"published {meta['n_members']} members for {cycle} "
            f"({meta['n_with_campaign']} with a {cycle} campaign summary) "
            f"and {n_committees} committees")


def clean():
    """Delete downloaded zips and CSVs (Parquet outputs and the filings cache are kept)."""
    for pattern in ("*.zip", "*.csv", "*.part"):
        for path in FEC_RAW.glob(pattern):
            path.unlink()
            log(f"deleted {path.name}")
    for path in (*REGISTRIES_RAW.glob("*.zip"), *REGISTRIES_RAW.glob("*.csv")):
        path.unlink()
        log(f"deleted {path.name}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "step", choices=[
            "fetch", "stage", "build", "check", "filings", "registries", "resolve", "publish",
            "clean", "all",
        ]
    )
    parser.add_argument("--state", action="append", help="repeatable; required for resolve")
    parser.add_argument("--cycle", type=int, action="append", help="repeatable; default 2020-2026")
    args = parser.parse_args(argv)
    cycles = tuple(args.cycle or DEFAULT_CYCLES)
    steps = {
        "fetch": fetch, "stage": stage, "build": build, "filings": filing_dates, "publish": publish,
    }
    if args.step == "all":
        for name in ("fetch", "stage", "filings", "build"):
            steps[name](cycles)
        return 0 if check(cycles) else 1
    if args.step == "check":
        return 0 if check(cycles) else 1
    if args.step == "resolve":
        if not args.state:
            parser.error("resolve needs at least one --state (national runs are long)")
        resolve(cycles, args.state)
        return 0
    if args.step == "registries":
        fetch_registries()
        return 0
    if args.step == "clean":
        clean()
        return 0
    steps[args.step](cycles)
    return 0


if __name__ == "__main__":
    sys.exit(main())

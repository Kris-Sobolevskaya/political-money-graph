"""Group FEC donor records that describe the same person (probabilistic matching with Splink).

Input is the distinct donor records in the donor-to-committee edge files (name, city, state, ZIP5,
employer, occupation as filed). Output keeps every record and adds a cluster ID plus the match
probability that joined it to its cluster. Records below the threshold stay in their own cluster:
nothing is merged on a weak match.
"""

from pathlib import Path

import duckdb

TITLES = ("MR", "MRS", "MS", "MISS", "DR", "HON", "REV", "JR", "SR", "II", "III", "IV", "V")
DEFAULT_THRESHOLD = 0.99
MIN_RECORDS_TO_TRAIN = 100  # below this a state's records are left unmerged (one cluster each)

PREPARE_SQL = """
CREATE OR REPLACE TABLE donor_records AS
WITH records AS (
    SELECT name, city, state, zip5, employer, occupation, sum(amount) AS dollars
    FROM read_parquet('{edges}')
    WHERE subtype = 'contribution' {state_filter}
    GROUP BY ALL
),
parsed AS (
    SELECT *,
           trim(split_part(name, ',', 1)) AS last_name,
           list_filter(
               string_split(
                   regexp_replace(trim(substr(name, instr(name, ',') + 1)), '[.]', '', 'g'), ' '),
               lambda x: x <> '' AND NOT list_contains({titles}, x)) AS given
    FROM records
)
SELECT row_number() OVER (ORDER BY name, city, zip5, employer, occupation) AS record_id,
       name, city, state, zip5, employer, occupation, dollars,
       last_name, given[1] AS first_name,
       CASE WHEN len(given) > 1 THEN left(given[2], 1) END AS middle_initial,
       nullif(employer_norm, '') AS employer_norm
FROM (SELECT *, {employer_norm_sql} AS employer_norm FROM parsed)
WHERE last_name <> '' AND given[1] IS NOT NULL
"""


def prepare_records(con, edges_parquet, state=None):
    """Create the donor_records table: one row per distinct filed donor record, name parsed."""
    state_filter = f"AND state = '{state}'" if state else ""
    titles = "[" + ", ".join(f"'{t}'" for t in TITLES) + "]"
    employer_norm_sql = (
        "trim(regexp_replace(upper(coalesce(employer, '')), '[^A-Z0-9]+', ' ', 'g'))"
    )
    con.execute(
        PREPARE_SQL.format(
            edges=Path(edges_parquet).as_posix(),
            state_filter=state_filter,
            titles=titles,
            employer_norm_sql=employer_norm_sql,
        )
    )


def cluster(db_path, threshold=DEFAULT_THRESHOLD):
    """Run Splink on donor_records in the DuckDB file at db_path; returns table names.

    The model is trained without labels (random-sampling u values, expectation-maximization m
    values), so evaluate it against labeled pairs before trusting a threshold.
    """
    from splink import DuckDBAPI, Linker, SettingsCreator, block_on
    from splink import comparison_library as cl

    con = duckdb.connect(str(db_path))
    con.execute("SET threads = 1")  # random sampling is repeatable only on one thread
    settings = SettingsCreator(
        link_type="dedupe_only",
        unique_id_column_name="record_id",
        comparisons=[
            cl.JaroWinklerAtThresholds("first_name", [0.92, 0.8]),
            cl.ExactMatch("last_name"),
            cl.ExactMatch("middle_initial"),
            cl.ExactMatch("zip5"),
            cl.ExactMatch("city"),
            cl.ExactMatch("employer_norm"),
            cl.ExactMatch("occupation"),
        ],
        blocking_rules_to_generate_predictions=[
            block_on("last_name", "zip5"),
            block_on("last_name", "first_name", "state"),
        ],
        retain_intermediate_calculation_columns=False,
    )
    db_api = DuckDBAPI(con)
    records = db_api.table_to_splink_dataframe("donor_records", "donor_records")
    linker = Linker(records, settings)
    linker.training.estimate_probability_two_random_records_match(
        [block_on("first_name", "last_name", "zip5")], recall=0.7
    )
    linker.training.estimate_u_using_random_sampling(max_pairs=2_000_000, seed=1)
    linker.training.estimate_parameters_using_expectation_maximisation(
        block_on("last_name", "zip5")
    )
    linker.training.estimate_parameters_using_expectation_maximisation(
        block_on("first_name", "last_name", "state")
    )
    # A pass that does not block on last_name trains its m values.
    linker.training.estimate_parameters_using_expectation_maximisation(
        block_on("first_name", "zip5")
    )
    predictions = linker.inference.predict(threshold_match_probability=0.5)
    clusters = linker.clustering.cluster_pairwise_predictions_at_threshold(
        predictions, threshold_match_probability=threshold
    )
    return predictions.physical_name, clusters.physical_name


def resolve_state(edges_parquet, state, work_dir, out_path, threshold=DEFAULT_THRESHOLD):
    """Cluster one state's donor records and write record-to-cluster rows to out_path.

    Output columns: record_id, cluster_id, plus the filed fields. Run state by state; each run is
    independent. See docs/measurements.md for how the threshold was evaluated.
    """
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    db_path = work_dir / f"resolve_{state}.duckdb"
    db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    prepare_records(con, edges_parquet, state=state)
    n_records = con.execute("SELECT count(*) FROM donor_records").fetchone()[0]
    con.close()
    if n_records < MIN_RECORDS_TO_TRAIN:
        # Too few records to estimate model parameters (Splink divides by zero on one record).
        con = duckdb.connect(str(db_path))
        con.execute(
            "CREATE TABLE singletons AS SELECT *, record_id AS cluster_id FROM donor_records"
        )
        clusters = "singletons"
    else:
        _, clusters = cluster(db_path, threshold=threshold)
        con = duckdb.connect(str(db_path))
    con.execute(
        f"""COPY (SELECT record_id, cluster_id, name, city, state, zip5, employer, occupation,
                         dollars FROM {clusters})
            TO '{Path(out_path).as_posix()}' (FORMAT parquet)"""
    )
    con.close()
    db_path.unlink(missing_ok=True)
    return Path(out_path)

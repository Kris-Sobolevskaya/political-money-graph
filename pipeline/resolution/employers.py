"""Employer strings from FEC filings: normalization, classification, and company matching.

The raw string is always kept. A named employer is matched, in this order, by an alias row that
cites evidence, an exact normalized name in the SEC company list, then an exact normalized name
that belongs to exactly one entity in the GLEIF or IRS registry (two or more words only). There is
no fuzzy matching, so unmatched strings stay unmatched rather than guessed. Registry ids are kept
in their own columns next to the deciding tier. All sources are current snapshots, not as-of the
contribution date.
"""

import csv
import json
import re
from pathlib import Path

import duckdb
import httpx

SEC_URL = "https://www.sec.gov/files/company_tickers.json"
ALIASES_PATH = Path(__file__).with_name("employer_aliases.csv")

LEGAL_SUFFIXES = {
    "INC", "INCORPORATED", "LLC", "LLP", "LP", "LTD", "LIMITED", "CORP", "CORPORATION", "CO",
    "COMPANY", "PLLC", "PC", "PA", "NA", "PLC", "LLLP",
}  # fmt: skip

# Classes for strings that do not name an employer. Classification works on the normalized string.
PLACEHOLDERS = {
    "", "NA", "N A", "NONE", "NOT APPLICABLE", "NOT PROVIDED", "REQUESTED", "REFUSED", "UNKNOWN",
    "INFORMATION REQUESTED", "INFO REQUESTED", "INFORMATION REQUESTED PER BEST EFFORTS",
    "BEST EFFORTS", "PENDING",
}  # fmt: skip
NOT_EMPLOYED = {
    "NOT EMPLOYED", "NOTEMPLOYED", "UNEMPLOYED", "HOMEMAKER", "HOME MAKER", "STUDENT",
    "DISABLED", "UNEMPLOYED NOT EMPLOYED",
}  # fmt: skip
RETIRED = {"RETIRED", "RETIREE"}
SELF_EMPLOYED = {"SELF", "SELF EMPLOYED", "SELFEMPLOYED", "ENTREPRENEUR", "INDEPENDENT CONTRACTOR"}
# Government employers, by pattern on the normalized string. Unlisted agencies stay 'named'.
GOVERNMENT_PATTERN = (
    r"^(US|U S|UNITED STATES) (GOVERNMENT|GOVT|ARMY|NAVY|AIR FORCE|MARINE CORPS|SPACE FORCE|"
    r"COAST GUARD|DEPARTMENT OF|DEPT OF|POSTAL SERVICE|SENATE|HOUSE OF REPRESENTATIVES|CONGRESS|"
    r"SECRET SERVICE|FOREIGN SERVICE|OF AMERICA)"
    r"|^(STATE|CITY|COUNTY|TOWN|VILLAGE|COMMONWEALTH|TERRITORY) OF "
    r"|^(FEDERAL GOVERNMENT|FEDERAL AVIATION ADMINISTRATION|FEDERAL BUREAU OF INVESTIGATION|"
    r"FEDERAL RESERVE|FEDERAL COMMUNICATIONS COMMISSION|FEDERAL TRADE COMMISSION|"
    r"FEDERAL EMERGENCY MANAGEMENT AGENCY)"
    r"|^(DEPARTMENT|DEPT) OF (DEFENSE|STATE|JUSTICE|VETERANS AFFAIRS|HOMELAND SECURITY|"
    r"TRANSPORTATION|EDUCATION|ENERGY|AGRICULTURE|LABOR|TREASURY|COMMERCE|INTERIOR|"
    r"HEALTH AND HUMAN SERVICES)"
    r"|^(USPS|FAA|FBI|TSA|NASA|IRS|CDC|DOD|DOJ|HHS|VA|SSA|DHS|EPA|NOAA|USDA|USAF|USPTO|FEMA|"
    r"FDA|CIA|NSA|ARMY|NAVY|AIR FORCE)$"
    r"|SCHOOL DISTRICT$"
)
GOVERNMENT_EXCEPTIONS = ("CITY OF HOPE",)  # a cancer center, not a city
ALIAS_RELATIONS = ("same_company", "subsidiary")


def normalize(employer):
    """Upper-case, drop punctuation and trailing legal suffixes, collapse whitespace."""
    if employer is None:
        return ""
    text = employer.upper().replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9]+", " ", text).strip()
    tokens = text.split()
    if tokens[:1] == ["THE"]:
        tokens = tokens[1:]
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def is_government(normalized):
    return bool(re.search(GOVERNMENT_PATTERN, normalized)) and not normalized.startswith(
        GOVERNMENT_EXCEPTIONS
    )


def classify(normalized):
    """One of: placeholder, not_employed, retired, self_employed, government, named."""
    if normalized in PLACEHOLDERS:
        return "placeholder"
    if normalized in NOT_EMPLOYED:
        return "not_employed"
    if normalized in RETIRED:
        return "retired"
    if normalized in SELF_EMPLOYED:
        return "self_employed"
    if is_government(normalized):
        return "government"
    return "named"


def fetch_company_seed(user_agent, out_path):
    """Download the SEC company list (CIK, ticker, title). The SEC requires contact details."""
    response = httpx.get(SEC_URL, headers={"User-Agent": user_agent}, timeout=60)
    response.raise_for_status()
    Path(out_path).write_bytes(response.content)
    return Path(out_path)


def load_company_seed(path):
    """Rows of (cik, ticker, title, title_norm) from the SEC company list."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        (int(r["cik_str"]), r["ticker"], r["title"], normalize(_strip_state_tag(r["title"])))
        for r in data.values()
    ]


def _strip_state_tag(title):
    """Drop the SEC's trailing state-of-incorporation tag, e.g. 'NORTHROP GRUMMAN CORP /DE/'."""
    return re.sub(r"\s*/\s*[A-Za-z]{2,3}/?$|/$", "", title)


def load_aliases(path=ALIASES_PATH):
    """Alias rows (employer_norm, cik, relation, evidence) as {employer_norm: (cik, relation)}.

    Every row must cite its evidence, and the relation says whether the employer string is the
    filer itself (same_company) or a subsidiary or division of it (subsidiary).
    """
    with Path(path).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if not row["evidence"].strip():
            raise ValueError(f"alias {row['employer_norm']!r} has no evidence")
        if row["relation"] not in ALIAS_RELATIONS:
            raise ValueError(f"alias {row['employer_norm']!r}: bad relation {row['relation']!r}")
    return {row["employer_norm"]: (int(row["cik"]), row["relation"]) for row in rows}


def _sql_list(values):
    return ", ".join("'" + v.replace("'", "''") + "'" for v in sorted(values))


def normalize_sql(column):
    """SQL equivalent of normalize(), so large tables are processed inside DuckDB."""
    cleaned = f"upper(replace(coalesce({column}, ''), '&', ' AND '))"
    expr = f"trim(regexp_replace({cleaned}, '[^A-Z0-9]+', ' ', 'g'))"
    expr = f"regexp_replace({expr}, '^THE ', '')"
    suffixes = "|".join(sorted(LEGAL_SUFFIXES))
    for _ in range(4):
        expr = f"regexp_replace({expr}, ' ({suffixes})$', '')"
    return expr


def _registry_table(con, name, parquet):
    """Normalized registry names (two or more words) that belong to exactly one registry id."""
    if parquet is None:
        con.execute(f"CREATE TABLE {name} (n VARCHAR, id VARCHAR, vintage VARCHAR)")
        return
    con.execute(
        f"""CREATE TABLE {name} AS
            SELECT n, any_value(id) AS id, any_value(vintage) AS vintage
            FROM (SELECT {normalize_sql("name")} AS n, id, vintage
                  FROM read_parquet('{Path(parquet).as_posix()}'))
            WHERE len(string_split(n, ' ')) >= 2
            GROUP BY n HAVING count(DISTINCT id) = 1"""
    )


def build_employer_table(
    edges_parquet_glob, out_path, seed_rows=(), aliases=None, gleif_parquet=None, irs_parquet=None
):
    """Write one row per distinct employer string with class, dollars, and company match.

    Columns after the class: match_type (alias, exact_normalized, registry_gleif, registry_irs or
    none; the first tier that matches), cik and relation from the alias or SEC tier, and the
    registry ids (lei, ein) with their vintage whenever the name is unique in that registry.
    """
    aliases = load_aliases() if aliases is None else aliases
    con = duckdb.connect()
    con.execute("CREATE TABLE seed (cik BIGINT, ticker VARCHAR, title VARCHAR, title_norm VARCHAR)")
    if seed_rows:
        con.executemany("INSERT INTO seed VALUES (?,?,?,?)", list(seed_rows))
    con.execute("CREATE TABLE alias (employer_norm VARCHAR, cik BIGINT, relation VARCHAR)")
    if aliases:
        con.executemany(
            "INSERT INTO alias VALUES (?,?,?)", [(n, c, r) for n, (c, r) in aliases.items()]
        )
    _registry_table(con, "reg_gleif", gleif_parquet)
    _registry_table(con, "reg_irs", irs_parquet)
    con.execute(
        f"""CREATE TABLE employers AS
            SELECT employer_raw, {normalize_sql("employer_raw")} AS employer_norm,
                   dollars, n_records
            FROM (SELECT employer AS employer_raw, sum(amount) AS dollars, count(*) AS n_records
                  FROM read_parquet('{edges_parquet_glob}') WHERE subtype = 'contribution'
                  GROUP BY employer)"""
    )
    exceptions = " OR ".join(f"employer_norm LIKE '{e}%'" for e in GOVERNMENT_EXCEPTIONS)
    con.execute(
        f"""CREATE TABLE classed AS
            SELECT *, CASE WHEN employer_norm IN ({_sql_list(PLACEHOLDERS)}) THEN 'placeholder'
                           WHEN employer_norm IN ({_sql_list(NOT_EMPLOYED)}) THEN 'not_employed'
                           WHEN employer_norm IN ({_sql_list(RETIRED)}) THEN 'retired'
                           WHEN employer_norm IN ({_sql_list(SELF_EMPLOYED)}) THEN 'self_employed'
                           WHEN regexp_matches(employer_norm, '{GOVERNMENT_PATTERN}')
                                AND NOT ({exceptions}) THEN 'government'
                           ELSE 'named' END AS employer_class
            FROM employers"""
    )
    con.execute(
        """CREATE TABLE seed_unique AS
           SELECT title_norm, min(cik) AS cik, arg_min(title, cik) AS title
           FROM seed GROUP BY title_norm"""
    )
    con.execute(
        f"""COPY (
              SELECT c.employer_raw, c.employer_norm, c.employer_class, c.dollars, c.n_records,
                     CASE WHEN c.employer_class <> 'named' THEN 'none'
                          WHEN a.cik IS NOT NULL THEN 'alias'
                          WHEN s.cik IS NOT NULL THEN 'exact_normalized'
                          WHEN g.id IS NOT NULL THEN 'registry_gleif'
                          WHEN i.id IS NOT NULL THEN 'registry_irs'
                          ELSE 'none' END AS match_type,
                     CASE WHEN c.employer_class <> 'named' THEN NULL
                          ELSE coalesce(a.cik, s.cik) END AS cik,
                     CASE WHEN c.employer_class <> 'named' OR a.cik IS NOT NULL THEN NULL
                          ELSE s.title END AS company_title,
                     CASE WHEN c.employer_class <> 'named' THEN NULL
                          WHEN a.cik IS NOT NULL THEN a.relation
                          WHEN s.cik IS NOT NULL THEN 'same_company' END AS relation,
                     CASE WHEN c.employer_class = 'named' THEN g.id END AS lei,
                     CASE WHEN c.employer_class = 'named' THEN g.vintage END AS lei_vintage,
                     CASE WHEN c.employer_class = 'named' THEN i.id END AS ein,
                     CASE WHEN c.employer_class = 'named' THEN i.vintage END AS ein_vintage
              FROM classed c
              LEFT JOIN alias a ON a.employer_norm = c.employer_norm
              LEFT JOIN seed_unique s ON s.title_norm = c.employer_norm
              LEFT JOIN reg_gleif g ON g.n = c.employer_norm
              LEFT JOIN reg_irs i ON i.n = c.employer_norm
            ) TO '{Path(out_path).as_posix()}' (FORMAT parquet)"""
    )
    return Path(out_path)

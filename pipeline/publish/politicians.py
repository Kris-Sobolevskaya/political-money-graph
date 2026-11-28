"""Publish one JSON file per sitting member of Congress for the website (docs/published-data.md).

Inputs are the Parquet outputs of `build`. Outputs hold FEC summary totals, committee
contributions and outside spending only: no individual donor names or addresses
(DATA_NOTICE.md). Every amount carries the FEC field or rule it came from, so a reader can
check the arithmetic.
"""

import datetime
import json
from pathlib import Path

import duckdb

SCHEMA_VERSION = 2
TOP_N = 10
FEC = "https://www.fec.gov/data"

# Receipts in the FEC candidate summary (webl), split into the parts the site shows. `other` is
# what is left of TTL_RECEIPTS after these parts (offsets, interest, other loans) and is computed,
# never taken from a field.
RECEIPT_PARTS = [
    ("individuals", ["TTL_INDIV_CONTRIB"]),
    ("committees", ["OTHER_POL_CMTE_CONTRIB"]),
    ("party", ["POL_PTY_CONTRIB"]),
    ("candidate", ["CAND_CONTRIB", "CAND_LOANS"]),
    ("own_committees", ["TRANS_FROM_AUTH"]),
]

CHAMBER = {"sen": ("senate", "S"), "rep": ("house", "H")}

MEMBERS_SQL = """
SELECT bioguide, full_name, latest_term_type, latest_state, latest_district, latest_party
FROM read_parquet('{p}/legislator_crosswalk.parquet')
WHERE is_current
ORDER BY bioguide
"""

CAMPAIGNS_SQL = """
SELECT c.bioguide, c.cand_id, c.office, c.principal_committee_id, m.name AS committee_name,
       w.TTL_RECEIPTS, w.TTL_INDIV_CONTRIB, w.OTHER_POL_CMTE_CONTRIB, w.POL_PTY_CONTRIB,
       w.CAND_CONTRIB, w.CAND_LOANS, w.TRANS_FROM_AUTH, w.TTL_DISB, w.COH_COP, w.DEBTS_OWED_BY,
       w.CVG_END_DT
FROM read_parquet('{p}/core_politician_candidate.parquet') c
JOIN read_parquet('{p}/fec_webl_{cycle}.parquet') w ON w.CAND_ID = c.cand_id
LEFT JOIN read_parquet('{p}/core_committee.parquet') m ON m.committee_id = c.principal_committee_id
WHERE c.is_current AND c.cycle = {cycle}
"""

# Direct contributions (24K) from committees to a candidate, from the paying committee's records.
COMMITTEE_GIFTS_SQL = """
SELECT t.dst_candidate_id AS cand_id, t.src_committee_id AS committee_id, m.name,
       m.committee_type, m.connected_org_name, sum(t.amount)::DOUBLE AS amount,
       sum(t.n_transactions) AS n_transactions,
       min(t.first_event_date) AS first_date, max(t.last_event_date) AS last_date,
       min(t.available_at) AS first_available_at, max(t.available_at) AS last_available_at
FROM read_parquet('{p}/edges_committee_transfers_{cycle}.parquet') t
LEFT JOIN read_parquet('{p}/core_committee.parquet') m ON m.committee_id = t.src_committee_id
WHERE t.subtype = '24K' AND t.dst_candidate_id IS NOT NULL
GROUP BY ALL
"""

# Current (not superseded) independent expenditures; rows the build flagged 'unreconciled' are
# summed separately so the page can say how much was left out.
OUTSIDE_SQL = """
SELECT e.candidate_id AS cand_id, e.support_oppose, e.spender_committee_id AS committee_id,
       m.name, e.quality_flag, sum(e.amount)::DOUBLE AS amount, count(*) AS n_expenditures,
       min(e.available_at) AS first_available_at, max(e.available_at) AS last_available_at
FROM read_parquet('{p}/independent_expenditures_{cycle}.parquet') e
LEFT JOIN read_parquet('{p}/core_committee.parquet') m ON m.committee_id = e.spender_committee_id
WHERE e.superseded_by_file_num IS NULL AND e.support_oppose IN ('S', 'O')
GROUP BY ALL
"""


def _num(value):
    """FEC summary fields are staged as text; blanks count as zero dollars."""
    return round(float(value), 2) if value not in (None, "") else 0.0


def _date(value):
    """ISO date from a DuckDB date/timestamp or an FEC 'MM/DD/YYYY' text field."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return datetime.datetime.strptime(value, "%m/%d/%Y").date().isoformat()


def _connected_org(value):
    """The FEC connected-organization field as filed, or None for the filers' placeholders.

    In 2024, 835 linked committees wrote NONE and one wrote "."; both mean no organization.
    """
    text = (value or "").strip()
    if text.upper() == "NONE" or not any(ch.isalpha() for ch in text):
        return None
    return text


def _rows(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def _committee_url(committee_id, cycle):
    return f"{FEC}/committee/{committee_id}/?cycle={cycle}"


def _campaign(row, cycle):
    parts = []
    for key, fields in RECEIPT_PARTS:
        parts.append({"key": key, "amount": round(sum(_num(row[f]) for f in fields), 2),
                      "fec_fields": fields})
    receipts = _num(row["TTL_RECEIPTS"])
    other = round(receipts - sum(p["amount"] for p in parts), 2)
    parts.append({"key": "other", "amount": other, "fec_fields": [],
                  "rule": "TTL_RECEIPTS minus the parts above"})
    return {
        "candidate_id": row["cand_id"],
        "office": row["office"],
        "fec_url": f"{FEC}/candidate/{row['cand_id']}/?cycle={cycle}",
        "coverage_end_date": _date(row["CVG_END_DT"]),
        "principal_committee": {
            "id": row["principal_committee_id"],
            "name": row["committee_name"],
            "fec_url": _committee_url(row["principal_committee_id"], cycle),
        } if row["principal_committee_id"] else None,
        "totals": {
            "receipts": receipts,
            "disbursements": _num(row["TTL_DISB"]),
            "cash_on_hand_end": _num(row["COH_COP"]),
            "debts_owed": _num(row["DEBTS_OWED_BY"]),
        },
        "receipts_breakdown": parts,
        "breakdown_adds_up": other >= -1.0,
        "fec_reported_committee_and_party": round(
            _num(row["OTHER_POL_CMTE_CONTRIB"]) + _num(row["POL_PTY_CONTRIB"]), 2
        ),
    }


def _gift(row, cycle):
    return {
        "committee_id": row["committee_id"],
        "name": row["name"],
        "committee_type": row["committee_type"],
        "connected_organization": _connected_org(row["connected_org_name"]),
        "amount": round(row["amount"], 2),
        "n_transactions": int(row["n_transactions"]),
        "first_date": _date(row["first_date"]),
        "last_date": _date(row["last_date"]),
        "first_available_at": _date(row["first_available_at"]),
        "last_available_at": _date(row["last_available_at"]),
        "fec_url": _committee_url(row["committee_id"], cycle),
    }


def _spender(row, cycle):
    return {
        "committee_id": row["committee_id"],
        "name": row["name"],
        "amount": round(row["amount"], 2),
        "n_expenditures": int(row["n_expenditures"]),
        "first_available_at": _date(row["first_available_at"]),
        "last_available_at": _date(row["last_available_at"]),
        "fec_url": _committee_url(row["committee_id"], cycle),
    }


def _group(rows):
    out = {}
    for row in rows:
        out.setdefault(row["cand_id"], []).append(row)
    return out


def _committee_section(gifts, fec_reported, cycle):
    gifts = sorted(gifts, key=lambda g: (-g["amount"], g["committee_id"]))
    itemized = round(sum(g["amount"] for g in gifts), 2)
    return {
        "itemized_total": itemized,
        "fec_reported_total": fec_reported,
        "n_committees": len(gifts),
        "top": [_gift(g, cycle) for g in gifts[:TOP_N]],
    }


def _outside_section(rows, cycle):
    ok = [r for r in rows if r["quality_flag"] == "ok"]
    section = {
        "excluded_unreconciled_total": round(
            sum(r["amount"] for r in rows if r["quality_flag"] != "ok"), 2
        ),
    }
    for side, code in (("support", "S"), ("oppose", "O")):
        spenders = sorted(
            (r for r in ok if r["support_oppose"] == code),
            key=lambda r: (-r["amount"], r["committee_id"]),
        )
        section[f"{side}_total"] = round(sum(r["amount"] for r in spenders), 2)
        section[f"{side}_n_committees"] = len(spenders)
        section[f"top_{side}"] = [_spender(r, cycle) for r in spenders[:TOP_N]]
    return section


def build(parquet_dir, cycle, unresolved=()):
    """Return (politicians, meta) for every sitting member, without writing anything.

    `unresolved` is the (bioguide, name, reason) list from core.build, carried into meta.
    """
    p = Path(parquet_dir).as_posix()
    con = duckdb.connect()
    members = _rows(con, MEMBERS_SQL.format(p=p))
    campaigns = {}
    for row in _rows(con, CAMPAIGNS_SQL.format(p=p, cycle=cycle)):
        campaigns.setdefault(row["bioguide"], []).append(row)
    gifts = _group(_rows(con, COMMITTEE_GIFTS_SQL.format(p=p, cycle=cycle)))
    outside = _group(_rows(con, OUTSIDE_SQL.format(p=p, cycle=cycle)))
    filings_through = con.execute(
        f"SELECT max(receipt_date) FROM read_parquet('{p}/filings_{cycle}.parquet')"
    ).fetchone()[0]

    politicians = []
    for m in members:
        chamber, office = CHAMBER[m["latest_term_type"]]
        own = sorted(campaigns.get(m["bioguide"], []),
                     key=lambda r: (r["office"] != office, -_num(r["TTL_RECEIPTS"])))
        main = own[0] if own and own[0]["office"] == office else None
        record = {
            "schema_version": SCHEMA_VERSION,
            "bioguide": m["bioguide"],
            "name": m["full_name"],
            "chamber": chamber,
            "state": m["latest_state"],
            "district": m["latest_district"] if chamber == "house" else None,
            "party": m["latest_party"],
            "cycle": cycle,
            "campaign": None,
            "committee_contributions": None,
            "outside_spending": None,
            "other_campaigns": [
                {"candidate_id": r["cand_id"], "office": r["office"],
                 "receipts": _num(r["TTL_RECEIPTS"]),
                 "fec_url": f"{FEC}/candidate/{r['cand_id']}/?cycle={cycle}"}
                for r in own if r is not main
            ],
        }
        if main:
            campaign = _campaign(main, cycle)
            record["campaign"] = campaign
            record["committee_contributions"] = _committee_section(
                gifts.get(main["cand_id"], []),
                campaign.pop("fec_reported_committee_and_party"), cycle,
            )
            record["outside_spending"] = _outside_section(outside.get(main["cand_id"], []), cycle)
        politicians.append(record)

    # Output is deterministic (no build timestamp), so an unchanged rebuild changes no file.
    meta = {
        "schema_version": SCHEMA_VERSION,
        "cycle": cycle,
        "filings_received_through": _date(filings_through),
        "n_members": len(politicians),
        "n_with_campaign": sum(1 for r in politicians if r["campaign"]),
        "unresolved_members": [
            {"bioguide": b, "name": n, "reason": reason} for b, n, reason in unresolved
        ],
        "top_n": TOP_N,
        "sources": [
            {"name": "FEC bulk data", "url": "https://www.fec.gov/data/browse-data/?tab=bulk-data"},
            {"name": "congress-legislators",
             "url": "https://github.com/unitedstates/congress-legislators"},
        ],
    }
    return politicians, meta


def _index_entry(r):
    return {
        "bioguide": r["bioguide"], "name": r["name"], "chamber": r["chamber"],
        "state": r["state"], "district": r["district"], "party": r["party"],
        "receipts": r["campaign"]["totals"]["receipts"] if r["campaign"] else None,
    }


def write(parquet_dir, cycle, out_dir, unresolved=()):
    """Write <out>/<cycle>/politicians/<bioguide>.json, index.json and meta.json.

    Returns (politicians, meta) so the committee files can be built from the same records.
    """
    politicians, meta = build(parquet_dir, cycle, unresolved)
    base = Path(out_dir) / str(cycle)
    (base / "politicians").mkdir(parents=True, exist_ok=True)
    for r in politicians:
        _dump(base / "politicians" / f"{r['bioguide']}.json", r)
    _dump(base / "index.json", [_index_entry(r) for r in politicians])
    _dump(base / "meta.json", meta)
    return politicians, meta


def _dump(path, value):
    # newline="\n" keeps the bytes identical on Windows and Linux.
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                    newline="\n")

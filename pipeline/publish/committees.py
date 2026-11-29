"""Publish one JSON overview per committee linked to a sitting member (docs/published-data.md).

A committee is included when, in the cycle, it gave directly (24K) to a sitting member's main
campaign or reported outside spending (independent expenditures) for or against one. The files
are the PAC pages and the links of the network view: a member file names its committees, and a
committee file names every sitting member it gave to or spent on.

What a committee is comes from its own FEC registration (type, designation, organization type,
connected organization) and, when its sponsor is a tax-exempt organization, from the IRS
exempt-organization file (501(c) subsection and category code). No individual donors are named
(DATA_NOTICE.md).
"""

from pathlib import Path

import duckdb

from pipeline.publish.politicians import (
    SCHEMA_VERSION,
    TOP_N,
    _committee_url,
    _connected_org,
    _date,
    _dump,
    _num,
    _rows,
)
from pipeline.resolution.employers import normalize_sql

# FEC code descriptions, as the FEC words them:
# fec.gov/campaign-finance-data/committee-type-code-descriptions/ and the committee master file
# description (fec.gov/campaign-finance-data/committee-master-file-description/).
COMMITTEE_TYPES = {
    "C": "Communication cost",
    "D": "Delegate committee",
    "E": "Electioneering communication",
    "H": "House",
    "I": "Independent expenditor (person or group)",
    "N": "PAC - nonqualified",
    "O": "Independent expenditure-only (Super PACs)",
    "P": "Presidential",
    "Q": "PAC - qualified",
    "S": "Senate",
    "U": "Single-candidate independent expenditure",
    "V": "PAC with non-contribution account - nonqualified",
    "W": "PAC with non-contribution account - qualified",
    "X": "Party - nonqualified",
    "Y": "Party - qualified",
    "Z": "National party nonfederal account",
}
DESIGNATIONS = {
    "A": "Authorized by a candidate",
    "B": "Lobbyist/Registrant PAC",
    "D": "Leadership PAC",
    "J": "Joint fundraiser",
    "P": "Principal campaign committee of a candidate",
    "U": "Unauthorized",
}
ORGANIZATION_TYPES = {
    "C": "Corporation",
    "L": "Labor organization",
    "M": "Membership organization",
    "T": "Trade association",
    "V": "Cooperative",
    "W": "Corporation without capital stock",
}

# 501(c) paragraphs, as IRS Publication 557 titles them. A code not listed keeps its number only.
SUBSECTIONS = {
    "01": "Corporation organized under an Act of Congress",
    "02": "Title-holding corporation",
    "03": "Religious, educational, charitable, scientific or literary organization",
    "04": "Civic league or social welfare organization",
    "05": "Labor, agricultural or horticultural organization",
    "06": "Business league, chamber of commerce or real estate board",
    "07": "Social or recreational club",
    "08": "Fraternal beneficiary society",
    "10": "Domestic fraternal society",
    "12": "Benevolent life insurance association, mutual ditch or irrigation company, "
          "or mutual or cooperative telephone company",
    "13": "Cemetery company",
    "19": "Veterans' organization",
}
# NTEE (National Taxonomy of Exempt Entities) major groups: the code's first letter. The IRS
# assigns the code; the organization does not choose it.
NTEE_MAJOR_GROUPS = {
    "A": "Arts, Culture and Humanities",
    "B": "Education",
    "C": "Environment",
    "D": "Animal-Related",
    "E": "Health Care",
    "F": "Mental Health and Crisis Intervention",
    "G": "Diseases, Disorders and Medical Disciplines",
    "H": "Medical Research",
    "I": "Crime and Legal-Related",
    "J": "Employment",
    "K": "Food, Agriculture and Nutrition",
    "L": "Housing and Shelter",
    "M": "Public Safety, Disaster Preparedness and Relief",
    "N": "Recreation and Sports",
    "O": "Youth Development",
    "P": "Human Services",
    "Q": "International, Foreign Affairs and National Security",
    "R": "Civil Rights, Social Action and Advocacy",
    "S": "Community Improvement and Capacity Building",
    "T": "Philanthropy, Voluntarism and Grantmaking Foundations",
    "U": "Science and Technology",
    "V": "Social Science",
    "W": "Public and Societal Benefit",
    "X": "Religion-Related",
    "Y": "Mutual and Membership Benefit",
    "Z": "Unknown",
}
# A 501(c)(9) record is an employee benefit plan that carries its employer's name, never the
# sponsor itself (for example a corporation's benefit trust), so it is not matched.
EMPLOYEE_BENEFIT_PLAN = "09"
# FEC organization type of a for-profit corporation: a same-name exempt record may be a different
# entity, so the match is labelled possible.
CORPORATION = "C"
IRS_SOURCE_URL = (
    "https://www.irs.gov/charities-non-profits/exempt-organizations-business-master-file-extract-eo-bmf"
)

# Receipts in the FEC PAC and party summary (webk), split like the member page. `other` is
# TTL_RECEIPTS minus these parts (loans, refunds, nonfederal transfers) and is computed.
RECEIPT_PARTS = [
    ("individuals", ["INDV_CONTRIB"]),
    ("other_committees", ["OTHER_POL_CMTE_CONTRIB"]),
    ("affiliated_committees", ["TRANS_FROM_AFF"]),
]

COMMITTEE_SQL = """
SELECT m.committee_id, m.name, m.committee_type, m.designation, m.org_type,
       m.connected_org_name,
       w.TTL_RECEIPTS, w.INDV_CONTRIB, w.OTHER_POL_CMTE_CONTRIB, w.TRANS_FROM_AFF, w.TTL_DISB,
       w.CONTRIB_TO_OTHER_CMTE, w.IND_EXP, w.COH_COP, w.DEBTS_OWED_BY, w.CVG_END_DT
FROM read_parquet('{p}/core_committee.parquet') m
LEFT JOIN read_parquet('{p}/fec_webk_{cycle}.parquet') w ON w.CMTE_ID = m.committee_id
"""

GIFTS_SQL = """
SELECT src_committee_id AS committee_id, dst_candidate_id AS cand_id,
       sum(amount)::DOUBLE AS amount, sum(n_transactions) AS n_transactions,
       min(first_event_date) AS first_date, max(last_event_date) AS last_date,
       min(available_at) AS first_available_at, max(available_at) AS last_available_at
FROM read_parquet('{p}/edges_committee_transfers_{cycle}.parquet')
WHERE subtype = '24K' AND dst_candidate_id IS NOT NULL
GROUP BY ALL
"""

# Committees that paid this committee: 24K contributions and 24G transfers to an affiliate.
FUNDERS_SQL = """
SELECT t.dst_committee_id AS committee_id, t.src_committee_id AS funder_id, m.name,
       t.subtype, sum(t.amount)::DOUBLE AS amount, sum(t.n_transactions) AS n_transactions,
       min(t.available_at) AS first_available_at, max(t.available_at) AS last_available_at
FROM read_parquet('{p}/edges_committee_transfers_{cycle}.parquet') t
LEFT JOIN read_parquet('{p}/core_committee.parquet') m ON m.committee_id = t.src_committee_id
WHERE t.dst_committee_id IS NOT NULL
GROUP BY ALL
"""

OUTSIDE_SQL = """
SELECT spender_committee_id AS committee_id, candidate_id AS cand_id, support_oppose,
       quality_flag, sum(amount)::DOUBLE AS amount, count(*) AS n_expenditures,
       min(available_at) AS first_available_at, max(available_at) AS last_available_at
FROM read_parquet('{p}/independent_expenditures_{cycle}.parquet')
WHERE superseded_by_file_num IS NULL AND support_oppose IN ('S', 'O')
GROUP BY ALL
"""

# A sponsor is matched to the IRS file when its normalized name (the employer rules) has two or
# more words and belongs to exactly one EIN. Ambiguous names stay unmatched.
IRS_SQL = """
WITH irs AS (
  SELECT {irs_n} AS n, id AS ein, name, subsection, ntee_code, vintage
  FROM read_parquet('{p}/registry_irs.parquet')),
sponsor AS (
  SELECT committee_id, {org_n} AS n FROM read_parquet('{p}/core_committee.parquet'))
SELECT s.committee_id, any_value(i.ein) AS ein, any_value(i.name) AS name,
       any_value(i.subsection) AS subsection, any_value(i.ntee_code) AS ntee_code,
       any_value(i.vintage) AS vintage
FROM sponsor s JOIN irs i USING (n)
WHERE len(string_split(s.n, ' ')) >= 2
GROUP BY s.committee_id
HAVING count(DISTINCT i.ein) = 1
"""


def _irs_record(row, org_type):
    """The sponsor's IRS exempt-organization record, or None when there is no usable match."""
    if row is None or row["subsection"] == EMPLOYEE_BENEFIT_PLAN:
        return None
    code, ntee = row["subsection"], row["ntee_code"]
    return {
        "ein": row["ein"],
        "name": row["name"],
        "match": "possible_match" if org_type == CORPORATION else "exact_name",
        "subsection": {"code": f"501(c)({int(code)})" if code and code.isdigit() else code,
                       "label": SUBSECTIONS.get(code)},
        "ntee": {"code": ntee, "major_group": ntee[0],
                 "major_group_label": NTEE_MAJOR_GROUPS.get(ntee[0])} if ntee else None,
        "vintage": row["vintage"],
        "source_url": IRS_SOURCE_URL,
    }


def _who(row, irs_row=None):
    """What the committee says it is, in the FEC's own codes and words."""
    def coded(code, labels):
        return {"code": code, "label": labels.get(code)} if code else None

    return {
        "committee_type": coded(row["committee_type"], COMMITTEE_TYPES),
        "designation": coded(row["designation"], DESIGNATIONS),
        "organization_type": coded(row["org_type"], ORGANIZATION_TYPES),
        "connected_organization": _connected_org(row["connected_org_name"]),
        "irs_exempt_organization": _irs_record(irs_row, row["org_type"]),
    }


def _finances(row):
    if row["TTL_RECEIPTS"] is None:
        return None
    parts = [{"key": key, "amount": round(sum(_num(row[f]) for f in fields), 2),
              "fec_fields": fields} for key, fields in RECEIPT_PARTS]
    receipts = _num(row["TTL_RECEIPTS"])
    other = round(receipts - sum(p["amount"] for p in parts), 2)
    parts.append({"key": "other", "amount": other, "fec_fields": [],
                  "rule": "TTL_RECEIPTS minus the parts above"})
    return {
        "coverage_end_date": _date(row["CVG_END_DT"]),
        "receipts": receipts,
        "receipts_breakdown": parts,
        "breakdown_adds_up": other >= -1.0,
        "disbursements": _num(row["TTL_DISB"]),
        "contributions_to_candidates_and_committees": _num(row["CONTRIB_TO_OTHER_CMTE"]),
        "independent_expenditures": _num(row["IND_EXP"]),
        "cash_on_hand_end": _num(row["COH_COP"]),
        "debts_owed": _num(row["DEBTS_OWED_BY"]),
    }


def _member_link(member, row, count_key):
    # Name, chamber, state and party come from index.json by bioguide, not repeated per link.
    return {
        "bioguide": member["bioguide"],
        "amount": round(row["amount"], 2),
        count_key: int(row[count_key]),
        **({"first_date": _date(row["first_date"]), "last_date": _date(row["last_date"])}
           if "first_date" in row else {}),
        "first_available_at": _date(row["first_available_at"]),
        "last_available_at": _date(row["last_available_at"]),
    }


def _by_amount(items, key="bioguide"):
    return sorted(items, key=lambda x: (-x["amount"], x[key]))


def build(parquet_dir, cycle, politicians):
    """Return (committees, index) for the committees linked to the given member records.

    `politicians` is the list from politicians.build; only each member's main campaign counts,
    the same campaign the member page shows.
    """
    p = Path(parquet_dir).as_posix()
    con = duckdb.connect()
    members = {r["campaign"]["candidate_id"]: r for r in politicians if r["campaign"]}

    gave, spent, unreconciled = {}, {}, {}
    for row in _rows(con, GIFTS_SQL.format(p=p, cycle=cycle)):
        if row["cand_id"] in members:
            link = _member_link(members[row["cand_id"]], row, "n_transactions")
            gave.setdefault(row["committee_id"], []).append(link)
    for row in _rows(con, OUTSIDE_SQL.format(p=p, cycle=cycle)):
        if row["cand_id"] not in members:
            continue
        cid = row["committee_id"]
        if row["quality_flag"] != "ok":
            unreconciled[cid] = round(unreconciled.get(cid, 0.0) + row["amount"], 2)
            continue
        side = "support" if row["support_oppose"] == "S" else "oppose"
        link = _member_link(members[row["cand_id"]], row, "n_expenditures")
        spent.setdefault(cid, {"support": [], "oppose": []})[side].append(link)

    included = set(gave) | set(spent) | set(unreconciled)
    funders = {}
    for row in _rows(con, FUNDERS_SQL.format(p=p, cycle=cycle)):
        if row["committee_id"] in included:
            funders.setdefault(row["committee_id"], []).append(row)
    info = {r["committee_id"]: r for r in _rows(con, COMMITTEE_SQL.format(p=p, cycle=cycle))
            if r["committee_id"] in included}
    irs = {r["committee_id"]: r for r in _rows(con, IRS_SQL.format(
        p=p, irs_n=normalize_sql("name"), org_n=normalize_sql("connected_org_name")))}

    committees = []
    for cid in sorted(included):
        row = info[cid]
        gifts = _by_amount(gave.get(cid, []))
        sides = spent.get(cid, {"support": [], "oppose": []})
        paid_by = sorted(funders.get(cid, []), key=lambda r: (-r["amount"], r["funder_id"]))
        committees.append({
            "schema_version": SCHEMA_VERSION,
            "committee_id": cid,
            "name": row["name"],
            "cycle": cycle,
            "fec_url": _committee_url(cid, cycle),
            "registration": _who(row, irs.get(cid)),
            "finances": _finances(row),
            "funded_by_committees": {
                "total": round(sum(r["amount"] for r in paid_by), 2),
                "n_committees": len({r["funder_id"] for r in paid_by}),
                "top": [{"committee_id": r["funder_id"], "name": r["name"],
                         "kind": "contribution" if r["subtype"] == "24K"
                         else "transfer_from_affiliate",
                         "amount": round(r["amount"], 2),
                         "n_transactions": int(r["n_transactions"]),
                         "first_available_at": _date(r["first_available_at"]),
                         "last_available_at": _date(r["last_available_at"]),
                         "fec_url": _committee_url(r["funder_id"], cycle)}
                        for r in paid_by[:TOP_N]],
            },
            "gave_to_members": {
                "total": round(sum(g["amount"] for g in gifts), 2),
                "n_members": len(gifts),
                "members": gifts,
            },
            "outside_spending_on_members": {
                "excluded_unreconciled_total": unreconciled.get(cid, 0.0),
                **{f"{side}_total": round(sum(x["amount"] for x in sides[side]), 2)
                   for side in ("support", "oppose")},
                "support": _by_amount(sides["support"]),
                "oppose": _by_amount(sides["oppose"]),
            },
        })

    index = [{
        "committee_id": c["committee_id"],
        "name": c["name"],
        "committee_type": (c["registration"]["committee_type"] or {}).get("label"),
        "connected_organization": c["registration"]["connected_organization"],
        "gave_to_members_total": c["gave_to_members"]["total"],
        "n_members_funded": c["gave_to_members"]["n_members"],
        "outside_spending_total": round(
            c["outside_spending_on_members"]["support_total"]
            + c["outside_spending_on_members"]["oppose_total"], 2),
    } for c in committees]
    return committees, index


def write(parquet_dir, cycle, out_dir, politicians):
    """Write <out>/<cycle>/committees/<committee_id>.json and committees/index.json."""
    committees, index = build(parquet_dir, cycle, politicians)
    base = Path(out_dir) / str(cycle) / "committees"
    base.mkdir(parents=True, exist_ok=True)
    for c in committees:
        _dump(base / f"{c['committee_id']}.json", c)
    _dump(base / "index.json", index)
    return len(committees)

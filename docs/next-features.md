# Next features: policy issues, data agents, network view

Design note, 2026-11-28.

## Decisions (2026-11-28)

- Funders' goals are made as visible as the sources allow, and the site links a funder's policy interests to how the member it funded later voted on related bills, as captioned context ("Shown for context. It does not show cause."). The first version's rule in docs/ui-spec.md section 7 (no money next to votes) holds until the vote data and its review rules exist.
- No hosted AI model. Data agents are backend maintenance jobs that run with the pipeline. Where a task needs a language model, it uses an open-weight model run locally. Coding agents working on the repo follow AGENTS.md.
- PAC overviews and the data behind the network view are built (section 3), and PAC pages carry the sponsor's IRS exempt-organization type and category where the sponsor is tax-exempt (2026-11-29). Lobbying data is not loaded yet (section 1, "Data needed").

Items below that are not marked built are designs. It extends PLAN.md sections 19 (donors to companies) and 20 (statements and votes) and the `/explore` page in section 10, rather than replacing them. Items marked "needs approval" add a data source or a long job and wait for the owner's go-ahead (AGENTS.md).

## 1. Linking policy issues to funding

### What a reader gets

A member page gains a "Policy areas" section, and each policy area gets its own page (`/issue/[code]`). For one area, for example energy, the reader sees:

- organizations that reported lobbying on it, with their reported lobbying spend;
- money from those organizations' political action committees (PACs) to members, from the FEC filings;
- bills in that area the member sponsored or cosponsored, and later their votes.

Each piece keeps its own source link and is never added to the others, following PLAN.md section 19's rule that PAC money, employee giving and lobbying spend stay separate.

### How the link is made

The chain is: policy area → organizations that lobbied on it (Senate lobbying disclosures, LD-2 filings) → the PAC connected to that organization (the FEC committee file's connected-organization field, already loaded) → that PAC's gifts to members (24K transfers, already loaded).

- Policy areas come from the lobbying filings' own general issue codes (for example "ENG: Energy/Nuclear"). Bills use Congress.gov's own policy area. Both are assigned by the filer or by Congress, not by this project, so the site does not invent an industry or issue label. OpenSecrets uses its own industry codes; this is the main difference in how the data is handled.
- Lobbying client to PAC matching is a name match. It follows the match rules in AGENTS.md: exact or reviewed alias only, "possible match" label otherwise, and the top clients by spend reviewed by hand.
- One organization often lobbies on many issues, so its PAC money appears under each of them. Per-issue figures overlap and are never summed across issues. The page says so.

### Wording

"PACs connected to organizations that reported lobbying on Energy/Nuclear gave $N to this member in 2023–24." Never "the energy industry gave", and never next to a vote with an implied judgement. Standing caption: "Shown for context. It does not show cause."

### Time

Lobbying filings are quarterly. Each figure carries the filing period and the date filed, like the FEC figures.

### Data needed (needs approval)

| Source | Why | Size and cost |
|---|---|---|
| Senate lobbying disclosure API (lda.gov), 2023–2024 LD-2 filings | Issue codes, clients, spend | Not measured. Free; 120 requests a minute with a key. Measure one quarter first |
| congress-legislators committee membership file | Which members sit on which committees | Small; same source already used for members |
| Congress.gov API, bills of the 118th Congress | Bill policy areas, sponsors | Not measured. Free key from api.data.gov |
| House and Senate roll-call votes | Votes, later step | Not measured |

### Funders' goals

What each funder says it is and wants, from its own filings, shown on its PAC page:

| Layer | Source | State |
|---|---|---|
| What it registered as: committee type, designation (for example leadership PAC, lobbyist PAC), organization type (corporation, labor organization, trade association and so on), connected organization | FEC committee master file | Built |
| What its sponsor lobbies on: issue codes, bills named, spend per quarter | Senate lobbying disclosures | Needs access (see below) |
| A nonprofit sponsor's 501(c) type and category (NTEE code) | IRS exempt-organization file, already downloaded | Built 2026-11-29 (docs/published-data.md) |
| A nonprofit sponsor's stated mission | IRS Form 990 filings | New source; needs approval |

The site quotes these in the funder's own or the government's words and adds no description of its own.

### Access problem found on 2026-11-28

The lobbying disclosure API (lda.senate.gov and lda.gov) answered a plain script request with "Access Denied" from its content network (HTTP 403), before any data. The API documentation says a free key raises the limit; registering for one, or confirming the API's terms for automated access, is the next step. Not tried: sending a browser-like client name, which would sidestep the site's choice.

### Open questions

1. Is the lobbying issue code the right policy lens for the first version, or should bills' policy areas lead?

## 2. Data agents

AI agents that make the data and its interpretation better over time. The rules are in AGENTS.md ("Data agents"): agents propose through pull requests or review files, cite evidence, record their model and version, and are measured against a hand-labelled set before use. Each agent gets a spec in `agents/<name>.md`.

| Agent | Job | Output | Reviewed by |
|---|---|---|---|
| Source scout | Find public sources that would fill a known gap (for example a newer filing type or a state portal) and check their licence, terms, update schedule and join keys | A draft source contract (`pipeline/contracts/*.yaml`) and a note in a pull request | Owner |
| Match proposer | Propose employer-to-company and lobbying-client-to-PAC matches with evidence (registry IDs, filing links) | Rows in `review/matches.csv` | Two reviewers |
| Check investigator | When `make check` fails or a figure drifts from the FEC total, trace the cause and explain it | A report in the pull request; a proposed fix or a new test | Owner |
| Statement proposer | Propose campaign statements and topic tags from candidates' own pages (PLAN.md section 20) | Rows in `data/promises/`, with archived copies | Two reviewers |
| Neutrality auditor | Check templates, copy and layouts for party-specific wording, loaded terms or uneven coverage | Findings in the pull request | Owner |
| Methodology writer | Draft plain-language explanations of new rules and their limits for `/methodology` | Doc changes in a pull request | Owner |

The "more nuanced" interpretation comes from reviewed records with evidence: better matches, more sources, explained gaps and reviewed statement links. It does not come from generated sentences on member pages, which stay template-driven (AGENTS.md).

### How they run

As backend jobs next to the pipeline (`pipeline.run <agent>`), on demand at first and on the monthly refresh later (docs/RUNBOOK.md). Most need no language model: the check investigator, the match proposer's registry lookups and the neutrality auditor's word and coverage checks are rules and queries. Where a language model is needed (statement proposals, methodology drafts), it is an open-weight model run locally (PLAN.md section 20). No hosted model and no API key. Every record stores what proposed it.

### Rollout

1. Write `agents/` specs and the `review/` file formats. No data needed.
2. Check investigator first: it works on data already built.
3. Match proposer next, with a 300-row labelled set (PLAN.md section 19, step 2).
4. Source scout and statement proposer after the lobbying data exists.

### Open questions

2. Who besides the owner can be a second reviewer?
3. Which local model and hardware, once a task needs one.

## 3. Network view

PLAN.md already plans `/explore` and a connection graph (section 10). A first version can use only data already built for 2024, with no new download.

### What it shows

Start from one member. Around them: the committees that gave directly (24K transfers) and the groups that spent outside money for or against them. Click a committee to see the other members it gave to. Members are linked only through shared funders, with the amounts on the links.

### Rules

- Starts small (about 15 nodes), grows on click. Link width is the amount; node shape and a text label show the type, so colour is never the only signal.
- A table view of the same links, which is the default for screen readers and on phones.
- No party colours. Party is shown as a text label like everywhere else. Layout is computed from the money links only.
- Each link opens its filing.

### Build

- Built: the publish step writes a committee file for every committee linked to a sitting member (`published/2024/committees/`, docs/published-data.md). Member files hold a member's top committees; committee files hold every member a committee gave to or spent on, with both dates and source links. These two file kinds are the network's links, so no separate network file is needed.
- To build in `web/`: the view itself, with Cytoscape.js (approved 2026-11-28).

### Open questions

4. Include outside-spending groups in the first version, or direct committee gifts only?

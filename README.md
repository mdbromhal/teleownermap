# Teleownermap: Mapping Telecom Providers to the Companies That Own Them

Teleownermap traces who owns U.S. telecom providers from public records (FCC license and ownership filings, the FCC Robocall Mitigation Database, GLEIF and NANPA numbering data). It links records that may be the same company with their evidence (never merging them), walks ownership chains, and reports how much of each provider's ownership the records leave unknown. Licensed under the GNU AGPL v3 (see [`LICENSE`](LICENSE)).

## Quick start

Needs Python 3.11+, curl, 8 GB of RAM (4 GB with `--low-memory`) and about 20 GB of disk. [`SETUP.md`](SETUP.md) walks through every step for non-technical users, including Windows.

```
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

# Load the data (FCC and GLEIF download themselves; RMD and NANPA files are
# downloaded by hand into data/snapshots/, see SETUP.md step 5)
python -m teleownermap.ingest fcc
python -m teleownermap.ingest gleif
python -m teleownermap.ingest rmd
python -m teleownermap.ingest nanp            # into its own file, data/nanp_staging.duckdb

# Find "possibly same" records across sources (suggestions, never merges)
python -m teleownermap.matching run
python -m teleownermap.matching.nanp run

# Look things up
python -m teleownermap.api find northstar wireless
python -m teleownermap.api ownership frn:0023917453 2026-10-25
python -m teleownermap.matching.nanp lookup "(907) 200-1234"   # who holds this number block
```

Reports in `results/` are rebuilt with the commands in SETUP.md step 8.

**Web app:** `pip install -e ".[web]"`, then `python webapp/app.py` and open the link it prints (local only, read-only; SETUP.md step 7).

To confirm or reject "possibly same" matches, start it with `python webapp/app.py --reviews`: each candidate on an entity's page gets Confirm, Reject and Unsure buttons. A confirmed match counts in the documented view, a rejected one is left out of the unverified view, and Unsure puts it back to unreviewed. Decisions are only added, never changed (the newest wins), and aren't encrypted, so keep personal details out of notes. With `--reviews` the database is opened read-write, so nothing else can use it meanwhile, and reports rerun afterwards include your decisions. From the terminal: `python -m teleownermap.review confirm|reject|unsure MATCH_ID [--note TEXT]`, `list`, and `export audit.csv` for the audit trail.

**Docker** (instead of installing Python): `mkdir -p data secrets docker-results`, then `docker compose run --rm setup` once (downloads and loads everything; takes hours), then `docker compose up` and open the link it prints. See SETUP.md step 10.

## Usage

Search the local database from Python. The database is opened read-only, so searching never changes it.

```python
from teleownermap import api

con = api.open_db()  # data/teleownermap.duckdb, read-only

# Companies, governments and other non-person parties by name...
for hit in api.find_entity(con, "northstar wireless"):
    print(hit)

# ...or by FRN, LEI or Robocall Mitigation Database number
api.find_entity(con, "0023917453")
api.find_entity(con, "RMD0001410")

# People by name (word order doesn't matter); each hit shows state/country and a few roles
for hit in api.find_person(con, "john muleta"):
    print(hit)

# Everything the data says about one entity: names, IDs, licenses held, ownership and
# control statements with their source records, and "possibly same" match candidates
print(api.describe(con, "frn:0023917453"))

# Who owns and controls it on a date, in all three views side by side: documented,
# + unverified matches, + Form 602 named upstream parties (modeled, 0 up to stated share)
own = api.ownership(con, "frn:0023917453", "2026-10-25")
print(own)
own.views["documented"].owners  # each with a (lower, upper) probability range
```

The same searches work from the terminal:

```
python -m teleownermap.api find northstar wireless
python -m teleownermap.api find 0023917453
python -m teleownermap.api person john muleta
python -m teleownermap.api describe frn:0023917453
python -m teleownermap.api ownership frn:0023917453 2026-10-25
```

How search works:

- A hit must contain every word you type. Names are cleaned the way entity matching cleans them (romanized, uppercased, punctuation removed), so "AT&T mobility" finds "AT&T Mobility LLC". Exact matches come first, then the closest names. There is no typo tolerance.
- Every result says what it is: an FRN holder, an RMD provider, a GLEIF company, or a party named only in a filing record. Parties named only in filings get one entity per filing, so results with the same name are grouped into one hit listing all their IDs. That grouping only means they share a name. They are not linked or merged.
- "Possibly same" candidates are match suggestions, never merges. Each one is labeled unverified, confirmed or rejected by you.
- Contact details are never shown. Results include state and country only, and no hash values.

See `ASSUMPTIONS.md` for every modeling choice and `docs/decisions.md` for the reasons.

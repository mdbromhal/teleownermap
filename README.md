# Teleownermap: Mapping Telecom Providers to the Companies That Own Them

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

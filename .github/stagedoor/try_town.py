"""Reads one town without publishing anything:  python3 try_town.py new-york [house]   Pages are kept in STAGEDOOR_CACHE for the next try."""

import json
import sys

import refresh as r
from towns import SOURCES, TOWNS
from validate import validate_town

town, only = sys.argv[1], sys.argv[2:]
r.CACHE.mkdir(parents=True, exist_ok=True)
sources = [s for s in SOURCES[town] if not only or s.id in only]
city = dict(id=town, updated=None, shows=[])
shows, _ = r.collect(city, sources, {})
city = dict(city, **TOWNS[town], updated=r.TODAY.isoformat(), shows=shows)
city["theatres"] = r.theatres(city)
validate_town(city, set())
for s in shows:
    print(s["first"], s["last"], s["genre"].ljust(8), s["title"][:60], "|", s["theatre"], "|", s["tickets"])
print(len(shows), "runs, valid. Refused:", sorted(r.REFUSED))
if not only:
    print(json.dumps(city["theatres"], ensure_ascii=False)[:600])

"""Validate the public StageDoor data contract before publishing."""

import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from towns import HOSTS, LEGACY, PAGES, TICKETS, TOWNS, summary

SITES = set(
    """www.piccoloteatro.org www.elfo.org www.teatromanzoni.it
teatrofrancoparenti.it teatronazionale.it www.teatroarcimboldi.it www.teatrocarcano.com
www.teatroallascala.org ilsistina.it teatrobrancaccio.it www.ambrajovinelli.org
www.teatrodiroma.net""".split()
)
SHOPS = set(
    """ticketshop.piccoloteatro.org ticket.elfo.org www.ticketone.it ticketing.teatrofrancoparenti.it
www.clappit.com teatroarcimboldi.eventim-inhouse.it ilsistina.18tickets.it teatro-brancaccio.eventim-inhouse.de
teatroambrajovinelli.vivaticket.it teatrodiroma.vivaticket.it www.vivaticket.com www.teatromanzoni.it
www.teatrocarcano.com www.teatroallascala.org""".split()
)


def require(valid, message):
    if not valid:
        raise ValueError(message)


def address(url, allowed):
    u = urlsplit(url)
    require(
        u.scheme == "https" and u.netloc in allowed and not re.search(r"[\s\\<>]", url), "untrusted address"
    )
    require(
        len(url) < 1500
        and all(
            k in {"event", "lang", "productId", "production", "sd", "ed"} and re.fullmatch(r"[0-9]+|it|en", v)
            for k, v in parse_qsl(u.query, keep_blank_values=True)
        ),
        "unexpected query",
    )
    return u


def exact(url, forms):
    """An address of a town in houses/: each of its hosts has one exact form."""
    require(len(url) < 1500 and re.fullmatch(forms.get(urlsplit(url).netloc, "-"), url), "unexpected address " + url[:200])


def validate(data):
    require(set(data) == {"format", "updated", "towns"} and data["format"] == 1, "wrong format")
    ids = [t["id"] for t in data["towns"]]
    require(ids[: len(LEGACY)] == list(LEGACY) and len(set(ids)) == len(ids), "missing or repeated town")
    seen = set()
    for city in data["towns"]:
        validate_town(city, seen)
        print(city["name"], len(city["shows"]), "runs,", city["updated"])
    require(data["updated"] == summary(data["towns"]), "the top date is not that of the two first towns")


def validate_town(city, seen):
    known = TOWNS.get(city["id"])
    require(known is not None, "unknown town")
    require(set(city) == set(known) | {"id", "updated", "theatres", "shows"}, "unexpected town fields")
    require(all(city[k] == v for k, v in known.items()), "town differs from towns.py")
    date.fromisoformat(city["updated"])
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", city["updated"]), "invalid date")
    venues = {v["id"] for v in city["theatres"]}
    require(len(venues) == len(city["theatres"]), "repeated venue")
    for v in city["theatres"]:
        require(set(v) - {"town"} == {"id", "name", "latitude", "longitude", "site"}, "unexpected venue fields")
        require("town" not in v or re.fullmatch(r"[^<>\n]{2,60}", v["town"]), "invalid town of a venue")
        require(
            abs(v["latitude"] - city["latitude"]) < 1 and abs(v["longitude"] - city["longitude"]) < 1.3,
            "venue is far from its town",
        )
        require(urlsplit(v["site"]).scheme == "https" and urlsplit(v["site"]).netloc in SITES | HOSTS, "unknown site")
    require(0 < len(city["shows"]) <= 900, "unexpected size")
    for s in city["shows"]:
        validate_show(s, venues, seen, city["id"])


def validate_show(s, venues, seen, town):
    require(
        set(s) - {"page"} == {"id", "theatre", "first", "last", "title", "genre", "tickets"},
        "unexpected fields",
    )
    require(
        s["theatre"] in venues
        and s["genre"] in {"musical", "play", "dance", "opera", "concert", "other"},
        "invalid venue or genre",
    )
    require(
        s["id"] not in seen and re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", s["id"]),
        "duplicate or invalid id",
    )
    seen.add(s["id"])
    require(
        1 < len(s["title"]) <= 200
        and s["title"] == " ".join(s["title"].split())
        and not re.search(r"[<>]", s["title"]),
        "invalid title",
    )
    require(date.fromisoformat(s["first"]) <= date.fromisoformat(s["last"]), "reversed dates")
    if town not in LEGACY:
        if "page" in s:
            exact(s["page"], PAGES[town])
        exact(s["tickets"], TICKETS[town])
        require(not re.search(r"/(search|ricerca|affiliate|partner)/", s["tickets"]), "general ticket URL")
        return
    if s.get("page"):
        address(s["page"], SITES)
    u = address(s["tickets"], SHOPS)
    params = dict(parse_qsl(u.query))
    if "eventim-inhouse" in u.netloc:
        require(params.get("production", "").isdigit(), "missing production")
    if u.netloc in (
        "ticket.elfo.org",
        "ticketshop.piccoloteatro.org",
        "ticketing.teatrofrancoparenti.it",
    ):
        require(params.get("productId", "").isdigit(), "missing product")
    if u.netloc == "www.teatromanzoni.it":
        require(params.get("event", "").isdigit(), "missing event")
    if u.netloc == "www.teatrocarcano.com":
        require(u.path.startswith("/eventi/") and u.fragment == "table", "missing date picker")
    if u.netloc == "www.teatroallascala.org":
        require(u.path.startswith("/it/stagione/"), "missing production")
    require(
        len(u.path.strip("/")) > 4 and not re.search(r"/(search|ricerca|affiliate|partner)/", u.path),
        "general ticket URL",
    )


def late(data, days, today):
    """The towns whose last good check is more than `days` old. Their programmes stay published; the run only ends in red."""
    there = {t["id"] for t in data["towns"]}
    return [t["id"] for t in data["towns"] if (today - date.fromisoformat(t["updated"])).days > days] + [t for t in TOWNS if t not in there]


if __name__ == "__main__":
    programme = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    validate(programme)
    if len(sys.argv) > 2 and (towns := late(programme, int(sys.argv[2]), date.today())):
        sys.exit(f"::error::Not checked for more than {sys.argv[2]} days: {', '.join(towns)}")

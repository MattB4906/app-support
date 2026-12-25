"""Validate the public StageDoor data contract before publishing."""
from datetime import date
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, parse_qsl

SITES = set("""www.piccoloteatro.org www.elfo.org www.teatromanzoni.it
teatrofrancoparenti.it teatronazionale.it www.teatroarcimboldi.it www.teatrocarcano.com
www.teatroallascala.org ilsistina.it teatrobrancaccio.it www.ambrajovinelli.org
www.teatrodiroma.net""".split())
SHOPS = set("""ticketshop.piccoloteatro.org ticket.elfo.org www.ticketone.it ticketing.teatrofrancoparenti.it
www.clappit.com teatroarcimboldi.eventim-inhouse.it ilsistina.18tickets.it teatro-brancaccio.eventim-inhouse.de
teatroambrajovinelli.vivaticket.it teatrodiroma.vivaticket.it www.vivaticket.com www.teatromanzoni.it
www.teatrocarcano.com www.teatroallascala.org""".split())


def require(valid, message):
    if not valid:
        raise ValueError(message)


def address(url, allowed):
    u = urlsplit(url)
    require(u.scheme == "https" and u.netloc in allowed and not re.search(r"[\s\\<>]", url), "untrusted address")
    require(len(url) < 1500 and all(k in {"event", "lang", "productId", "production", "sd", "ed"}
            and re.fullmatch(r"[0-9]+|it|en", v) for k, v in parse_qsl(u.query, keep_blank_values=True)), "unexpected query")
    return u


def validate(data):
    require(set(data) == {"format", "updated", "towns"} and data["format"] == 1, "wrong format")
    date.fromisoformat(data["updated"])
    require([t["id"] for t in data["towns"]] == ["milano", "roma"], "missing city")
    seen = set()
    for city in data["towns"]:
        venues = {v["id"] for v in city["theatres"]}
        require(city["country"] == "IT" and city["zone"] == "Europe/Rome", "wrong region")
        for v in city["theatres"]:
            address(v["site"], SITES)
        require(0 < len(city["shows"]) <= 900, "unexpected size")
        for s in city["shows"]:
            require(set(s) - {"page"} == {"id", "theatre", "first", "last", "title", "genre", "tickets"}, "unexpected fields")
            require(s["theatre"] in venues and s["genre"] in {"musical","play","dance","opera","concert","other"}, "invalid venue or genre")
            require(s["id"] not in seen and re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", s["id"]), "duplicate or invalid id")
            seen.add(s["id"])
            require(1 < len(s["title"]) <= 200 and s["title"] == " ".join(s["title"].split()) and not re.search(r"[<>]", s["title"]), "invalid title")
            require(date.fromisoformat(s["first"]) <= date.fromisoformat(s["last"]), "reversed dates")
            if s.get("page"):
                address(s["page"], SITES)
            u = address(s["tickets"], SHOPS)
            require(len(u.path.strip("/")) > 4 and not re.search(r"/(search|ricerca|affiliate|partner)/",u.path), "general ticket URL")
        print(city["name"], len(city["shows"]), "runs")


if __name__ == "__main__":
    validate(json.loads(Path(sys.argv[1]).read_text()))

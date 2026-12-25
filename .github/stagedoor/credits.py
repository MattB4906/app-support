"""Writes the towns, theatres and sources into the support page. Run it after adding a house or a town."""

import json
from html import escape
from pathlib import Path

from towns import LEGACY, NOTES, SOURCES, TOWNS

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "stagedoor/index.html"
START, END = "<!-- towns -->", "<!-- /towns -->"


def block(towns, notes):
    cards = []
    for town in towns:
        sites = {}
        for house in town["theatres"]:
            sites.setdefault(house["site"], []).append(house["name"])
        names = ", ".join(f'<a href="{escape(site)}">{escape(", ".join(houses))}</a>' for site, houses in sites.items())
        cards.append(f"<h3>{escape(town['name'])}</h3><p>{names}</p>")
    extra = "".join(f"<p>{note}</p>" for note in notes)
    return START + "".join(cards) + extra + END


def covered(programme):
    """The two first towns as in the file, then every house of the modules, also those with nothing on just now."""
    first = [t for t in programme["towns"] if t["id"] in LEGACY]
    return first + [dict(TOWNS[town], theatres=[v for s in sources for v in s.venues]) for town, sources in SOURCES.items()]


def render(page, programme):
    before, rest = page.split(START)
    return before + block(covered(programme), NOTES) + rest.split(END)[1]


if __name__ == "__main__":
    PAGE.write_text(render(PAGE.read_text("utf-8"), json.loads((ROOT / "stagedoor/shows.json").read_text("utf-8"))), "utf-8")
    print(2 + len(SOURCES), "towns")

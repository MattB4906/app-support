"""The towns StageDoor covers and the addresses it may publish, gathered from the modules in houses/. Needs no installed package."""

from houses import ALL

# The first two stand first in the file: version 1.1 (5) knows only these and reads one date for both.
LEGACY = ("milano", "roma")

TOWNS = {
    "milano": dict(name="Milano", country="IT", zone="Europe/Rome", latitude=45.464, longitude=9.19, radius=25),
    "roma": dict(name="Roma", country="IT", zone="Europe/Rome", latitude=41.9, longitude=12.496, radius=25),
    **{m.ID: m.TOWN for m in ALL},
}
SOURCES = {m.ID: m.SOURCES for m in ALL}
# For each town one exact form of address per host: the houses' own pages, and the pages that sell one show.
PAGES = {m.ID: m.PAGES for m in ALL}
TICKETS = {m.ID: m.TICKETS for m in ALL}
HOSTS = {host for m in ALL for host in m.PAGES}
# Seconds between two requests where that is more than robots.txt says.
DELAYS = {host: seconds for m in ALL for host, seconds in m.DELAYS.items()}
# Words a source asks for beside its name, as HTML for the support page.
NOTES = [note for m in ALL for note in m.NOTES]


def summary(towns):
    """Version 1.1 (5) shows the top date for Milan and Rome, so it is the older of these two."""
    return min(t["updated"] for t in towns if t["id"] in LEGACY)

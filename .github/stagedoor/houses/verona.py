"""Verona: Teatro Nuovo with its public feed, the opera foundation's two houses and Teatro Ristori."""

import json
import re
from datetime import datetime, timedelta
from html import unescape
from urllib.parse import urljoin, urlsplit

from .tools import Source, key, links, show, text, venue

ID = "verona"
TOWN = dict(name="Verona", country="IT", zone="Europe/Rome", latitude=45.4384, longitude=10.9916, radius=20)

NUOVO = "https://www.teatrostabileverona.it"
ARENA = "https://www.arena.it"
RISTORI = "https://www.teatroristori.org"

PAGES = {
    "www.teatrostabileverona.it": r"https://www\.teatrostabileverona\.it(/event/[a-z0-9-]+(/20\d\d-\d\d-\d\d(/\d)?)?)?/?",
    "www.arena.it": r"https://www\.arena\.it(/(teatro-filarmonico-verona(/20\d\d)?|arena-opera-festival)/[a-z0-9-]+)?/?",
    "www.teatroristori.org": r"https://www\.teatroristori\.org(/evento/[a-z0-9_-]+)?/?",
}
TICKETS = {
    "www.boxofficelive.it": r"https://www\.boxofficelive\.it/index\.cfm/(it/eventi/teatro|en/events/theater)/[A-Za-z0-9-]+/",
    "www.boxol.it": r"https://www\.boxol\.it/next/(it|en)/[Bb]oxoffice[Ll]ive/(events|select-seat)/\d+/[a-z0-9-]+",
    "www.arena.it": r"https://www\.arena\.it/(teatro-filarmonico-verona(/20\d\d)?|arena-opera-festival)/(?!spettacoli)[a-z0-9-]+/",
    "teatroristori.vivaticket.it": r"https://teatroristori\.vivaticket\.it/it/event/(?!abbonament)[a-z0-9-]+/\d+",
    "www.ticketone.it": r"https://www\.ticketone\.it/event/[a-z0-9-]+-\d+/",
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/[a-z0-9-]+/\d+",
}
DELAYS = {}
NOTES = []

# Talks and children's titles that the feed does not mark as such, and evenings put off.
LEFT_OUT = re.compile(r"\b(pimpa|sirenetta . la voce|franco berrino|osvaldo poli|rinviat[oa])\b", re.I)
TALK = re.compile(r"\bconferenza\b(?! stampa)", re.I)


def each(entries, read):
    """One damaged entry must not lose the rest of the house."""
    for entry in entries:
        try:
            yield read(entry)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError) as error:
            print("verona: entry skipped,", type(error).__name__, error)


def evenings(begins, ends):
    """The first and last day of an entry. An evening may end after midnight."""
    begins, ends = datetime.fromisoformat(begins), datetime.fromisoformat(ends)
    return [begins.date(), max(begins, ends - timedelta(hours=6)).date()]


def shop(page, base, selector):
    """The first link of a buy button that belongs to one show."""
    found = [url.split("?")[0] for url in links(page, base, selector)] if page else []
    found = [url.rstrip("/") + "/" if "//www.ticketone.it/" in url else url for url in found]
    return next((url for url in found if re.fullmatch(TICKETS.get(urlsplit(url).netloc, "-"), url)), None)


def nuovo_genre(title, words, seasons, tickets):
    if re.search(r"\b(balletto|dance)\b", title, re.I):
        return "dance"
    if re.search(r"\bmusical\b", title + " " + tickets.replace("-", " "), re.I):
        return "musical"
    # The season of drama, and what the house itself calls a comedy.
    if "Il grande teatro" in seasons or re.search(r"\bcommedia\b", words, re.I):
        return "play"
    # One tribute calls itself "not a mere concert".
    return "concert" if re.search(r"(?<!semplice )\b(concert[oi]|live tour)\b", title + " " + words, re.I) else "other"


def nuovo(reader, today):
    runs, number, last = {}, 1, 1
    while number <= min(last, 6):
        feed = reader.json(f"{NUOVO}/wp-json/tribe/events/v1/events?per_page=50&page={number}&start_date={today}")
        if not feed:
            # Half a feed would cut runs short.
            return
        last, number = feed["total_pages"], number + 1
        # Two performances may stand under two addresses with the same title.
        for event in feed["events"]:
            runs.setdefault(key(unescape(event.get("title") or "")), []).append(event)

    def one(events):
        event = events[0]
        title, url = unescape(event["title"]), event["url"]
        words = unescape(re.sub(r"<[^>]*>", " ", event["description"])).split("AVVERTENZA")[0]
        if LEFT_OUT.search(title) or TALK.search(words) or not re.fullmatch(PAGES["www.teatrostabileverona.it"], url):
            return None
        page = reader.page(url)
        tickets = shop(page, url, ".ts-event-cta a[href]")
        # The feed leaves the place out of some entries; then the show's part of the page must name it.
        place = (event["venue"] or {}).get("venue") if isinstance(event["venue"], dict) else text(page and page.select_one(".tribe-events-pg-template .tribe_events"))
        if not tickets or "teatro nuovo" not in (place or "").lower():
            return None
        days = [day for e in events for day in evenings(e["start_date"], e["end_date"])]
        seasons = [c["name"] for c in event["categories"]]
        return show(title, "teatro-nuovo-verona", days, nuovo_genre(title, words, seasons, tickets), tickets, url)

    yield from each(runs.values(), one)


def opera(theatre, *indexes):
    """Both houses of the opera foundation have the same pages."""

    def read(reader, today):
        def one(card):
            link = card.select_one("h2 a[href]")
            url = link and urljoin(ARENA, link["href"])
            if not url or not re.fullmatch(TICKETS["www.arena.it"], url):
                return None
            # Every performance has its own buy button on the show's page, so that page is the ticket address.
            own = reader.page(url)
            days, sale = [], False
            for row in own.select(".listing-data-show article.ctn-data") if own else []:
                moment = row.select_one("time[datetime]")
                day = moment and datetime.fromisoformat(moment["datetime"]).date()
                if day and day >= today and not re.search(r"\b(annullat|cancellat|rinviat)[oa]\b", text(row), re.I):
                    days.append(day)
                    sale = sale or bool(row.select_one("a[href*='//shop.arena.it/']"))
            if not sale:
                return None
            # Both seasons follow the calendar year, and a title may return the next year under the same address.
            days = [day for day in days if day.year == min(days).year]
            genre = {"Opera": "opera", "Balletto": "dance", "Concerto": "concert"}.get(text(card.select_one(".tag")), "other")
            return show(text(link), theatre, days, genre, url, url)

        for index in indexes:
            page = reader.page(ARENA + index)
            yield from each(page.select("section.ctn-text") if page else [], one)

    return read


SEASONS = {
    "prosa": "play",
    "jazz": "concert",
    "jazz-club": "concert",
    "ristori-baroque": "concert",
    "serate-dautore": "other",
    "cene-spettacolo": "other",
}


def ristori(reader, today):
    for season, genre in SEASONS.items():
        index = reader.page(f"{RISTORI}/stagione/{season}/")
        cards = {a["href"]: text(a.parent) for a in index.select("a.wpem-event-action-url[href*='/evento/']")} if index else {}

        def one(card):
            url, words = card
            if TALK.search(words) or not re.fullmatch(PAGES["www.teatroristori.org"], url):
                return None
            page = reader.page(url)
            scripts = page.select('script[type="application/ld+json"]') if page else []
            # The page has other data blocks too; only the one of the event must be sound.
            blocks = (json.loads(s.string) for s in scripts if '"Event"' in (s.string or ""))
            event = next((d for d in blocks if isinstance(d, dict) and d.get("@type") == "Event"), None)
            if not event or event.get("eventStatus") != "EventScheduled":
                return None
            title = text(page.h1)
            kind = "dance" if re.search(r"\bdance\b", title, re.I) else genre
            tickets = shop(page, url, "a.BottoneScarica[href]")
            return show(title, "teatro-ristori-verona", evenings(event["startDate"], event["endDate"]), kind, tickets, url)

        yield from each(cards.items(), one)


SOURCES = [
    Source("teatro-nuovo-verona", [venue("teatro-nuovo-verona", "Teatro Nuovo", 45.442251, 10.998775, NUOVO)], nuovo),
    Source(
        "teatro-filarmonico-verona",
        [venue("teatro-filarmonico-verona", "Teatro Filarmonico", 45.438437, 10.990314, ARENA)],
        opera("teatro-filarmonico-verona", "/teatro-filarmonico-verona/spettacoli/", "/teatro-filarmonico-verona/spettacoli-prossima-stagione/"),
    ),
    Source("arena-di-verona", [venue("arena-di-verona", "Arena di Verona", 45.438889, 10.994444, ARENA)], opera("arena-di-verona", "/arena-opera-festival/spettacoli/")),
    # The place is that of the house's Italian Wikipedia article.
    Source("teatro-ristori-verona", [venue("teatro-ristori-verona", "Teatro Ristori", 45.437831, 10.98675, RISTORI)], ristori),
]

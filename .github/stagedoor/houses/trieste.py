"""Trieste: the opera house, Teatro Lirico Giuseppe Verdi. The Politeama Rossetti refuses GitHub's servers (403, 25 December 2026) and is left out."""

import re
from datetime import date

from .tools import Source, show, text, venue

ID = "trieste"
TOWN = dict(name="Trieste", country="IT", zone="Europe/Rome", latitude=45.6495, longitude=13.7768, radius=20)

VERDI = "https://www.teatroverdi-trieste.com"

PAGES = {
    "www.teatroverdi-trieste.com": r"https://www\.teatroverdi-trieste\.com(/it/spettacoli/[a-z0-9-]+)?/?",
}
TICKETS = {
    "www.teatroverdi-trieste.com": r"https://www\.teatroverdi-trieste\.com/it/spettacoli/[a-z0-9-]+/",
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/[a-z0-9-]+/\d+",
}
DELAYS = {}
NOTES = []

LEFT_OUT = re.compile(r"\bgalà|\b(fiaba|bambini|famiglie|scuole)\b", re.I)


def dates(read, words):
    """No days for an impossible date: one misprint must not lose the whole house."""
    try:
        return read(words)
    except (ValueError, TypeError):
        return []


ITALIAN = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


def evenings(words):
    """"30, 31 gennaio, 2, 3 febbraio 2027" or "Giovedì 28 gennaio 2027 ore 20.00": every day, once its month and year are known."""
    days, numbers, waiting = [], [], []
    for word in re.findall(r"\d+|[^\W\d]+", re.sub(r"\bore\s*\d+[.:]\d+(\s*e\s*\d+[.:]\d+)*", " ", words.lower())):
        if word in ITALIAN:
            waiting += [(ITALIAN.index(word) + 1, int(n)) for n in numbers]
            numbers = []
        elif re.fullmatch(r"20\d\d", word):
            year, later = int(word), 12
            for m, d in reversed(waiting):
                year -= m > later
                later = m
                days.append(date(year, m, d))
            waiting = []
        elif word.isdigit():
            numbers.append(word)
    return [] if waiting or numbers else days


def verdi(reader, today):
    # Only the calendar leads to the current productions: old ones stay online under similar addresses.
    index = reader.page(VERDI + "/it/calendario-spettacoli/")
    for card in index.select("li") if index else []:
        link = card.select_one(".spettacolo-list-title a[href]")
        days = dates(evenings, text(card.select_one(".spettacolo-list-date")))
        if not link or not days or max(days) < today or LEFT_OUT.search(text(link)) or "rinviat" in text(link).lower():
            continue
        url = link["href"]
        page = reader.page(url) if re.fullmatch(TICKETS["www.teatroverdi-trieste.com"], url) else None
        buttons = [a["href"].split("?")[0] if "/ticket/" in a["href"] else a["href"] for a in page.select(".cta-button a[href]")] if page else []
        # The box office mostly has one address for each evening; then the show's own page with all of them is the ticket page.
        tickets = next((b for b in buttons if re.fullmatch(TICKETS["www.vivaticket.com"], b)), url if any("pcode=" in b for b in buttons) else None)
        if not tickets:
            continue
        season = text(card.select_one(".spettacolo-list-stagione")).lower()
        kinds = {g for word, g in (("lirica", "opera"), ("ballett", "dance"), ("danza", "dance"), ("sinfonica", "concert"), ("concerti", "concert")) if word in season}
        yield show(text(link), "teatro-verdi-trieste", days, kinds.pop() if len(kinds) == 1 else "other", tickets, url)


SOURCES = [
    Source("verdi", [venue("teatro-verdi-trieste", "Teatro Lirico Giuseppe Verdi", 45.650705, 13.768756, VERDI)], verdi),
]

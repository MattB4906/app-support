"""Trieste: the Politeama Rossetti, home of the Teatro Stabile del Friuli Venezia Giulia, and the opera house, Teatro Lirico Giuseppe Verdi."""

import re
from collections import Counter
from datetime import date

from .tools import Source, links, month, show, text, venue

ID = "trieste"
TOWN = dict(name="Trieste", country="IT", zone="Europe/Rome", latitude=45.6495, longitude=13.7768, radius=20)

ROSSETTI = "https://www.ilrossetti.it"
VERDI = "https://www.teatroverdi-trieste.com"

PAGES = {
    "www.ilrossetti.it": r"https://www\.ilrossetti\.it(/it/spettacoli/[a-z0-9-]+)?/?",
    "www.teatroverdi-trieste.com": r"https://www\.teatroverdi-trieste\.com(/it/spettacoli/[a-z0-9-]+)?/?",
}
TICKETS = {
    "ilrossetti.vivaticket.it": r"https://ilrossetti\.vivaticket\.it/it/event/[a-z0-9-]+/\d+",
    "www.teatroverdi-trieste.com": r"https://www\.teatroverdi-trieste\.com/it/spettacoli/[a-z0-9-]+/",
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/[a-z0-9-]+/\d+",
}
DELAYS = {}
NOTES = []

# Everything else in the list plays elsewhere: a circus tent, the park of Miramare, the opera house.
HALLS = {"Sala Assicurazioni Generali": "politeama-rossetti", "Sala Bartoli": "politeama-rossetti-sala-bartoli"}
# "Scena contemporanea" and "Teatro brillante" hold plays, concerts and stand-up alike, so they stay "other".
LABELS = {"PROSA": "play", "MUSICAL": "musical", "CONCERTI & MUSICA": "concert"}
DANCE = re.compile(r"\b(ballet|balletto|danza|tango|schiaccianoci|lago dei cigni)\b", re.I)
LEFT_OUT = re.compile(r"\bgalà|\b(fiaba|bambini|famiglie|scuole)\b", re.I)


def dates(read, words):
    """No days for an impossible date: one misprint must not lose the whole house."""
    try:
        return read(words)
    except (ValueError, TypeError):
        return []


def run(words):
    """"20 Gen 2027", "21 - 24 Gen 2027", "22/1 - 7/2 2027" or "30/12/2026 - 3/1/2027" as first and last day."""
    found = re.fullmatch(r"(\d+)(?: - (\d+))? ([A-Za-z]{3}) (20\d\d)", words)
    if found:
        first, last, name, year = found.groups()
        return [date(int(year), month(name, "it"), int(d)) for d in (first, last or first)]
    found = re.fullmatch(r"(\d+)/(\d+)(?:/(20\d\d))? - (\d+)/(\d+)[ /](20\d\d)", words)
    if not found:
        return []
    a, b, begun, c, d, year = (int(n or 0) for n in found.groups())
    return [date(begun or year - (b > d), b, a), date(year, d, c)]


def written(title, page):
    """The list has many titles in capitals; the text about the show often has the usual form."""
    form = r"\b" + r"\W+".join(re.findall(r"\w+", title)) + r"\b"
    forms = Counter(f[0].upper() + f[1:] for f in re.findall(form, text(page), re.I) if not f.isupper() and not f.islower())
    return forms.most_common(1)[0][0] if forms else title


def rossetti(reader, today):
    # The season changes in August; its successor is in the menu as soon as it is announced.
    year = today.year - (today.month < 8)
    seasons = [f"{ROSSETTI}/it/stagione/il-cartellone-{year}-{(year + 1) % 100}"]
    home = reader.page(ROSSETTI + "/")
    seasons += [u for u in links(home, ROSSETTI, "a[href*='/stagione/il-cartellone-']") if u.startswith(ROSSETTI + "/") and u not in seasons] if home else []
    seen = set()
    for season in seasons:
        index = reader.page(season)
        for card in index.select(".single-show") if index else []:
            link = card.select_one(".single-show__title a[href]")
            sale = card.select_one("a.btn--vivaticket[href*='/event/']")
            hall = HALLS.get(text(card.select_one(".single-show__place")))
            days = dates(run, text(card.select_one(".single-show__date")))
            if not (link and sale and hall and days) or days[0] > days[1] or days[1] < today:
                continue
            title, url, tickets = text(link), ROSSETTI + link["href"], sale["href"].split("?")[0]
            label = text(card.select_one(".single-show__category"))
            if url in seen or label.startswith("EVENTI") or LEFT_OUT.search(title):
                continue
            # One address of another form would hold back the whole town in validate.py.
            if not (re.fullmatch(PAGES["www.ilrossetti.it"], url) and re.fullmatch(TICKETS["ilrossetti.vivaticket.it"], tickets)):
                continue
            seen.add(url)
            # A postponed show stays only when the list already has the new day.
            moved = re.search(r"\s*-\s*ATTENZIONE.*\bRINVIATO(?: ALL?'?\s*(\d+))?.*", title)
            if moved:
                if moved[1] != str(days[0].day):
                    continue
                title = title[: moved.start()]
            elif "rinviat" in title.lower():
                continue
            if title.isupper():
                title = written(title, reader.page(url))
            genre = LABELS.get(label) or ("dance" if label.startswith("DANZA") and DANCE.search(title) else "other")
            # Under "Musical" stand also a singer's evening and a show on skates.
            if genre == "musical":
                genre = "concert" if re.search(r"\blive\b", title, re.I) else "other" if re.search(r"\bon ice\b", title, re.I) else genre
            yield show(title, hall, days, genre, tickets, url)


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
    Source(
        "rossetti",
        [
            venue("politeama-rossetti", "Politeama Rossetti", 45.65238, 13.78459, ROSSETTI),
            venue("politeama-rossetti-sala-bartoli", "Politeama Rossetti – Sala Bartoli", 45.65238, 13.78459, ROSSETTI),
        ],
        rossetti,
    ),
    Source("verdi", [venue("teatro-verdi-trieste", "Teatro Lirico Giuseppe Verdi", 45.650705, 13.768756, VERDI)], verdi),
]

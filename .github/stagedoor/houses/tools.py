"""What the town modules share. Nothing here needs an installed package: pages arrive already parsed."""

import re
import unicodedata
from collections import namedtuple
from datetime import date, datetime
from html import unescape
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

# id, venues as in shows.json, read(reader, today) -> dicts from show(). reader.page(url) is a BeautifulSoup page or None,
# reader.json(url) a parsed public feed or None.
Source = namedtuple("Source", "id venues read")

# Entries that are no performance for an evening out, or are off. Matched against the title.
NOT_A_SHOW = re.compile(
    r"\b(annullat[oa]|cancell?ed|postponed|abgesagt|verschoben|cancelad[oa]|sold ?out|esaurito|ausverkauft|agotad[oa]|"
    r"visita guidata|visite guidate|(backstage|guided) tour|führung|visita guiada|workshop|masterclass|conferenza|gala)\b",
    re.I,
)
MONTHS = {
    "it": "gen feb mar apr mag giu lug ago set ott nov dic",
    "en": "jan feb mar apr may jun jul aug sep oct nov dec",
    "es": "ene feb mar abr may jun jul ago sep oct nov dic",
    "de": "jan feb mär apr mai jun jul aug sep okt nov dez",
}


def text(node):
    return " ".join(node.get_text(" ", strip=True).split()) if node else ""


def key(title):
    plain = "".join(c for c in unicodedata.normalize("NFD", title.lower()) if not unicodedata.combining(c))
    return re.sub("[^a-z0-9]+", "-", plain).strip("-")


def venue(id, name, latitude, longitude, site, town=None):
    """`town` only for a house that lies in another place than the town of its module: Pasadena, not Los Angeles."""
    return dict(id=id, name=name, latitude=latitude, longitude=longitude, site=site, **({"town": town} if town else {}))


def month(word, language):
    """1 to 12 for a name or its beginning, or None."""
    word = word.lower()[:3].replace("ma\u0308", "mä")
    names = MONTHS[language].split()
    return names.index(word) + 1 if word in names else None


def local_day(moment, zone):
    """The day on the clock of the theatre. Feeds often write UTC, where an evening can be the next day."""
    moment = datetime.fromisoformat(moment.replace("Z", "+00:00"))
    return (moment.astimezone(ZoneInfo(zone)) if moment.tzinfo else moment).date()


ENGLISH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"


def english_range(words):
    """"December 2, 2026 – January 3, 2027", "Feb. 5 – 28, 2027" or "Jan 17, 2027" as first and last day. Without a year at the end: nothing."""
    words = re.sub(r"[\u2010-\u2015]|\b(?:to|through|thru|until)\b", "-", words, flags=re.I)
    words = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", words)
    found = re.search(
        rf"\b({ENGLISH})\.?\s+(\d{{1,2}})(?:,?\s*(20\d\d))?(?:\s*-\s*(?:({ENGLISH})\.?\s+)?(\d{{1,2}})(?:,?\s*(20\d\d))?)?(?![\d:])", words, re.I
    )
    if not found:
        return []
    start, first, year, end, last, final = found.groups()
    if last is None:
        return [date(int(year), month(start, "en"), int(first))] if year else []
    if not final:
        return []
    a, b = month(start, "en"), month(end or start, "en")
    begins = date(int(year) if year else int(final) - (a > b), a, int(first))
    ends = date(int(final), b, int(last))
    return [begins, ends] if begins <= ends else []


def by_weekday(day, month_number, weekday, today):
    """A date without a year, only where its weekday settles it: the one within eleven months that fits. weekday 0 is Monday."""
    for year in (today.year, today.year + 1):
        try:
            found = date(year, month_number, day)
        except ValueError:
            continue
        if 0 <= (found - today).days < 335 and found.weekday() == weekday:
            return found
    return None


def links(page, base, selector="a[href]"):
    """Absolute addresses without their fragment, each once, in the order of the page."""
    return list(dict.fromkeys(urljoin(base, a["href"].strip()).split("#")[0] for a in page.select(selector)))


def same_site(url, base):
    return urlsplit(url).netloc == urlsplit(base).netloc


def show(title, theatre, days, genre, tickets, page):
    """One run, or None when anything needed is missing. `days` are the dates that are really on sale."""
    title = " ".join(re.sub(r"</?[a-z][^>]*>", " ", unescape(title or "")).split())
    days = [d for d in days if d]
    if not (1 < len(title) <= 160 and days and tickets and page):
        return None
    return dict(
        title=title,
        theatre=theatre,
        first=min(days).isoformat(),
        last=max(days).isoformat(),
        genre=genre,
        tickets=tickets,
        page=page,
    )

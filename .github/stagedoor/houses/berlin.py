"""Berlin: the three opera houses. All three are repertory houses, so a run goes from the next to the last published evening."""

import re
from datetime import date, timedelta

from .tools import NOT_A_SHOW, Source, links, month, show, text, venue

ID = "berlin"
TOWN = dict(name="Berlin", country="DE", zone="Europe/Berlin", latitude=52.52, longitude=13.405, radius=25)

LINDEN = "https://www.staatsoper-berlin.de"
DEUTSCHE = "https://deutscheoperberlin.de"
KOMISCHE = "https://www.komische-oper-berlin.de"

PAGES = {
    "www.staatsoper-berlin.de": r"https://www\.staatsoper-berlin\.de(/de/veranstaltungen/[a-z0-9-]+\.\d+)?/?",
    "deutscheoperberlin.de": r"https://deutscheoperberlin\.de(/de_DE/production/[a-z0-9-]+\.\d+)?/?",
    "www.komische-oper-berlin.de": r"https://www\.komische-oper-berlin\.de(/spielplan/a-z/[a-z0-9-]+)?/?",
}
# The shops of the other two have one address per evening. All their buttons stand on the page of the production.
# So it is for the concerts of the Staatsoper: its shop has a single number for all symphony concerts of the season.
TICKETS = {
    "tickets.staatsoper-berlin.de": r"https://tickets\.staatsoper-berlin\.de/webshop/webticket/shop\?language=de&production=\d+",
    "www.staatsoper-berlin.de": r"https://www\.staatsoper-berlin\.de/de/veranstaltungen/[a-z0-9-]+\.\d+/",
    "deutscheoperberlin.de": r"https://deutscheoperberlin\.de/de_DE/production/[a-z0-9-]+\.\d+",
    "www.komische-oper-berlin.de": r"https://www\.komische-oper-berlin\.de/spielplan/a-z/[a-z0-9-]+/",
}
DELAYS = {}
NOTES = []

ASIDE = re.compile(r"\bkinder|opernkinder|grundschul|jugend|\bfamilie|jung für alle|mitsing|einführung|matinee|gespräch|übertragung|gastspiel|benefiz|\bball\b", re.I)
CONCERT = re.compile(r"konzert\b|konzert [IVX\d]|liederabend|recital", re.I)

# What the Komische Oper calls its operas in the line about the work.
OPERA = re.compile(r"\b(Oper|Operette|Opéra|Opera|Tragedia|Dramma|Melodramma|Musikalisches Drama|Lyrische Szenen|Märchenspiel|Singspiel)\b")


def clean(node):
    """The pages mark where a long word may be broken."""
    return re.sub("[\u00ad\u200b]", "", text(node))


def aside(words):
    return bool(ASIDE.search(words) or NOT_A_SHOW.search(words))


def german_day(words):
    """The last date with a year: "13. April 2027", or the end of "28. November 2. Dezember 2026 8. 15. Januar 2027"."""
    found = re.findall(r"(\d{1,2})\. ([A-Za-zä]+)\.? (20\d\d)", words)
    number = found and month(found[-1][1], "de")
    return date(int(found[-1][2]), number, int(found[-1][0])) if number else None


def each(read_one, entries):
    """One damaged card or page costs only its own show, not the rest of the house."""
    for entry in entries:
        try:
            found = read_one(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one entry skipped, {type(error).__name__} {error}")
            continue
        if found:
            yield found


def linden_evenings(reader, today):
    """Cards of the calendar. Its pages begin on the 1st, 8th, 16th and 23rd. Later on every other page is enough to meet the ballets."""
    pages = [reader.page(LINDEN + "/de/spielplan/")]
    for ahead in range(1, 240):
        day = today + timedelta(days=ahead)
        if day.day in ((1, 8, 16, 23) if ahead < 110 else (1, 16)):
            pages.append(reader.page(f"{LINDEN}/de/spielplan/{day:%d-%m-%Y}/"))
    return [card for page in pages if page for card in page.select("article.js-termin")]


def linden(reader, today):
    hall = "Staatsoper Unter den Linden"

    def work(card):
        last = german_day(text(card.select_one(".werk__termine")))
        if last and last >= today and not aside(clean(card.h2)):
            return [u.split("?")[0] for u in links(card, LINDEN, "a[href*='/veranstaltungen/']")]

    def evening(card):
        # The hidden details of a card also name prices for families, so only its title and subtitle count.
        name = clean(card.select_one(".termin__title")) + " " + clean(card.select_one(".termin__werkinfo"))
        if text(card.select_one(".termin__spielstaette")) == hall and not aside(name):
            return [u.split("?")[0] for u in links(card, LINDEN, ".termin__title a[href*='/veranstaltungen/']")]

    def one(url):
        page = reader.page(url)
        # Concerts are repeated in the Philharmonie, and an evening that is over or sold out has no button.
        evenings = [e for e in page.select(".js-tabs-panel") if hall in text(e.select_one("[itemprop^=location]"))] if page else []
        if not any(e.select_one(".termin__ticket-button a[href*='event=']") for e in evenings):
            return None
        title = clean(page.h1)
        if url in operas:
            genre = "opera"
        elif CONCERT.search(title):
            genre = "concert"
        elif re.search(r"\bText (von|nach)\b", text(page.h1.find_next_sibling())):
            # An opera of the next season, which the index does not have yet.
            genre = "opera"
        else:
            genre = "dance" if re.search(r"\bChoreogra(ph|f)ie\b", text(page)) else "other"
        days = [german_day(text(e.time)) for e in evenings]
        shop = page.select_one("a[href*='tickets.staatsoper-berlin.de'][href*='production=']")
        return show(title, "staatsoper-unter-den-linden", days, genre, shop["href"] if shop and genre != "concert" else url, url)

    index = reader.page(LINDEN + "/de/spielplan/werke/")
    operas = [u for found in each(work, index.select("li:has(.werk__termine)")) for u in found]
    others = [u for found in each(evening, linden_evenings(reader, today)) for u in found]
    yield from each(one, dict.fromkeys(operas + others))


def deutsche(reader, today):
    labels = {}
    for card in reader.page(DEUTSCHE + "/de_DE/home").select(".testCHE:has(h3.blog_item_title)"):
        for url in links(card, DEUTSCHE, "h3.blog_item_title a[href*='/production/']"):
            labels.setdefault(url.split("?")[0], text(card.select_one(".subtitle")))

    def one(entry):
        url, label = entry
        page = None if aside(label) or "Philharmonie" in label else reader.page(url)
        if not page or aside(text(page.h1) + " " + text(page.h2)):
            return None
        days = []
        for evening in page.select("article.further-event"):
            day = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d\d)\b", text(evening.select_one(".date")))
            if day and "Großes Haus" in text(evening.select_one(".location_ensemble")) and evening.select_one("a[href*='/webticket/shop?event=']"):
                days.append(date(2000 + int(day[3]), int(day[2]), int(day[1])))
        # Some cards add a word: "Oper Sonderpreis".
        genre = "concert" if CONCERT.search(label) else "opera" if re.match(r"Oper\b", label) else "other"
        return show(clean(page.h1), "deutsche-oper-berlin", days, genre, url, url)

    yield from each(one, labels.items())


def komische(reader, today):
    base = KOMISCHE + "/spielplan/kalender/"
    first = reader.page(base)
    months = [u for u in links(first, KOMISCHE) if re.fullmatch(re.escape(base) + r"20\d\d-\d\d/", u) and u[-8:-1] >= today.isoformat()[:7]]

    def evening(card):
        name = re.search(r"/([a-z0-9-]+)/\d+/$", card.select_one("a.performance__link")["href"])
        day = date.fromisoformat(card.select_one("meta[itemprop=startDate]")["content"][:10])
        # The last concert of a season can be in the "Konzerthaus Berlin – Großer Saal".
        if name and day >= today and re.match("Schillertheater.*Großer Saal", text(card.select_one(".performance__location"))) and not aside(clean(card)):
            return name[1], day

    days = {}
    pages = [page for page in map(reader.page, months) if page]
    for name, day in each(evening, [card for page in pages for card in page.select(".performance:has(a.performance__link)")]):
        days.setdefault(name, []).append(day)

    def one(entry):
        name, evenings = entry
        url = f"{KOMISCHE}/spielplan/a-z/{name}/"
        page = reader.page(url)
        if not page or not page.select_one(".nextperformance a.ticketbutton[href*='/shop/platzwahl/?performance=']"):
            return None
        head, work = clean(page.select_one(".pagehead__centeredblock")), clean(page.select_one(".tab__werkinfodetail"))
        genre = "concert" if CONCERT.search(head) else "musical" if re.search(r"\bMusical\b", work) else "opera" if OPERA.search(work) else "other"
        return show(clean(page.h1), "komische-oper-berlin", evenings, genre, url, url)

    yield from each(one, days.items())


SOURCES = [
    Source("staatsoper", [venue("staatsoper-unter-den-linden", "Staatsoper Unter den Linden", 52.516667, 13.395, LINDEN)], linden),
    Source("deutsche-oper", [venue("deutsche-oper-berlin", "Deutsche Oper Berlin", 52.512778, 13.308333, DEUTSCHE)], deutsche),
    Source("komische-oper", [venue("komische-oper-berlin", "Komische Oper Berlin (Schillertheater)", 52.511709, 13.318058, KOMISCHE)], komische),
]

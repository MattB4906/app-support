"""Florence: Maggio Musicale, Teatro della Pergola with Nuovo Rifredi, Teatro Puccini and Teatro Cartiere Carrara."""

import json
import re
from datetime import date, timedelta

from .tools import Source, links, local_day, month, show, text, venue

ID = "firenze"
TOWN = dict(name="Firenze", country="IT", zone="Europe/Rome", latitude=43.7696, longitude=11.2558, radius=25)

MAGGIO = "https://www.maggiofiorentino.com"
TOSCANA = "https://www.teatrodellatoscana.it"
PUCCINI = "https://www.teatropuccini.it"
CARTIERE = "https://www.teatrocartierecarrara.it"

PAGES = {
    "www.maggiofiorentino.com": r"https://www\.maggiofiorentino\.com(/events/[a-z0-9-]+|/llms\.txt)?/?",
    "www.teatrodellatoscana.it": r"https://www\.teatrodellatoscana\.it(/it/evento/spettacolo/[a-z0-9-]+)?/?",
    "www.teatropuccini.it": r"https://www\.teatropuccini\.it(/[a-z0-9-]+)?/?",
    "www.teatrocartierecarrara.it": r"https://www\.teatrocartierecarrara\.it(/eventi/[a-z0-9-]+)?/?",
}
TICKETS = {
    "www.maggiofiorentino.com": r"https://www\.maggiofiorentino\.com/events/[a-z0-9-]+",
    "maggiofiorentino.vivaticket.it": r"https://maggiofiorentino\.vivaticket\.it/it/event/[a-z0-9-]+/\d+",
    "teatrodellatoscana.vivaticket.it": r"https://teatrodellatoscana\.vivaticket\.it/it/event/[a-z0-9-]+/\d+",
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/([a-z0-9-]|%[0-9A-F]{2})+/\d+",
    # The page of an artist alone is no page of one show, nor is that of the season tickets.
    "www.ticketone.it": r"https://www\.ticketone\.it/(event|eventseries|artist/[a-z0-9-]+)/(?!abbonament)[a-z0-9-]+-\d+/",
}
DELAYS = {}
NOTES = []

AHEAD = timedelta(days=240)
MOST = 56  # shows read from one house in one run
GAP = 14  # days without a performance after which a run counts as over
MONTH = "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
WEEKDAYS = ["luned", "marted", "mercoled", "gioved", "venerd", "sabato", "domenica"]

# Talks, sports, fairs and shows for small children. The two houses mix them with the rest and label them all alike.
OFF = re.compile(
    r"incontro|mancuso|bormolini|veltroni|ponzani|bencivelli|cathy-la-torre|scappini|zanzara|ranucci|giannini|cazzullo|andreoli|"
    r"schettini|sinatti|calloni|wrestling|birraio|swingin|grinch|favola|hansel|sirenetta|lucilla|mortina|principessa-anastasia|modalita-teatro"
)
GENRES = dict(
    musical=r"\b(un|il) musical\b",
    dance=r"\bdanza\b|\bdance company\b",
    concert=r"\bconcerto\b",
    play=r"\b(opera teatrale|commedia|pièce|drammaturgia)\b",
)


def each(read_one, entries):
    """One damaged card or page costs only its own show, not the rest of the house."""
    for entry in entries:
        try:
            run = read_one(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one entry skipped, {type(error).__name__} {error}")
            continue
        if run:
            yield run


def label(words, music="concerto"):
    """The genre where the page has a plain word for it. `music` holds further words that mean a concert in this house."""
    found = [g for g, form in GENRES.items() if re.search(form, words, re.I)]
    return found[0] if found else "concert" if re.search(rf"\b({music})\b", words, re.I) else "other"


def dates(words):
    """The days in "Venerdì 15 e sabato 16 gennaio e sabato 13 marzo 2027, ore 21.30", read from the end, where the year stands.
    Nothing without a year, or when a weekday does not fit its date."""
    words = re.sub(r"\(.*?\)|\bore\b.*", " ", words.lower())
    found, year, current = [], None, None
    for word in reversed(re.findall(rf"{'|'.join(WEEKDAYS)}|{MONTH}|\b20\d\d\b|\b\d\d?\b", words)):
        if word in WEEKDAYS:
            if found and found[-1].weekday() != WEEKDAYS.index(word):
                return []
        elif len(word) == 4 and word.isdigit():
            year, current = int(word), None
        elif not word.isdigit():
            number = month(word, "it")
            # "30 dicembre e 2 gennaio 2027"
            year = year and year - (current is not None and number > current)
            current = number
        elif year and current:
            try:
                found.append(date(year, current, int(word)))
            except ValueError:
                return []
    return found[::-1]


def coming(days, today):
    """The performances up to the first long gap: the block that is on, or the next one."""
    block = []
    for day in sorted(set(days)):
        if block and (day - block[-1]).days > GAP:
            if block[-1] >= today:
                break
            block = []
        block.append(day)
    return block


def soon(days, today):
    return bool(days) and max(days) >= today and min(days) <= today + AHEAD


def sale(url):
    """The address without its tracking, if it sells one single show."""
    url = re.sub(r"(%20|\s)+$", "", (url or "").split("#")[0].split("?")[0]).strip()
    return url if any(re.fullmatch(form, url) for form in TICKETS.values()) else None


def cased(title, words):
    """A title in capitals as the running text of its page writes it, else with capital initials."""
    title = re.sub(r"\s+([,.!?])", r"\1", title)
    # One small letter may slip in ("CARITà"); a short single word can be an abbreviation (PFM).
    if len(re.findall(r"[a-zà-ÿ]", title)) > 1 or len(title) < 5:
        return title
    for found in re.finditer(re.escape(title), words, re.I):
        if not found[0].isupper() and found[0][0] == title[0]:
            return found[0]
    small = "a al con da dal dei del della di e ed i il in la le lo on per the of un una".split()
    parts = title.lower().split()
    return " ".join(w if i and w in small else re.sub(r"[^\W\d_]", lambda m: m[0].upper(), w, count=1) for i, w in enumerate(parts))


HALLS = {
    "Teatro del Maggio - Sala Grande": "teatro-del-maggio-musicale-fiorentino",
    "Teatro del Maggio - Auditorium": "teatro-del-maggio-musicale-fiorentino",
    "Cavea del Teatro del Maggio": "teatro-del-maggio-musicale-fiorentino",
    "Teatro Goldoni": "teatro-goldoni-firenze",
}


def maggio(reader, today):
    """The house publishes its programme as plain text; each performance stands as data in the page of its production."""

    def one(line):
        _, url, kind, _, hall = line
        page = reader.page(url)
        days, title, tickets = [], None, None
        for data in page.select('script[type="application/ld+json"]') if page else []:
            event = json.loads(data.string)
            offer = isinstance(event, dict) and event.get("startDate") and event.get("offers")
            if not offer or event["location"]["name"] != hall.strip():
                continue
            if event.get("eventStatus", "").endswith("Scheduled") and offer.get("availability", "").endswith(("InStock", "LimitedAvailability")):
                days.append(local_day(event["startDate"], TOWN["zone"]))
                title, tickets = event["name"], tickets or sale(offer.get("url"))
        # Some productions are sold on their own page, by a button beside each performance.
        if tickets == url and not any(text(b) == "Acquista" and not b.has_attr("disabled") for b in page.select("button")):
            return None
        genre = {"Opera": "opera", "Concerti": "concert", "Balletto": "dance"}.get(kind, "other")
        return show(title, HALLS[hall.strip()], coming(days, today), genre, tickets, url)

    index = reader.text(MAGGIO + "/llms.txt") or ""
    lines = re.findall(r"^- \[(.+?)\]\((https://\S+/events/[a-z0-9-]+)\): (\w+) · (.+?) · (.+)$", index, re.M)
    # Halls outside Florence and productions with mornings for schools are not in HALLS. "C'è Musica & Musica" is the series for families.
    lines = [x for x in lines if x[4].strip() in HALLS and "Musica & Musica" not in x[0] and soon(dates(x[3]), today)]
    yield from each(one, lines[:MOST])


STAGES = {"Teatro della Pergola": "teatro-della-pergola", "Nuovo Rifredi Scena Aperta": "nuovo-rifredi-scena-aperta"}


def toscana(reader, today):
    """The two theatres in Florence list their season on their own pages. Teatro Era is in Pontedera."""

    def one(card):
        # Under /evento/evento/ stand talks, classes and visits.
        url = next(iter(links(card, TOSCANA, "a[href^='/it/evento/spettacolo/']")), None)
        box = card.select_one("a.js-event-buy[href]")
        theatre = STAGES.get(text(card.select_one(".events-grid__location")))
        days = dates(text(card.select_one(".events-grid__date")))
        if not url or not box or not theatre or not soon(days, today):
            return None
        if (max(days) - min(days)).days > GAP:
            # The card gives only the first and the last day.
            detail = reader.page(url)
            single = [b["data-date"] for b in detail.select(".event__date__buttons[data-date]")] if detail else []
            days = coming([date(int(d[:4]), int(d[4:6]), int(d[6:])) for d in single], today) or days
        about = text(card.select_one(".events-grid__text"))
        genre = "dance" if re.search(r"\bdanza", about, re.I) else "other" if re.search(r"\b(conferenza|omaggio|concerto)\b", about, re.I) else "play"
        # The button's label keeps the line breaks of a title, which the heading swallows.
        title = re.sub("^Acquista ", "", box.get("aria-label") or text(card.select_one(".events-grid__title")))
        return show(title, theatre, days, genre, sale(box["href"]), url)

    for theatre in STAGES.values():
        page = reader.page(f"{TOSCANA}/it/teatri/{theatre}")
        yield from each(one, page.select(".events-grid__item") if page else [])


def nearest(cards):
    """The addresses of the shows to read, the next ones first."""
    return [url for _, url in sorted(cards)[:MOST]]


def puccini(reader, today):
    def listed(card):
        lines = [text(h) for h in card.select("h6")]
        when, days, url = " ".join(lines), [d for line in lines for d in dates(line)], card.a["href"]
        # Laboratorio is the small second stage; what plays only at 16.45 is the children's series.
        if not re.search(r"Laboratorio|^(?!.*ore 2[0-2]).*16\.45", when) and not OFF.search(url) and soon(days, today):
            return min(days), url

    def one(url):
        page = reader.page(url)
        if not page:
            return None
        lines = [text(h) for h in page.select(".single-date-container h6")]
        days = [d for line in lines if "SOLD OUT" not in line.upper() for d in dates(line)]
        heads = [h for h in map(text, page.select(".single-title h1")) if h]
        button = page.select_one("a.btn-puccini-red[href*='ticketone.it/']")
        if not heads or not button or re.search(r"\b(annullat|rinviat|sold out)", " ".join(heads), re.I):
            return None
        # The artist comes first, then the title. The picture's description has both with small letters.
        title = heads[1] if len(heads) > 1 else heads[0]
        if title.startswith("di "):
            title = heads[0] + " " + title
        title = cased(title, " ".join(i.get("alt", "") for i in page.select("main img")))
        genre = label(text(page.main), "brani|cantautore" if "TOUR" in " ".join(heads).upper() else "concerto")
        return show(title, "teatro-puccini-firenze", coming(days, today), genre, sale(button["href"]), url)

    index = reader.page(PUCCINI + "/cartellone/")
    yield from each(one, nearest(each(listed, index.select(".show-container[data-index]") if index else [])))


def cartiere(reader, today):
    def listed(card):
        days, url = dates(text(card.select_one("span.btn"))), card.select_one(".event-block a")["href"]
        if soon(days, today) and not OFF.search(url):
            return min(days), url

    def one(url):
        page = reader.page(url)
        button = page and page.select_one("button.shop-button[data-href]")
        if not button or "Acquista" not in text(button):
            return None
        days = dates(text(page.select_one("span.date")))
        # The show stands between the path of the page and the address of the house.
        words = text(page.body).partition("Home Eventi")[2].partition("via Fabrizio De André")[0]
        moved = re.search(r"\b(?:rinviat|spostat|annullat)[oai]\b(.{0,80})", words, re.I)
        if "bambini" in words or moved and not set(days) & set(dates(moved[1])):
            return None
        genre = label(words, "concerto|band|tribut[eo]|cantautore")
        return show(cased(text(page.select_one("li.title h1")), words), "teatro-cartiere-carrara", days, genre, sale(button["data-href"]), url)

    index = reader.page(CARTIERE + "/eventi/")
    yield from each(one, nearest(each(listed, index.select(".event-block-container") if index else [])))


SOURCES = [
    Source(
        "maggio",
        [
            venue("teatro-del-maggio-musicale-fiorentino", "Teatro del Maggio Musicale Fiorentino", 43.7785, 11.2354, MAGGIO),
            venue("teatro-goldoni-firenze", "Teatro Goldoni", 43.7647, 11.2444, MAGGIO),
        ],
        maggio,
    ),
    Source(
        "toscana",
        [
            venue("teatro-della-pergola", "Teatro della Pergola", 43.7732, 11.2616, TOSCANA),
            venue("nuovo-rifredi-scena-aperta", "Nuovo Rifredi Scena Aperta", 43.7958, 11.2419, TOSCANA),
        ],
        toscana,
    ),
    Source("puccini", [venue("teatro-puccini-firenze", "Teatro Puccini", 43.7862, 11.2254, PUCCINI)], puccini),
    Source("cartiere-carrara", [venue("teatro-cartiere-carrara", "Teatro Cartiere Carrara", 43.7666, 11.2938, CARTIERE)], cartiere),
]

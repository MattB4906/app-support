"""Turin: Teatro Stabile, Teatro Regio, Alfieri and Gioiello (one operator, one page template), Teatro Astra and Teatro della Concordia."""

import re
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urljoin

from .tools import Source, key, links, month, show, text, venue

ID = "torino"
TOWN = dict(name="Torino", country="IT", zone="Europe/Rome", latitude=45.0703, longitude=7.6869, radius=25)

STABILE = "https://www.teatrostabiletorino.it"
REGIO = "https://www.teatroregio.torino.it"
ALFIERI = "https://www.teatroalfieritorino.it"
GIOIELLO = "https://www.teatrogioiellotorino.it"
ASTRA = "https://www.fondazionetpe.it"
CONCORDIA = "https://www.teatrodellaconcordia.it"

PAGES = {
    "www.teatrostabiletorino.it": r"https://www\.teatrostabiletorino\.it(/cartellone/[a-z0-9-]+)?/?",
    "www.teatroregio.torino.it": r"https://www\.teatroregio\.torino\.it(/(opera-e-balletto|concerti|concerti-extra)-20\d\d-20\d\d/[a-z0-9-]+)?/?",
    "www.teatroalfieritorino.it": r"https://www\.teatroalfieritorino\.it(/[a-z0-9-]+)?/?",
    "www.teatrogioiellotorino.it": r"https://www\.teatrogioiellotorino\.it(/[a-z0-9-]+)?/?",
    "www.fondazionetpe.it": r"https://www\.fondazionetpe\.it(/spettacoli/[a-z0-9-]+)?/?",
    "www.teatrodellaconcordia.it": r"https://www\.teatrodellaconcordia\.it(/eventi/[a-z0-9-]+)?/?",
}
TICKETS = {
    "teatrostabiletorino.vivaticket.it": r"https://teatrostabiletorino\.vivaticket\.it/it/event/[a-z0-9-]+/\d+",
    "teatroregiotorino.vivaticket.it": r"https://teatroregiotorino\.vivaticket\.it/ita/event/teatro-regio-di-torino/\d+",
    "www.teatroalfieritorino.it": r"https://www\.teatroalfieritorino\.it/[a-z0-9-]+/",
    "www.teatrogioiellotorino.it": r"https://www\.teatrogioiellotorino\.it/[a-z0-9-]+/",
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/[a-z0-9-]+/\d+",
    "www.ticketone.it": r"https://www\.ticketone\.it/event/[a-z0-9-]+-\d+/",
}
SHOP = TICKETS["www.vivaticket.com"] + "|" + TICKETS["www.ticketone.it"]
DELAYS = {}
NOTES = [
    'Teatro Stabile di Torino: titles, dates and links from <a href="https://www.teatrostabiletorino.it">teatrostabiletorino.it</a>, '
    '<a href="https://creativecommons.org/licenses/by-nc-sa/3.0/deed.it">CC BY-NC-SA 3.0 IT</a>.',
    'Fondazione Teatro Regio di Torino: titles, dates and links from <a href="https://www.teatroregio.torino.it">teatroregio.torino.it</a>, '
    '<a href="https://creativecommons.org/licenses/by-nc-nd/3.0/deed.it">CC BY-NC-ND 3.0</a>.',
    'Fonderie Limone and Teatro della Concordia (Torino): positions © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
]

MOST = 56  # shows read from one house in one run
AHEAD = timedelta(days=240)
MONTH = "gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic"
WEEKDAYS = ["luned", "marted", "mercoled", "gioved", "venerd", "sabato", "domenica"]
DAY = rf"(\d{{1,2}})°?(?:\s+({MONTH})[a-z]*)?(?:\s+(20\d\d))?"
RANGE = rf"{DAY}(?:\s*(?:[–>,-]|e il|e|al)\s*(?:(?:{'|'.join(WEEKDAYS)})\S*\s+)?{DAY})?$"
OFF = re.compile(r"\b(annullat|rinviat|sospes)[aeio]\b", re.I)
# Well-known speakers whose evenings are talks. The pages do not mark them.
TALK = re.compile(r"\b(osvaldo poli|lumera|galimberti|crepet|schettini|sinatti|recalcati|andreoli)\b", re.I)


def seasons(today):
    """The first years of the seasons on sale. The next one is announced from May on; until then its page is missing."""
    return [today.year] if today.month > 7 else [today.year - 1] + [today.year] * (today.month > 4)


def each(cards, read_one):
    """The runs of every card. One damaged card is skipped and does not cost the house its other shows."""
    for card in cards:
        try:
            yield from read_one(card)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one card skipped, {type(error).__name__} {error}")


def italian_range(words):
    """"26 dic 2026 – 6 gen 2027", "14 > 31 gennaio 2027" or "martedì 23, mercoledì 24 febbraio 2027" at the end of the words, else nothing."""
    found = re.search(rf"(?<!\d){RANGE}", words.strip().lower())
    if not found:
        return []
    first, start, begins, last, end, final = found.groups()
    if last is None:
        return [date(int(begins), month(start, "it"), int(first))] if start and begins else []
    if not (end and final):
        return []
    a, b = month(start or end, "it"), month(end, "it")
    days = [date(int(begins or int(final) - (a > b)), a, int(first)), date(int(final), b, int(last))]
    return days if days[0] <= days[1] else []


SHOUTED = re.compile(r"[A-ZÀ-Ý]{2,}['’ ]+[A-ZÀ-Ý]{2,}")


def cased(title, words):
    """A title in capitals as the running text of its page writes it most often, else with capital initials."""
    if not (title.isupper() or SHOUTED.search(title) and re.search("[–“”()]", title)):
        return title
    title = title.strip()
    pattern = r"(?<!\w)" + re.sub("['’]", "['’]", re.escape(title)) + r"(?!\w)"
    forms = Counter(f for f in re.findall(pattern, words, re.I) if f[:1].upper() == f[:1] and not f.isupper() and not SHOUTED.search(f))
    if forms:
        return forms.most_common(1)[0][0]
    if re.search("[–“”()]", title):
        # "LELLA COSTA IN “LISISTRATA”": the name and the title are looked up apart.
        parts = re.split(r"(\s*[–“”()]\s*|\s+IN:?\s+(?=“))", title)
        return "".join(part.lower() if i % 2 else part and cased(part, words) for i, part in enumerate(parts))
    small = "a al alla con da dal dei del della delle di du e è ed i il in la le lo o per the of senza un una".split()
    parts = title.lower().split()
    # The capital belongs behind an article: "L’Attrice".
    return " ".join(w if i and w in small else re.sub(r"^(\W*(?:(?:dell|sull|all|l)['’])?)(\w)", lambda m: (m[1] if i else m[1].capitalize()) + m[2].upper(), w) for i, w in enumerate(parts))


def stabile(reader, today):
    stages = {"Teatro Carignano": "teatro-carignano", "Teatro Gobetti": "teatro-gobetti", "Fonderie Limone": "fonderie-limone"}
    seen = set()

    def one(link):
        words, url = text(link), link["href"]
        days = italian_range(words)
        # Without days: the children's show at Carignano, or cancelled.
        if not days or days[-1] < today or days[0] > today + AHEAD or OFF.search(words) or url in seen or len(seen) == MOST:
            return
        seen.add(url)
        page = reader.page(url)
        body = text(page.select_one("main")) if page else ""
        # The stage stands before the number of the show. Shows in other rooms are only filed under the nearest stage.
        place = re.search(rf"({'|'.join(stages)})(?: Prima nazionale)? codice \d", body, re.I)
        title = re.sub(rf"\s*{RANGE}", "", words, flags=re.I)
        shops = set(links(page, STABILE, "main a[href*='/it/event/']")) if place else set()
        # The house once linked the ticket button of one show to another one.
        shops = [u for u in shops if set(key(title).split("-")) & {w for w in u.split("/")[-2].split("-") if len(w) > 2}]
        if len(shops) == 1:
            evenings = re.findall(rf"(\d{{1,2}}) ({MONTH}) (20\d\d) h ", body.split("calendario recite")[-1])
            days = [date(int(y), month(m, "it"), int(d)) for d, m, y in evenings] or days
            genre = "other" if "Torinodanza extra" in body else "play"
            yield show(title, next(v for k, v in stages.items() if k.lower() == place[1].lower()), days, genre, shops[0], url)

    for year in seasons(today):
        index = reader.page(f"{STABILE}/stagione-{year}-{year + 1}/")
        yield from each(index.select(".fusion-rollover-title-link") if index else [], one)


def regio(reader, today):
    index = reader.page(REGIO + "/")
    pages = [u for u in links(index, REGIO, "a[href^='/']") if re.fullmatch(PAGES["www.teatroregio.torino.it"], u) and u.count("/") == 4]

    def one(url):
        page = reader.page(url)
        if not page:
            return
        days = []
        for row in page.select(".view-id-calendar_list .views-row"):
            # The preview for young people is not on general sale.
            if "Teatro Regio di Torino" in text(row) and not re.search("esaurit|anteprima giovani", text(row), re.I) and not OFF.search(text(row)):
                days.append(date.fromisoformat(text(row.select_one(".atc_date_start"))[:10]))
        ballet = any(re.match("Ballett", text(h)) for h in page.select("h2"))
        genre = "concert" if "/concerti" in url else "dance" if ballet or "ballet" in url.split("/")[-1] else "opera"
        shop = page.select_one(".activity-tickets-link a[href]")
        yield show(text(page.select_one("h1.page-header")), "teatro-regio-torino", days, genre, shop and shop["href"].split("?")[0], url)

    yield from each(pages[:MOST], one)


def kind(heading, body):
    """The two houses name no genre, so only plain words of the page count."""
    if re.search(r"\bmusical\b", heading, re.I) or re.search(r"\bil musical\b|\bè un musical\b", body[:200], re.I):
        return "musical"
    if re.search(r"\btributo\b|\bconcerto\b", heading, re.I):
        return "concert"
    if re.search(r"\boperett[ae]\b", heading, re.I):
        return "opera"
    if re.search(r"\b(danzatori|ballerini)\b", body, re.I):
        return "dance"
    if re.search(r"\b(monolog\w+|stand[- ]?up|one man show|repertorio comico|comiche|recital|sketch)\b", body[:900], re.I):
        return "other"
    return "play" if re.search(r"\b(commedia|drammaturgia|adattamento teatrale|testo teatrale|goldoni|molière)\b", body[:900], re.I) else "other"


def operator(base, theatre):
    """Teatro Alfieri and Teatro Gioiello: one table for each performance, with a ticket button of its own."""

    def read(reader, today):
        seen = set()

        def one(card):
            year, link = card
            caption, url = text(link.select_one(".dipi-mansonry-gallery-caption")), urljoin(base, link["href"])
            if not caption or "CONCLUSO" in caption or OFF.search(caption) or not re.fullmatch(TICKETS[base.split("/")[2]], url):
                return
            known = italian_range(caption)
            if known and known[0] > today + AHEAD or url in seen or len(seen) == MOST:
                return
            seen.add(url)
            page = reader.page(url)
            main = page and page.select_one("#main-content")
            if not main:
                return
            evenings = {}
            tables = main.select(".et_pb_text_inner table")
            for table in tables:
                button = table.select_one("a[href*='ticketone.it/']")
                shop = button and button["href"].split("#")[0].split("?")[0]
                number, name = text(table.h3), month(text(table.b), "it")
                if not (shop and re.fullmatch(SHOP, shop) and number.isdigit() and name):
                    continue
                day = date(year + (name < 8), name, int(number))
                # The tables have no year. The season gives it and the weekday beside the date must agree.
                if WEEKDAYS[day.weekday()] in text(table).lower():
                    evenings.setdefault(day, shop)
            words = text(main)
            heading = words.split(text(tables[0]))[0] if tables else ""
            if TALK.search(heading):
                return
            body = words.split(text(tables[-1]))[-1].strip() if tables else ""
            body = re.sub("^Lo spettacolo ", "", body)
            title = cased(text(page.h1), body)
            blocks = []
            for day in sorted(evenings):
                # Some shows come back months later. Those are two runs.
                if not blocks or (day - blocks[-1][-1]).days > 10:
                    blocks.append([])
                blocks[-1].append(day)
            for days in blocks:
                # The shop sells each evening apart, so a longer run is sold by the page with all its buttons.
                upcoming = [d for d in days if d >= today]
                if upcoming:
                    yield show(title, theatre, days, kind(heading, body), url if len(blocks) == 1 and len(days) > 1 else evenings[upcoming[0]], url)

        for year in seasons(today):
            index = reader.page(f"{base}/{year}-{(year + 1) % 100}/")
            yield from each([(year, a) for a in index.select("a[href]")] if index else [], one)

    return read


def astra(reader, today):
    index = reader.page(ASTRA + "/stagione/")

    def one(url):
        page = reader.page(url)
        # The company also plays in other places.
        if not page or "Teatro Astra" not in [text(h) for h in page.select("h3")[:4]]:
            return
        days = next((d for d in (italian_range(text(s)) for s in page.select("strong")[:4]) if d), [])
        shops = {u.split("?")[0] for u in links(page, ASTRA, "a[href*='www.vivaticket.com/it/ticket/']")}
        credits = text(page).split("Crediti")[-1][:700]
        dance = re.search(r"\bcoreografia\b", credits, re.I) and not re.search(r"\b(testo|traduzione)\b", credits, re.I)
        genre = "concert" if "-concerto-" in min(shops, default="") else "dance" if dance else "play" if re.search(r"\b(regia|testo|drammaturgia)\b", credits, re.I) else "other"
        if len(shops) == 1 and re.fullmatch(SHOP, min(shops)):
            yield show(text(page.h1), "teatro-astra-torino", days, genre, min(shops), url)

    yield from each(links(index, ASTRA, "a[href*='/spettacoli/']")[:MOST], one)


# The labels of the list. Concerts, school mornings, tales for children, family shows and talks about cinema are left out.
LABELS = {
    "Teatro": "other",
    "Teatro Prosa": "play",
    "Teatro Commedia": "play",
    "Teatro Civile": "other",
    "Teatro Comico": "other",
    "Teatro Musica": "other",
    "Teatro Narrazione": "other",
    "Teatro e Letteratura": "other",
    "Teatro e Impegno civico": "other",
    "Nuovi Linguaggi": "other",
    "Stand up comedy": "other",
    "Musical": "musical",
    "Danza": "dance",
    "Balletto": "dance",
}


def concordia(reader, today):
    index = reader.page(CONCORDIA + "/programma-prossimi-eventi/")
    seen = set()

    def one(item):
        opener = item if item.get("onclick") else item.select_one("[onclick]")
        url = re.search(r"https://[^'\"]+", opener["onclick"]) if opener else None
        # A show of two evenings names both.
        written = re.findall(r"\b(\d\d)/(\d\d)/(20\d\d)\b", text(item.select_one(".event-date")))
        genre = LABELS.get(text(item.select_one(".event-category")))
        shop = item.select_one(".event-buy-container a[href]")
        tickets = shop and shop["href"].strip().split("#")[0].split("?")[0]
        title = text(item.select_one(".event-title"))
        if not (url and written and genre and tickets and re.fullmatch(SHOP, tickets)) or re.search(r"\bgalà|sirenetta|pimpa|^scuole\b", title, re.I):
            return
        days = [date(int(y), int(m), int(d)) for d, m, y in written]
        if url[0] in seen or max(days) < today or min(days) > today + AHEAD or len(seen) == MOST:
            return
        seen.add(url[0])
        page = reader.page(url[0]) if SHOUTED.search(title) else None
        yield show(cased(title, text(page)), "teatro-della-concordia-venaria", days, genre, tickets, url[0])

    yield from each(index.select(".list-half-item"), one)


SOURCES = [
    Source(
        "stabile-torino",
        [
            venue("teatro-carignano", "Teatro Carignano", 45.0693, 7.6846, STABILE),
            venue("teatro-gobetti", "Teatro Gobetti", 45.0694, 7.6914, STABILE),
            venue("fonderie-limone", "Fonderie Limone", 45.0052, 7.6662, STABILE, "Moncalieri"),
        ],
        stabile,
    ),
    Source("regio-torino", [venue("teatro-regio-torino", "Teatro Regio", 45.0706, 7.6878, REGIO)], regio),
    Source("alfieri-torino", [venue("teatro-alfieri-torino", "Teatro Alfieri", 45.0699, 7.6771, ALFIERI)], operator(ALFIERI, "teatro-alfieri-torino")),
    Source("gioiello-torino", [venue("teatro-gioiello-torino", "Teatro Gioiello", 45.0572, 7.6624, GIOIELLO)], operator(GIOIELLO, "teatro-gioiello-torino")),
    Source("astra-torino", [venue("teatro-astra-torino", "Teatro Astra", 45.0773, 7.6502, ASTRA)], astra),
    Source("concordia-venaria", [venue("teatro-della-concordia-venaria", "Teatro della Concordia", 45.1166, 7.6250, CONCORDIA, "Venaria Reale")], concordia),
]

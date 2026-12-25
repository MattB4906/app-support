"""Naples: Teatro di Napoli, Teatro Bellini, Teatro Diana and Teatro Troisi, each from its own season page."""

import re
from collections import Counter
from datetime import date, timedelta

from .tools import Source, by_weekday, key, links, month, show, text, venue

ID = "napoli"
TOWN = dict(name="Napoli", country="IT", zone="Europe/Rome", latitude=40.8518, longitude=14.2681, radius=25)

NATIONAL = "https://www.teatrodinapoli.it"
BELLINI = "https://www.teatrobellini.it"
DIANA = "https://teatrodiana.it"
TROISI = "https://www.teatrotroisinapoli.it"

PAGES = {
    "www.teatrodinapoli.it": r"https://www\.teatrodinapoli\.it(/evento/[a-z0-9-]+)?/?",
    "www.teatrobellini.it": r"https://www\.teatrobellini\.it(/spettacolo/[a-z0-9_-]+)?/?",
    "teatrodiana.it": r"https://teatrodiana\.it(/spettacoli_nuovi/[a-z0-9-]+)?/?",
    "www.teatrotroisinapoli.it": r"https://www\.teatrotroisinapoli\.it(/spettacoli)?/?",
}
TICKETS = {
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/[a-z0-9-]+/\d+",
    "www.azzurroservice.net": r"https://www\.azzurroservice\.net/biglietti/[a-z0-9-]+/",
    "azzurroservice.vivaticket.it": r"https://azzurroservice\.vivaticket\.it/it/event/[a-z0-9-]+/\d+",
    "tcc.show": r"https://tcc\.show/[A-Z0-9]{5,}",
    "www.etes.it": r"https://www\.etes\.it/sale/(calendar/\d+/[A-Za-z0-9%+.,'!()_-]+|event/\d+/[A-Za-z0-9%+.,'!()_-]+\?bTC=1)",
}
SHOPS = re.compile("|".join(TICKETS.values()))
DELAYS = {}
NOTES = ['Teatro Diana (Napoli): position © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors']

WEEK = "lun mar mer gio ven sab dom".split()
# Press calls, lectures and the guided listening mornings of the Piccolo Bellini.
TALK = re.compile(r"press.conference|conferenza|incontro.con|presentazione|recalcati|listen-to-me", re.I)
# On a label or a button: nothing left to buy.
OFF = re.compile(r"concluso|esaurit|sold ?out|annullat|rinviat|sospes", re.I)
MOST = 28  # shows read from each of the two halls of the Bellini, the nearest first


def each(read_one, entries):
    """One damaged card or page costs only its own show, not the rest of the house."""
    for entry in entries:
        try:
            run = read_one(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one entry skipped, {type(error).__name__} {error}")
            continue
        # An address of another form would be refused later, together with the whole town.
        if run and re.fullmatch(PAGES.get(run["page"].split("/")[2], "-"), run["page"]):
            yield run


def block(days, today):
    """The nearest dates to come without a pause of more than ten days: one ticket address can stand for two separate runs."""
    current = []
    for day in sorted(set(days)):
        if current and (day - current[-1]).days > 10:
            if current[-1] >= today:
                break
            current = []
        current.append(day)
    return current


def mixed_case(title, words):
    """The title as the running text of the page mostly writes it, where the heading is in capitals."""
    if not title.isupper():
        return title
    pattern = re.escape(title.replace("’", "'")).replace("'", "['’]")
    found = Counter(m[0].upper() + m[1:] for m in re.findall(pattern, words, re.I) if not m.isupper())
    return found.most_common(1)[0][0] if found else title


def shop(link):
    """The address of a ticket button, or None where it is not the page of one show at a box office we know."""
    address = link["href"].strip().split("?")[0] if link and not OFF.search(text(link)) else ""
    return address if SHOPS.fullmatch(address) else None


def genre(words):
    """From the credits. A piece with a choreographer of its own, or near a musical, is left as "other"."""
    # Every page of the Diana has a tab with this name, also that of a comedian alone on the stage.
    words = re.sub(r"\bnote di regia\b", " ", words, flags=re.I)
    if re.search(r"\[danza\]|\bdanzator[ei]\b|\bdance (company|theatre)\b|spettacolo di danza|aterballetto|\bmomix\b", words, re.I):
        return "dance"
    if re.search(r"\bregia e coreografia\b|\bmusical\b", words, re.I):
        return "other"
    if re.search(r"\b(regia|drammaturgia|scritto,? (e )?diretto)\b", words, re.I):
        return "play"
    return "concert" if re.search(r"\b(un|ogni|primo) concerto\b", words, re.I) else "other"


def national(reader, today):
    stages = {v["name"]: v["id"] for v in SOURCES[0].venues}

    def one(card):
        link = card.select_one('h3 a[href*="/evento/"]')
        stage = stages.get(text(card.select_one(".wpgb-block-term")))
        if not link or not stage or TALK.search(text(link) + link["href"]):
            return None
        page = reader.page(link["href"])
        if not page:
            return None
        lines = [text(p) for p in page.select(".panel-body p")]
        found = [re.match(r"(\d\d)/(\d\d)/(20\d\d) \d\d:\d\d", line) for line in lines]
        days = [date(int(m[3]), int(m[2]), int(m[1])) for m in found if m]
        shops = {shop(a) for a in page.select('a.fusion-button[href*="vivaticket.com/it/ticket/"]')}
        return show(mixed_case(text(page.h1), text(page)), stage, block(days, today), genre(" ".join(lines)), shops.pop() if len(shops) == 1 else None, link["href"])

    index = reader.page(NATIONAL + "/la-stagione/")
    yield from each(one, index.select(".wpgb-card") if index else [])


def bellini(reader, today):
    def one(entry):
        url, stage = entry
        page = reader.page(url)
        if not page:
            return None
        days = []
        for label in page.select(".mec-next-multiple .mec-date"):
            for d, m, y in re.findall(r"(\d{1,2}) ([A-Za-z]{3})[a-z]* (20\d\d)", text(label)):
                days.append(date(int(y), month(m, "it"), int(d)))
        words = text(page.select_one(".mec-single-event"))
        title = mixed_case(text(page.select_one("h1.mec-single-title")), words)
        kind = genre(words)
        # The house's own label for dance and performance: a director in the credits then makes no play.
        kind = "other" if kind == "play" and url in moving else kind
        return show(title, stage, block(days, today), kind, shop(page.select_one("a.mec-booking-button[href]")), url)

    entries, moving = [], set()
    for path, stage in [("/sala-grande/", "teatro-bellini-napoli"), ("/piccolo-bellini/", "piccolo-bellini-napoli")]:
        index = reader.page(BELLINI + path)
        urls = {}
        for card in index.select(".mec-event-article") if index else []:
            link = card.select_one("h3.mec-event-title a[href]")
            labels = " ".join(text(n) for n in card.select(".mec-labels-normal"))
            if not link or OFF.search(labels) or TALK.search(text(link) + link["href"]):
                continue
            urls[link["href"]] = stage
            if "#dance" in labels:
                moving.add(link["href"])
        entries += list(urls.items())[:MOST]
    runs = list(each(one, entries))
    # Two shows can share one page of the box office, which then is the address of neither.
    count = Counter(r["tickets"] for r in runs)
    yield from (r for r in runs if count[r["tickets"]] == 1)


def diana(reader, today):
    def one(url):
        page = reader.page(url)
        table = page and page.table
        if not table:
            return None
        days = []
        for row in table.select("tr"):
            found = re.search(r"\b(lun|mar|mer|gio|ven|sab|dom)[a-z]*\.? (\d{1,2}) ([a-z]{3,})", text(row).lower())
            if found and month(found[3], "it"):
                days.append(by_weekday(int(found[2]), month(found[3], "it"), WEEK.index(found[1]), today))
        tickets = shop(next((a for a in page.select("a.w-btn[href]") if "acquista online" in text(a).lower()), None))
        # The heading is often the performer, with the title in quotation marks below. The box office's address tells which is sold.
        heading = text(page.select_one("h2.post_title"))
        quoted = next((m[1] for m in (re.fullmatch('[“"](.+)[”"]', text(p)) for p in page.select(".wpb_wrapper p strong")) if m), heading)
        title = heading if key(heading) in key(quoted) else mixed_case(quoted, text(page))
        if not tickets or not any(len(w) > 3 and w in tickets.split("/", 4)[4].replace("-", "") for w in key(title).split("-")):
            return None
        return show(title, "teatro-diana-napoli", block([d for d in days if d], today), genre(text(page.select_one("main") or page)), tickets, url)

    index = reader.page(DIANA + "/abbonamento-palcoscenico/")
    yield from each(one, links(index, DIANA, 'h2.post_title a[href*="/spettacoli_nuovi/"]') if index else [])


def italian_days(words):
    """Every day of "17 - 20 dicembre 2026 e 1 - 10 gennaio 2027". A month or year left out is that of the date after it."""
    marks = re.findall(r"(?<!\d)(\d{1,2})(?!\d)(?:\s+([a-z]{3,}))?(?:\s+(20\d\d))?\s*(-?)", re.sub("[\u2010-\u2015]", "-", words.lower()))
    days, number, year, after = [], None, None, None
    for d, m, y, dash in reversed(marks):
        named = month(m, "it") if m else number
        year = int(y) if y else year and year - ((named or 0) > (number or 0))
        number = named
        if not (number and year):
            return []
        try:
            day = date(year, number, int(d))
        except ValueError:
            return []
        days += [day + timedelta(n) for n in range((after - day).days)] if dash and after else [day]
        after = day
    return days


def troisi(reader, today):
    url = TROISI + "/spettacoli/"
    page = reader.page(url)
    title = performer = days = None
    # One page for the season: a heading with a span (title, then performer), a heading with the dates, a button.
    for node in page.select("h2.elementor-heading-title, a[href*='etes.it/sale/']") if page else []:
        if node.name == "h2" and node.span:
            title, days = text(node.span), None
            performer = text(node)[len(title) :].strip()
        elif node.name == "h2":
            days = days or italian_days(text(node))
        elif title and days:
            tickets = re.sub(r";jsessionid=\w+", "", node["href"])
            # The box office names performer and title in the address, which proves that button and heading belong together.
            sold = set(key(re.sub("%[0-9A-F]{2}", " ", tickets.split("/")[-1])).split("-"))
            if SHOPS.fullmatch(tickets) and not OFF.search(text(node)) and any(len(w) > 4 and w in sold for w in key(title + " " + performer).split("-")):
                found = show(title, "teatro-troisi-napoli", block(days, today), "concert" if "concerto" in sold else "other", tickets, url)
                if found:
                    del found["page"]  # The programme has no page for a single show.
                    yield found
            title = days = None


SOURCES = [
    Source(
        "teatro-di-napoli",
        [
            venue("teatro-mercadante", "Teatro Mercadante", 40.839797, 14.254197, NATIONAL),
            venue("teatro-mercadante-ridotto", "Ridotto del Mercadante", 40.839797, 14.254197, NATIONAL),
            venue("teatro-san-ferdinando", "Teatro San Ferdinando", 40.8572, 14.2636, NATIONAL),
            venue("teatro-san-ferdinando-foyer", "Foyer San Ferdinando", 40.8572, 14.2636, NATIONAL),
        ],
        national,
    ),
    Source(
        "teatro-bellini",
        [
            venue("teatro-bellini-napoli", "Teatro Bellini", 40.851, 14.250835, BELLINI),
            venue("piccolo-bellini-napoli", "Piccolo Bellini", 40.851, 14.250835, BELLINI),
        ],
        bellini,
    ),
    # Coordinates of the entry "Teatro Diana, Via Luca Giordano" in OpenStreetMap: neither the house nor Wikipedia gives any.
    Source("teatro-diana", [venue("teatro-diana-napoli", "Teatro Diana", 40.84309, 14.22841, DIANA)], diana),
    Source("teatro-troisi", [venue("teatro-troisi-napoli", "Teatro Troisi", 40.830897, 14.193581, TROISI)], troisi),
]

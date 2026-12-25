"""Venice: La Fenice and its second house, the Malibran, and the two theatres of Mestre that the promoter DalVivo fills."""

import re
from datetime import date

from .tools import Source, links, month, show, text, venue

ID = "venezia"
TOWN = dict(name="Venezia", country="IT", zone="Europe/Rome", latitude=45.4408, longitude=12.3155, radius=20)

FENICE = "https://www.teatrolafenice.it"
DALVIVO = "https://www.dalvivoeventi.it"

PAGES = {
    "www.teatrolafenice.it": r"https://www\.teatrolafenice\.it(/event/[a-z0-9-]+)?/?",
    "www.dalvivoeventi.it": r"https://www\.dalvivoeventi\.it(/|/spettacoli_view\.asp\?id=\d+)?",
}
TICKETS = {
    "www.teatrolafenice.it": r"https://www\.teatrolafenice\.it/event/[a-z0-9-]+/",
    "www.dalvivoeventi.it": r"https://www\.dalvivoeventi\.it/spettacoli_view\.asp\?id=\d+",
    "www.vivaticket.com": r"https://www\.vivaticket\.com/it/ticket/[a-z0-9-]+/\d+",
    "www.ticketone.it": r"https://www\.ticketone\.it/event/[a-z0-9-]+-\d+/",
}
DELAYS = {}
NOTES = ['Teatro Corso (Mestre): position © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors']

STAGES = {"Teatro La Fenice": "teatro-la-fenice", "Teatro Malibran": "teatro-malibran"}
# Teatro Corso is on the same pages. It needs a confirmed place on the map: then a line here and a venue below are enough.
MESTRE = {"Teatro Toniolo": "teatro-toniolo", "Teatro Corso": "teatro-corso-mestre"}
# The calendar's own labels. Musikàmera is the chamber music society that plays in the same houses.
GENRES = {"opera": "opera", "danza": "dance", "concerti": "concert", "musikàmera": "concert"}


def day(year, number, of_month):
    """None for a misprint such as 31 February, which must not cost the house its other shows."""
    try:
        return date(int(year), int(number or 0), int(of_month))
    except ValueError:
        return None


def italian_days(words):
    """Every "19 Febbraio 2027" in the words."""
    found = re.findall(r"\b(\d{1,2})\s+([a-z]{3,})\s+(20\d\d)\b", words, re.I)
    return [when for d, m, y in found if (when := day(y, month(m, "it"), d))]


def fenice(reader, today):
    calendar = reader.page(FENICE + "/calendario/")
    runs = {}
    for row in calendar.select("[data-sn-calendar-event-link]"):
        label = re.match(r"\w*", text(row.select_one(".category")).lower())[0]
        stage = STAGES.get(text(row.select_one(".place")))
        url = row["data-sn-calendar-event-link"]
        start = re.match(r"(20\d\d)-(\d\d)-(\d\d)", row.get("data-sn-calendar-event-start", ""))
        when = start and day(*start.groups())
        # Some addresses hold odd signs. One of them among the shows would make the whole town invalid.
        if stage and label in GENRES and when and re.fullmatch(TICKETS["www.teatrolafenice.it"], url):
            run = runs.setdefault(url, (row.get("data-sn-calendar-event-title"), stage, GENRES[label], []))
            run[3].append(when)
    for url, (title, stage, genre, days) in runs.items():
        # Evenings with drinks or dinner and the performances for the young repeat a production that has its own page.
        if max(days) < today or re.search(r"cocktail|& cena\b|under[ -]?\d\d", f"{url} {title}", re.I):
            continue
        page = reader.page(url)
        if not page:
            continue
        sale, schools = [], 0
        for line in page.select(".sn_intro_show_list_items_i"):
            button = text(line.select_one(".btn")).upper()
            schools += "SCUOLE" in button
            if button == "ACQUISTA" and line.get("href"):
                sale += italian_days(text(line.select_one(".date")))
        # Children's operas carry the same label as the others. The page says so, or most of its dates are for schools.
        if schools > len(sale) or re.search(r"\bper bambini\b", text(page).split("I prossimi eventi")[0], re.I):
            continue
        # The buttons sell one evening each, so the show's page is the address for the run. Evenings gone by only give its first day.
        yield show(title, stage, sale and sale + [d for d in days if d < today], genre, url, url)


def dalvivo(reader, today):
    queue, seen, shows = [DALVIVO + "/"], set(), {}
    while queue and len(seen) < 12:
        url = queue.pop(0)
        seen.add(url)
        index = reader.page(url)
        if not index:
            continue
        queue += [u for u in links(index, DALVIVO + "/", "a[href^='?pg=']") if u not in seen and u not in queue]
        for item in index.select(".item"):
            name = item.select_one("a.artist[href]")
            number = name and re.search(r"spettacoli_view\.asp\?id=(\d+)", name["href"])
            place = re.match(r"Mestre (\D+?) (?:lun|mar|mer|gio|ven|sab|dom)", text(item.select_one(".item_date")))
            if number and place and place[1] in MESTRE:
                # The artist's name is in capitals everywhere but beside the picture.
                picture = item.select_one("img[alt]")
                shows[number[1]] = picture and picture["alt"].strip() or text(name), text(item.select_one("a.show"))
    for number, (artist, title) in shows.items():
        url = f"{DALVIVO}/spettacoli_view.asp?id={number}"
        page = reader.page(url)
        head = page and page.select_one(".show_head .title h2")
        if not head or re.search(r"\b(annullat|rinviat|esaurit|sold.?out)", text(page.select_one(".show_head")), re.I):
            continue
        stage = next((v for name, v in MESTRE.items() if text(head).startswith("Mestre - " + name)), None)
        shops = links(page, url, ".ticketbuy_link a[href]")
        for host in ("www.vivaticket.com", "www.ticketone.it"):
            own = [u.split("?")[0] for u in shops if re.fullmatch(TICKETS[host], u.split("?")[0])]
            if own:
                break
        # Two links of one seller are two evenings: then the show's page, which has both.
        tickets = own[0] if len(own) == 1 else url if own else None
        words = title.lower()
        genre = "musical" if "musical" in words else "concert" if "tribute band" in words else "other"
        yield show(f"{artist}: {title}".replace("`", "’"), stage, italian_days(text(head)), genre, tickets, url)


SOURCES = [
    Source(
        "fenice",
        [
            venue("teatro-la-fenice", "Teatro La Fenice", 45.4337, 12.3339, FENICE),
            venue("teatro-malibran", "Teatro Malibran", 45.438993, 12.338162, FENICE),
        ],
        fenice,
    ),
    Source(
        "dalvivo",
        [venue("teatro-toniolo", "Teatro Toniolo", 45.49349, 12.23947, DALVIVO, "Mestre"), venue("teatro-corso-mestre", "Teatro Corso", 45.4904, 12.2441, DALVIVO, "Mestre")],
        dalvivo,
    ),
]

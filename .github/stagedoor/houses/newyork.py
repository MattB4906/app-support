"""New York: houses that the app's list of Broadway theatres does not have, or knows only from the opening night on."""

import json
import re
from datetime import date

from .tools import Source, english_range, links, local_day, month, show, text, venue

ID = "new-york"
# The app joins these entries with its Broadway list by the name of the town, so it stays "New York".
TOWN = dict(name="New York", country="US", zone="America/New_York", latitude=40.759, longitude=-73.986, radius=25)

CENTER = "https://www.nycitycenter.org"
SECOND = "https://2st.com"
BALLET = "https://www.nycballet.com"
LAMAMA = "https://lamama.org"
PLAYWRIGHTS = "https://www.playwrightshorizons.org"
WORKSHOP = "https://www.nytw.org"
VINEYARD = "https://vineyardtheatre.org"
MCC = "https://mcctheater.org"

PAGES = {
    "www.nycitycenter.org": r"https://www\.nycitycenter\.org(/events/[a-z0-9-]+)?/?",
    "2st.com": r"https://2st\.com(/shows/[a-z0-9-]+)?/?",
    "www.nycballet.com": r"https://www\.nycballet\.com(/season-and-tickets/[a-z0-9-]+/[a-z0-9-]+)?/?",
    "lamama.org": r"https://lamama\.org(/[a-z0-9-]+)?/?",
    "www.playwrightshorizons.org": r"https://www\.playwrightshorizons\.org(/shows/production-history/\d{4}s/\d{4}/[a-z0-9-]+)?/?",
    "www.nytw.org": r"https://www\.nytw\.org(/show/[a-z0-9-]+)?/?",
    "vineyardtheatre.org": r"https://vineyardtheatre\.org(/shows/[a-z0-9-]+)?/?",
    "mcctheater.org": r"https://mcctheater\.org(/tix/[a-z0-9-]+)?/?",
}
TICKETS = {
    "my.nycitycenter.org": r"https://my\.nycitycenter\.org/(production|syos/performance)/\d+",
    "www.nycitycenter.org": r"https://www\.nycitycenter\.org/events/[a-z0-9-]+",
    "cart.2st.com": r"https://cart\.2st\.com/(events/\d+\?view=calendar|\d+/\d+)",
    "www.nycballet.com": r"https://www\.nycballet\.com/season-and-tickets/[a-z0-9-]+/[a-z0-9-]+#performance-dates-\d+",
    # The number is La MaMa.
    "ci.ovationtix.com": r"https://ci\.ovationtix\.com/42/production/\d+",
    "my.playwrightshorizons.org": r"https://my\.playwrightshorizons\.org/events/[a-z0-9,-]+",
    "www.nytw.org": r"https://www\.nytw\.org/show/[a-z0-9-]+/tickets/(\d+/)?",
    "purchase.nytw.org": r"https://purchase\.nytw\.org/EventAvailability\?EventId=\d+",
    "boxoffice.vineyardtheatre.org": r"https://boxoffice\.vineyardtheatre\.org/EventAvailability\?EventId=\d+",
    "mcctheater.org": r"https://mcctheater\.org/tix/[a-z0-9-]+/#book",
}
DELAYS = {}
NOTES = []

STAGES = {"mainstage": "new-york-city-center", "stage-i": "new-york-city-center-stage-i", "stage-ii": "new-york-city-center-stage-ii"}
DANCE = re.compile(r"\b(danc(e|es|ing)|ballet|ndt|flamenco|ailey|choreograph\w+)\b", re.I)


def each(read_one, entries):
    """One damaged card or page costs only its own show, not the rest of the house."""
    for entry in entries:
        try:
            run = read_one(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one entry skipped, {type(error).__name__} {error}")
            continue
        yield run


def city_center(reader, today):
    def one(url):
        # Appeals, benefits and studio talks stand among the shows.
        if re.search(r"/events/(ignite|.*(studio-5|against-cancer|gala|benefit))", url):
            return None
        page = reader.page(url)
        data = page and page.select_one('script[type="application/ld+json"]')
        event = data and next((n for n in json.loads(data.string).get("@graph", []) if n.get("@id", "").endswith("#event")), None)
        if not event:
            return None
        stage = STAGES.get(event["location"]["@id"].split("/")[-1].split("#")[0])
        if not stage:
            return None
        days = [local_day(event[k], TOWN["zone"]) for k in ("startDate", "endDate")]
        box = page.select_one("a[href*='my.nycitycenter.org/production/']")
        if not box and days[0] == days[1]:
            # The plan of the seats belongs to one performance, so it stands only for a show of one evening.
            box = page.select_one("a[href*='my.nycitycenter.org/syos/performance/']")
        # Without a page at the box office this button opens the dates on the show's own page. The empty list for them stands on every page.
        tickets = box["href"].split("?")[0] if box else url if page.select_one("book-button[event-id]") else None
        series = text(page.select_one(".event-header"))
        genre = "dance" if DANCE.search(event["name"] + " " + url) else "musical" if "encores" in series.lower() else "play" if stage != "new-york-city-center" else "other"
        return show(event["name"], stage, days, genre, tickets, url)

    index = reader.page(CENTER + "/tickets")
    yield from each(one, links(index, CENTER, "a.event-item[href^='/events/']"))


def second_stage(reader, today):
    def one(url):
        if not re.fullmatch(r"https://2st\.com/shows/[a-z0-9-]+", url) or "season" in url:
            return None
        page = reader.page(url)
        if not page:
            return None
        days, single = [], None
        for calendar in page.select("[data-calendar][data-link]"):
            named = re.search(r"#calendar-(\w+)-(20\d\d)", calendar["data-link"])
            inside = 0
            for cell in calendar.select(".row.dates > div") if named else []:
                number = text(cell.span)
                # The sheet begins and ends with days of the months beside it.
                inside += number in ("1", "01")
                sale = cell.select_one("a[href*='cart.2st.com']")
                if sale and inside == 1 and number.isdigit():
                    days.append(date(int(named[2]), month(named[1], "en"), int(number)))
                    single = single or sale["href"]
        whole = page.select_one("a[href*='cart.2st.com/events/']")
        number = whole and re.search(r"/events/(\d+)", whole["href"])
        part = single and re.search(r"cart\.2st\.com/(\d+/\d+)", single)
        tickets = f"https://cart.2st.com/events/{number[1]}?view=calendar" if number else f"https://cart.2st.com/{part[1]}" if part else None
        words = text(page)
        place = words[words.find("WHERE") :][:120]
        house = "hayes-theater" if "Hayes" in place else "irene-diamond-stage" if "Diamond" in place else None
        if not house:
            return None
        genre = "musical" if re.search(r"\bmusical\b", words[:3000], re.I) else "play"
        return show(MENU.get(url.split("/")[-1]) or titled(text(page.h1)), house, days, genre, tickets, url)

    home = reader.page(SECOND + "/")
    yield from each(one, links(home, SECOND, "a[href*='/shows/']"))


MENU = {"how-to-roll-a-blunt": "how to roll a blunt"}


def titled(words):
    """The page writes its titles in capitals."""
    small = {"a", "an", "and", "of", "the", "to", "in", "on", "for", "or"}
    if not words.isupper():
        return words
    parts = words.lower().split()
    return " ".join(w if i and w in small else w[:1].upper() + w[1:] for i, w in enumerate(parts))


def ballet(reader, today):
    def nutcracker(url):
        page = reader.page(url)
        sale = page and page.select_one("a[href^='#performance-dates-']")
        days = english_range(text(page.select_one(".program-header__date"))) if sale else []
        return show("George Balanchine’s The Nutcracker", "david-h-koch-theater", days, "dance", sale and url + sale["href"], url)

    def one(line):
        card = line.parent
        link = card.select_one("a[href^='/season-and-tickets/']")
        if not link or re.search(r"gala|sensory|family", link["href"]):
            return None
        url, current, days = BALLET + link["href"], None, []
        for word in re.findall(r"[A-Za-z]{3,}|\d{1,2}", text(line)):
            if word.isdigit():
                if current:
                    days.append(date(int(heading[0]), current, int(word)))
            else:
                # "mat" and "eve" stand between the days.
                current = month(word, "en") or current
        page = reader.page(url)
        sale = page and page.select_one("a[href^='#performance-dates-']")
        return show(text(card.select_one(".season-item__title")), "david-h-koch-theater", days, "dance", sale and url + sale["href"], url)

    yield from each(nutcracker, [BALLET + "/season-and-tickets/george-balanchines-the-nutcracker/george-balanchines-the-nutcracker"])
    seasons = [f"winter-{today.year + (today.month > 3)}", f"spring-{today.year + (today.month > 6)}", f"fall-{today.year + (today.month > 11)}"]
    for season in seasons:
        index = reader.page(f"{BALLET}/season-and-tickets/{season}")
        heading = index and re.search(r"20\d\d", text(index.h1))
        yield from each(one, index.select(".season-item__date") if heading else [])


def show_links(index, base):
    """The pages of single shows that an index page links to."""
    form = PAGES[base.split("/")[2]]
    found = links(index, base + "/") if index else []
    return [url for url in found if url.strip("/") != base and re.fullmatch(form, url)]


def shop_link(page, selector):
    """The first button that leads to the sale of this one show. Others lead to memberships, newsletters or another house's shop."""
    for button in page.select(selector):
        event = re.match(r"(https://[a-z.]+/EventAvailability\?)(?:.*&)?(EventId=\d+)", button["href"])
        url = event[1] + event[2] if event else button["href"]
        if re.fullmatch(TICKETS.get(url.split("/")[2] if url.startswith("https://") else "", "-"), url):
            return url
    return None


def staged(title, words):
    """These companies stage plays, unless the page calls this very title a musical. The biographies below name many others."""
    title, words = (w.replace("’", "'") for w in (title, words))
    return "musical" if re.search(re.escape(title) + r"\W[^.]{0,120}\bmusical\b", words, re.I) else "play"


def la_mama(reader, today):
    def one(card):
        title, words = text(card.h4), text(card)
        # Children's shows, talks on the history of the house, and one evening that calls itself half a talk.
        if re.search(r"\bkids\b|chronicles", title, re.I) or "performance-talk" in words:
            return None
        url = next((u for u in links(card, LAMAMA) if re.fullmatch(PAGES["lamama.org"], u)), None)
        lines = card.select("ul.elementor-post-info li")
        genre = "play" if re.search(r"\bis a play\b", words) else "dance" if re.search(r"\bDancers\b|choreograph", words) else "other"
        # Festivals link to the whole shop only and drop out here.
        return show(title, "la-mama", english_range(text(lines[-1])) if lines else [], genre, shop_link(card, "a[href*='/42/production/']"), url)

    yield from each(one, reader.page(LAMAMA + "/now-playing/").select(".e-loop-item"))


def playwrights(reader, today):
    def one(url):
        page = reader.page(url)
        head = page and page.select_one(".event-header")
        if not head:
            return None
        title = text(page.h1)
        genre = staged(title, text(page))
        if genre == "play" and "Written" not in text(head):
            genre = "other"
        days = english_range(text(head.select_one(".event-header__date")))
        return show(title, "playwrights-horizons", days, genre, shop_link(head, "a.event-header__button[href]"), url)

    yield from each(one, show_links(reader.page(PLAYWRIGHTS + "/shows"), PLAYWRIGHTS))


def workshop(reader, today):
    def one(url):
        page = reader.page(url)
        if not page:
            return None
        title = text(page.h1)
        days = english_range(text(page.select_one("h4.show_dates:not(.season)")))
        # What lasts one evening is a celebration. What plays in another house is sold by that house.
        if not days or days[0] == days[-1]:
            return None
        return show(title, "new-york-theatre-workshop", days, staged(title, text(page)), shop_link(page, "a.button_tickets[href]"), url)

    yield from each(one, show_links(reader.page(WORKSHOP + "/"), WORKSHOP))


def vineyard(reader, today):
    def one(url):
        page = reader.page(url)
        # The pages write "Performance Dates" and "Performance dates".
        facts = {text(t).lower(): text(t.find_next("dd")) for t in page.select("dt")} if page else {}
        if "Vineyard Theatre" not in facts.get("venue", ""):
            return None
        title = titled(text(page.h1))
        days = english_range(facts.get("performance dates", ""))
        return show(title, "vineyard-theatre", days, staged(title, text(page)), shop_link(page, "a.new-show__ticket[href]"), url)

    yield from each(one, show_links(reader.page(VINEYARD + "/showsevents/"), VINEYARD))


def mcc(reader, today):
    def one(url):
        page = reader.page(url)
        name = page and page.select_one("meta[property='og:title']")
        # Shows in another house have another address below this word.
        if not name or not re.search(r"LOCATION.{0,120}\b511 W 52", text(page)):
            return None
        title = titled(name["content"].split(" | ")[0].strip())
        days = english_range(text(page.select_one("time.c-show-masthead__date")))
        return show(title, "mcc-theater", days, staged(title, text(page)), shop_link(page, "a.c-btn--book[href]"), url)

    yield from each(one, show_links(reader.page(MCC + "/tix/"), MCC))


SOURCES = [
    Source(
        "city-center",
        [
            venue("new-york-city-center", "New York City Center", 40.7639, -73.9794, CENTER),
            venue("new-york-city-center-stage-i", "New York City Center Stage I", 40.7639, -73.9794, CENTER),
            venue("new-york-city-center-stage-ii", "New York City Center Stage II", 40.7639, -73.9794, CENTER),
        ],
        city_center,
    ),
    Source(
        "second-stage",
        [
            venue("hayes-theater", "Hayes Theater", 40.7579, -73.9878, SECOND),
            venue("irene-diamond-stage", "Irene Diamond Stage at Signature Center", 40.7590, -73.9941, SECOND),
        ],
        second_stage,
    ),
    Source("city-ballet", [venue("david-h-koch-theater", "David H. Koch Theater", 40.7719, -73.9836, BALLET)], ballet),
    Source("la-mama", [venue("la-mama", "La MaMa", 40.7266, -73.9901, LAMAMA)], la_mama),
    Source("playwrights-horizons", [venue("playwrights-horizons", "Playwrights Horizons", 40.7586, -73.9936, PLAYWRIGHTS)], playwrights),
    Source("theatre-workshop", [venue("new-york-theatre-workshop", "New York Theatre Workshop", 40.7267, -73.9900, WORKSHOP)], workshop),
    Source("vineyard-theatre", [venue("vineyard-theatre", "Vineyard Theatre", 40.7348, -73.9888, VINEYARD)], vineyard),
    Source("mcc-theater", [venue("mcc-theater", "MCC Theater", 40.7663, -73.9916, MCC)], mcc),
]

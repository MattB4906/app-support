"""Hamburg: the State Opera with its ballet, the Schauspielhaus, the Komödie Winterhuder Fährhaus and the St. Pauli Theater.

The Hamburger Kammerspiele are left out: their imprint forbids commercial use and processing of the site's texts.
"""

import re
from collections import defaultdict
from datetime import date

from .tools import Source, links, month, show, text, venue

ID = "hamburg"
TOWN = dict(name="Hamburg", country="DE", zone="Europe/Berlin", latitude=53.5511, longitude=9.9937, radius=25)

OPERA = "https://www.die-hamburgische-staatsoper.de"
BALLET = "https://hamburgballett.die-hamburgische-staatsoper.de"
DRAMA = "https://schauspielhaus.de"
COMEDY = "https://komoedie-hamburg.de"
PAULI = "https://www.st-pauli-theater.de"

PAGES = {
    "www.die-hamburgische-staatsoper.de": r"https://www\.die-hamburgische-staatsoper\.de(/de/programm/oper/\d+-[a-z0-9-]+)?/?",
    "hamburgballett.die-hamburgische-staatsoper.de": r"https://hamburgballett\.die-hamburgische-staatsoper\.de(/de/programm/ballett/\d+-[a-z0-9-]+)?/?",
    # Some addresses of the house are written with an umlaut.
    "schauspielhaus.de": r"https://schauspielhaus\.de(/st(ue|%C3%BC)cke/[a-z0-9-]+)?/?",
    "komoedie-hamburg.de": r"https://komoedie-hamburg\.de(/komoedie(n|-extra)/[a-z0-9-]+)?/?",
    "www.st-pauli-theater.de": r"https://www\.st-pauli-theater\.de(/programm/[a-z0-9-]+)?/?",
}
# The opera and the Schauspielhaus sell each evening at its own address. All of them stand on the page of the production.
TICKETS = {
    "www.die-hamburgische-staatsoper.de": r"https://www\.die-hamburgische-staatsoper\.de/de/programm/oper/\d+-[a-z0-9-]+",
    "hamburgballett.die-hamburgische-staatsoper.de": r"https://hamburgballett\.die-hamburgische-staatsoper\.de/de/programm/ballett/\d+-[a-z0-9-]+",
    "schauspielhaus.de": r"https://schauspielhaus\.de/st(ue|%C3%BC)cke/[a-z0-9-]+",
    "shop.komoedie-hamburg.de": r"https://shop\.komoedie-hamburg\.de/de/produktion/[0-9a-f-]{36}/\d+",
    "tickets.st-pauli-theater.de": r"https://tickets\.st-pauli-theater\.de/webshop/webticket/shop\?production=\d+",
}
DELAYS = {}
NOTES = []

STAGES = {
    "SchauSpielHaus": "deutsches-schauspielhaus",
    "MalerSaal": "deutsches-schauspielhaus-malersaal",
    "RangFoyer": "deutsches-schauspielhaus-rangfoyer",
}

# Readings, talks and the like, by the words of the title and the line below it. A "Nachgespräch" only follows a performance.
ASIDE = re.compile(r"lesung|\bliest\b|\blesen\b|(?<!nach)gespräch|\btalk\b|podcast|werkstatt|meet the artists|poetry slam|ballettschule", re.I)


def clean(node):
    """Long German words carry invisible hyphens."""
    return text(node).replace("\u00ad", "")


def each(read_one, entries):
    """One damaged entry or page costs only itself, not the rest of the house."""
    for entry in entries:
        try:
            run = read_one(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one entry skipped, {type(error).__name__} {error}")
            continue
        yield run


def shop(page, selector):
    """The first button that leads to the sale of this one production."""
    for button in page.select(selector) if page else []:
        host = button["href"].split("/")[2] if button["href"].startswith("https://") else ""
        if re.fullmatch(TICKETS.get(host, "-"), button["href"]):
            return button["href"]
    return None


def opera(reader, today):
    runs = {}

    def note(event):
        link, hall = event.select_one(".event__title a[href]"), clean(event.select_one(".event__location"))
        stage = "hamburgische-staatsoper" if "Großes Haus" in hall else "hamburgische-staatsoper-opera-stabile" if "opera stabile" in hall else None
        if not link or not stage or not hall.startswith("Staatsoper") or event.get("data-ticket-status") == "canceled":
            return
        age = re.search(r"\bab (\d+) Jahre", clean(event), re.I)
        if ASIDE.search(clean(link) + " " + clean(event.select_one(".event__subtitle"))) or age and int(age[1]) < 8:
            return
        day = date.fromisoformat(event.find_parent(attrs={"data-day": True})["data-day"])
        run = runs.setdefault((link["href"], stage), dict(title=clean(link), label=clean(event.select_one(".event__category")), days=[], sale=False))
        run["days"].append(day)
        run["sale"] |= bool(event.select_one("a[href*='/webticket/shop?event=']"))

    def one(entry):
        (path, stage), run = entry
        genre = {"Oper": "opera", "Ballett": "dance"}.get(run["label"])
        if not genre or not run["sale"]:
            return None
        # The pages of the ballet are kept on its own host.
        url = (BALLET if genre == "dance" else OPERA) + path
        page = reader.page(url)
        if not page or not page.select_one("a[href*='/webticket/shop?event=']"):
            return None
        title = run["title"]
        if title.isupper():
            # The text below often writes the same title in small letters.
            forms = re.findall(re.escape(title), clean(page.body), re.I)
            title = next((f for f in forms if f[0].isupper() and not f.isupper()), title)
        return show(title, stage, run["days"], genre, url, url)

    list(each(note, reader.page(OPERA + "/de/kalender").select(".cal__day[data-day] .block--event--main")))
    yield from each(one, runs.items())


def drama(reader, today):
    months, runs = [f"{today.year + (today.month + n - 1) // 12}-{(today.month + n - 1) % 12 + 1:02}" for n in range(9)], {}

    def note(entry):
        name, row = entry
        link, facts = row.select_one("a.list-row-item__main-link"), text(row.select_one(".list-row-item__main-info"))
        halls = [part.strip() for part in facts.split("/")]
        stage = next((id for hall, id in STAGES.items() if hall in halls), None)
        day = re.fullmatch(r"(\d\d)/(\d\d)", row.select_one("[data-taiko-date]")["data-taiko-date"])
        if not stage or not day or int(day[2]) != int(name[5:]) or re.search(r"abgesagt|entfällt|fällt aus|verschoben", text(row), re.I):
            return
        day = date(int(name[:4]), int(day[2]), int(day[1]))
        run = runs.setdefault((link["href"], stage), dict(title=text(link), words="", days=[], sale=False))
        run["words"] += f" {facts} {text(row.select_one('.list-row-item__info-content'))}"
        run["days"].append(day)
        run["sale"] |= bool(row.select_one("a[href*='/sh/buyingflow/tickets/']"))

    def one(entry):
        (path, stage), run = entry
        # "Zur Person" puts famous television interviews on the stage, with actors. Other conversations are talks.
        if not run["sale"] or ASIDE.search(run["title"] + run["words"]) and not run["title"].startswith("Zur Person"):
            return None
        url = DRAMA + path
        page = reader.page(url)
        if not page or not page.select_one(".termindarstellung__list-item a[href*='/sh/buyingflow/tickets/']"):
            return None
        return show(run["title"], stage, run["days"], "other" if "Gastspiel" in run["words"] else "play", url, url)

    for name in months:
        page = reader.page(f"{DRAMA}/spielplan?schedule%5B0%5D=month%3A{name}")
        chosen = page and page.select_one("option[selected][value^='month:']")
        # The year stands only here. An unknown month would show the present one.
        if chosen and chosen["value"] == "month:" + name:
            list(each(note, [(name, row) for row in page.select(".list-row-item:has(a.list-row-item__main-link)")]))
    yield from each(one, runs.items())


def comedy(reader, today):
    days, titles = defaultdict(list), {}

    def note(row):
        # Shows for families have an address of another form.
        link = row.select_one("a[href^='/komoedien/'], a[href^='/komoedie-extra/']")
        if link:
            day = date.fromisoformat(row.find_parent(attrs={"data-date": True})["data-date"])
            days[link["href"]].append(day)
            titles[link["href"]] = text(row.select_one(".fw-bold"))

    def one(entry):
        path, dates = entry
        if max(dates) < today or ASIDE.search(titles[path]):
            return None
        page = reader.page(COMEDY + path)
        words = text(page and page.main)
        if "/komoedien/" in path:
            genre = "musical" if re.search(r"Musikalische Komödie|\bdieses Musical\b", words) else "play"
        # Guests for one night: many are actors or authors with a book.
        elif ASIDE.search(words) or re.search(r"literarisch|Erzählungen|Alltagsgeschichten|Moderation:", words):
            return None
        else:
            genre = "concert" if "konzert" in titles[path].lower() else "other"
        return show(titles[path], "komoedie-winterhuder-faehrhaus", dates, genre, shop(page, "a[href*='/produktion/']"), COMEDY + path)

    list(each(note, reader.page(COMEDY + "/").select(".js-day-detail-data[data-date] .calendar-detail-item")))
    yield from each(one, days.items())


def german_days(words, today):
    """"27. Februar bis 7. März 2027", "20. und 21. Januar 2027" or "19. Mai 2027". The year stands at the end only."""
    days, later, year = [], None, None
    for opening, number, word, written in reversed(re.findall(r"(\bab\s+)?\b(\d{1,2})\.\s*([^\W\d]+)?\s*(20\d\d)?", words + " ")):
        # "und" and "bis" stand where a name of a month can be missing.
        current = month(word, "de") or later
        year = int(written) if written else year
        if not year or not current:
            return []
        if later and current > later and not written:
            year -= 1
        # What begins with "ab" and names no last day is left out, but its year counts for the days before it.
        if not opening or later:
            days.append(date(year, current, int(number)))
        later = current
    # "bis 14. März 2027" alone is a run that has begun.
    return days + [today] if days and re.match(r"bis\b", words) and max(days) >= today else days


def pauli(reader, today):
    def one(card):
        title, url = text(card.select_one("h3")), card["href"]
        if not title or not re.fullmatch(PAGES["www.st-pauli-theater.de"], url) or ASIDE.search(text(card)):
            return None
        page = reader.page(url)
        words = text(page and page.select_one(".post-content"))
        # Also out: evenings in the Elbphilharmonie, a singing class and the talks of the Literaturhaus.
        if re.search(r"\bliest\b|\blesen aus\b|Für Kinder|Veranstaltungsort Elb|Fortbildung|Literaturhaus", words):
            return None
        days = german_days(text(card.select_one(".t-entry-cf-detail-home-date")), today)
        return show(title, "st-pauli-theater", days, pauli_genre(words), shop(page, "a[href*='production=']"), url)

    yield from each(one, reader.page(PAULI + "/").select("a[href*='/programm/']"))


def pauli_genre(words):
    """No label here: the first lines say what it is, and a play names its director."""
    for word, genre in (("Musical", "musical"), ("Opern", "opera"), ("Tanzensemble", "dance")):
        if word in words[:700]:
            return genre
    return "play" if re.search(r"\bRegie( und \w+)?:", words) else "other"


SOURCES = [
    Source(
        "staatsoper",
        [
            venue("hamburgische-staatsoper", "Hamburgische Staatsoper", 53.5567, 9.9889, OPERA),
            venue("hamburgische-staatsoper-opera-stabile", "Hamburgische Staatsoper, opera stabile", 53.5567, 9.9889, OPERA),
        ],
        opera,
    ),
    Source(
        "schauspielhaus",
        [
            venue("deutsches-schauspielhaus", "Deutsches Schauspielhaus", 53.5543, 10.0089, DRAMA),
            venue("deutsches-schauspielhaus-malersaal", "Deutsches Schauspielhaus, MalerSaal", 53.5543, 10.0089, DRAMA),
            venue("deutsches-schauspielhaus-rangfoyer", "Deutsches Schauspielhaus, RangFoyer", 53.5543, 10.0089, DRAMA),
        ],
        drama,
    ),
    Source("komoedie", [venue("komoedie-winterhuder-faehrhaus", "Komödie Winterhuder Fährhaus", 53.5938, 9.9941, COMEDY)], comedy),
    Source("st-pauli-theater", [venue("st-pauli-theater", "St. Pauli Theater", 53.5492, 9.9634, PAULI)], pauli),
]

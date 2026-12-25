"""Bologna: Arena del Sole with Teatro delle Moline, EuropAuditorium and Teatro Celebrazioni."""

import re
from calendar import monthrange
from datetime import date, timedelta

from .tools import Source, month, show, text, venue

ID = "bologna"
TOWN = dict(name="Bologna", country="IT", zone="Europe/Rome", latitude=44.4949, longitude=11.3426, radius=25)

ERT = "https://bologna.emiliaromagnateatro.com"
EUROPA = "https://teatroeuropa.it"
CELEBRAZIONI = "https://teatrocelebrazioni.it"

# The addresses of the shows at the two last houses follow no fixed order of words, but each has a number in it.
PAGES = {
    "bologna.emiliaromagnateatro.com": r"https://bologna\.emiliaromagnateatro\.com(/spettacolo/[a-z0-9-]+)?/?",
    "teatroeuropa.it": r"https://teatroeuropa\.it(/[a-z_-]*[0-9][a-z0-9_-]*)?/?",
    "teatrocelebrazioni.it": r"https://teatrocelebrazioni\.it(/[a-z_-]*[0-9][a-z0-9_-]*)?/?",
}
TICKETS = {
    host: rf"https://{re.escape(host)}/it/event/[a-z0-9-]+/\d+"
    for host in ("emiliaromagnateatro.vivaticket.it", "teatroeuropa.vivaticket.it", "teatrocelebrazioni.vivaticket.it")
}
DELAYS = {}
NOTES = []
# With robots.txt and the pages of two seasons this makes 60 requests to one host.
MOST = 57
AHEAD = timedelta(days=240)

MONTH = re.compile(r"gen(naio)?|feb(braio)?|mar(zo)?|apr(ile)?|mag(gio)?|giu(gno)?|lug(lio)?|ago(sto)?|set(tembre)?|ott(obre)?|nov(embre)?|dic(embre)?", re.I)
# Talks and small children's shows carry no label at Teatro Celebrazioni, so their speakers and characters are named here.
SKIP = re.compile(
    r"\b(recalcati|bruzzone|lumera|schettini|carofiglio|calloni williams|massimo giannini|crepet|gianluca gotto|"
    r"conferenza|lectio|conversazione teatrale|winx|lucilla|gruffalò|un teatro da favola|kids|annullat[oa])\b",
    re.I,
)
DANCE = re.compile(r"\bdanza (classica|contemporanea)\b|\bdance (company|theatre)\b|\bballet\b", re.I)
CONCERT = re.compile(r"\bun concerto\b|\bconcerto a favore\b|\btribut[eo]\b|\bsymphony orchestra\b", re.I)
COMEDY = re.compile(r"\b(una|questa) commedia\b(?! (musicale|umana))", re.I)
# A line of dates: "Dal 7 al 9 maggio 2027 feriali ore 21.00", "Venerdì 9 aprile 2027 ore 21.00", "14 e 15 aprile 2027".
DATED = re.compile(r"(dal\b|dall\W|\d|(lune|marte|mercole|giove|vener)dì|sabato|domenica)", re.I)
# "Si comunica che le date del 12 e del 13 gennaio 2027 sono sold out"
SOLD_OUT = re.compile(r"\bdat[ae] del(?:l\W)?(.{1,80}?)(?:è|sono) (?:sold.?out|esaurit[ae])", re.I)


def each(entries, read_one):
    """One damaged card must not cost the house its other shows."""
    for entry in entries:
        try:
            run = read_one(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print(f"::warning::{read_one.__qualname__.split('.')[0]}: one card skipped, {type(error).__name__} {error}")
            continue
        if run:
            yield run


def seasons(today):
    """The first years of the seasons on sale. The next one is announced from May on; until then its page is missing."""
    return [today.year] if today.month > 7 else [today.year - 1] + [today.year] * (today.month > 4)


def dates(words):
    """Every day in "29 e 30 dicembre 2026 2 e 3 gennaio 2027 ore 21.00". Days without a month, or months without a later year, do not count."""
    words = re.sub(r"\d{1,2}[.:]\d\d", " ", words)
    found, days, waiting = [], [], []
    for word in re.findall(r"\b20\d\d\b|\b\d\d?\b|[^\W\d_]+", words):
        if re.fullmatch(r"20\d\d", word):
            for day, number in waiting:
                # A slip like "31 aprile" loses that day, not the whole house.
                if 0 < day <= monthrange(int(word), number)[1]:
                    found.append(date(int(word) - (number > waiting[-1][1]), number, day))
            days, waiting = [], []
        elif word.isdigit():
            days.append(int(word))
        elif MONTH.fullmatch(word):
            waiting += [(day, month(word, "it")) for day in days]
            days = []
    return found


def on_sale(blocks):
    """The days in the lines of dates, without those that the page calls sold out."""
    days = [d for b in blocks if DATED.match(b) for d in dates(b)]
    gone = {d for b in blocks for words in SOLD_OUT.findall(b) for d in dates(words)}
    if gone and any(re.match(r"dal", b, re.I) for b in blocks if dates(b)):
        # "Dal 12 al 14" names only its ends.
        days = [min(days) + timedelta(days=n) for n in range((max(days) - min(days)).days + 1)]
    return [d for d in days if d not in gone]


def ticket(page, selector):
    """The first address at the house's own shop that is one show."""
    for link in page.select(selector):
        # Some links end in written-out spaces.
        url = link["href"].replace("%20", " ").split("?")[0].split("#")[0].strip().rstrip("/")
        if any(re.fullmatch(form, url) for form in TICKETS.values()):
            return url
    return None


def arena(reader, today):
    def dated(card):
        place = text(card.select_one(".place"))
        # "Altri spazi" are rooms elsewhere, without a ticket page.
        house = "arena-del-sole" if "Arena del Sole" in place else "teatro-delle-moline" if "Moline" in place else None
        days = [date(int(y), int(m), int(d)) for d, m, y in re.findall(r"(\d\d)/(\d\d)/(20\d\d)", text(card.select_one(".date")))]
        url = card.select_one("a[href*='/spettacolo/']")["href"]
        if house and days and max(days) >= today and min(days) <= today + AHEAD and re.fullmatch(PAGES[ERT[8:]], url):
            return min(days), url, house, days, card
        return None

    def run(entry):
        _, url, house, days, card = entry
        # Below the credits stand other shows that one may like.
        words = text(reader.page(url)).split("Se ti piace")[0]
        return show(text(card.h2), house, days, arena_genre(words), ticket(card, ".buy a[href]"), url)

    indexes = [reader.page(f"{ERT}/la-stagione-{year}-{year + 1}/") for year in seasons(today)]
    cards = [card for index in indexes if index for card in index.select(".showLoop")]
    yield from each(sorted(each(cards, dated), key=lambda c: c[0])[:MOST], run)


def arena_genre(words):
    """The house gives no genre. Its credits name a choreographer first for dance, and a director or an author for a play."""
    credits = words.split("Dati artistici")[-1] if "Dati artistici" in words else ""
    if "paesaggi della danza" in words or re.search(r"\bcoreografia\b", credits[:60]):
        return "dance"
    if re.search(r"\b(clownerie|performance)\b", words) or not re.search(r"\b(regia|regista|dramm?aturg\w+|scritto da|traduzione|di e con)\b", credits):
        return "other"
    return "play"


def programme(site, path, house):
    """EuropAuditorium and Teatro Celebrazioni share one owner and one form of page."""

    def read(reader, today):
        def dated(link):
            card = link.find_parent("article")
            # The dates stand below the title. Without a year there they are read on the show's own page.
            days = dates(list(link.stripped_strings)[-1]) or [today]
            if max(days) < today or min(days) > today + AHEAD or not re.fullmatch(PAGES[site[8:]], link["href"]):
                return None
            # "Parola" is the house's label for talks.
            if "category-parola" in card["class"] or SKIP.search(text(card)):
                return None
            return min(days), link["href"], card

        def run(entry):
            _, url, card = entry
            page = reader.page(url)
            head = page and page.select_one(".et_pb_text_0 .et_pb_text_inner")
            sale = head and ticket(page, "a.et_pb_button[href]")
            if not sale:
                return None
            blocks = [text(b) for b in page.select(".et_pb_text")]
            genre = house_genre(card["class"], text(head), " ".join(blocks))
            title = text(head.select_one("strong, b"))
            if genre == "concert":
                title = with_artist(next(card.h2.stripped_strings), title, " ".join(blocks))
            return show(title, house, on_sale(blocks), genre, sale, url)

        indexes = [reader.page(f"{site}/{path.format(year, year % 100, (year + 1) % 100)}/") for year in seasons(today)]
        links = [link for index in indexes if index for link in index.select("article.et_pb_post h2.entry-title a[href]")]
        cards = {}
        for entry in each(links, dated):
            cards.setdefault(entry[1], entry)
        runs = {}
        for found in each(sorted(cards.values(), key=lambda c: c[0])[:MOST], run):
            # An evening that returns every month has one ticket page for all its dates.
            first = runs.setdefault(found["tickets"], found)
            first.update(first=min(first["first"], found["first"]), last=max(first["last"], found["last"]))
        yield from runs.values()

    return read


def house_genre(labels, head, words):
    if "category-musical" in labels or re.search(r"\bmusical\b", head, re.I):
        return "musical"
    if "category-musica" in labels:
        return "concert"
    if "category-one-man-show" in labels:
        return "other"
    return "dance" if DANCE.search(words) else "concert" if CONCERT.search(words) else "play" if COMEDY.search(words) else "other"


def with_artist(name, title, words):
    """Concerts are often called just "Teatri 2027". The card names the artist, in capitals; the page also in small letters."""
    if name.lower() in title.lower() or title.lower() in name.lower():
        return title
    written = [w for w in re.findall(re.escape(name), words, re.I) if not w.isupper()]
    return f"{written[0] if written else name} – {title}"


SOURCES = [
    Source(
        "arena-del-sole",
        [
            venue("arena-del-sole", "Teatro Arena del Sole", 44.499492, 11.34369, ERT),
            venue("teatro-delle-moline", "Teatro delle Moline", 44.497711, 11.348386, ERT),
        ],
        arena,
    ),
    Source(
        "europauditorium",
        [venue("teatro-europauditorium", "Teatro EuropAuditorium", 44.512078, 11.362297, EUROPA)],
        programme(EUROPA, "stagione-{1}-{2}", "teatro-europauditorium"),
    ),
    Source(
        "celebrazioni",
        [venue("teatro-celebrazioni", "Teatro Celebrazioni", 44.489404, 11.312546, CELEBRAZIONI)],
        programme(CELEBRAZIONI, "stagione-teatrale-{0}-{2}", "teatro-celebrazioni"),
    ),
]

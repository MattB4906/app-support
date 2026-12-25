"""Public HTML only. No account, seller API, embedded scripts or general web search."""

import re
import unicodedata
from datetime import date, datetime, timedelta
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from validate import SHOPS, address

MONTHS = "gen feb mar apr mag giu lug ago set ott nov dic".split()
MONTH = "(?:" + "|".join(MONTHS) + ")[a-z]*"
ITALIAN = re.compile(r"\b(\d{1,2})\s+(" + MONTH + r")\b(?:\s+(20\d\d))?", re.I)
DANCE = "https://www.ambrajovinelli.org/orbita-spellbound-stagione-di-danza/"


def text(node):
    return " ".join(node.get_text(" ", strip=True).split()) if node else ""


def key(title):
    return re.sub(
        "[^a-z0-9]+",
        "-",
        "".join(c for c in unicodedata.normalize("NFD", title.lower()) if not unicodedata.combining(c)),
    ).strip("-")


def numeric(s):
    return datetime.strptime(s, "%d/%m/%Y").date()


def dates(words, season=None):
    """Use a stated year or the explicitly labelled season. Handle '9 – 31 gennaio 2027' and year boundaries."""
    s = re.sub(
        r"(\d{1,2})\s*(?:-|–|/|al|e)\s*(\d{1,2})\s+(" + MONTH + r")\b", r"\1 \3 - \2 \3", words.lower()
    )
    result = []
    for day, month, year in reversed(ITALIAN.findall(s)):
        m = MONTHS.index(month[:3]) + 1
        if year:
            y = int(year)
        elif result:
            y = result[-1].year - int(m > result[-1].month)
        elif season:
            y = season + int(m < 7)
        else:
            continue
        result.append(date(y, m, int(day)))
    return sorted(set(result))


def clean_shop(url):
    u = urlsplit(unescape(url).strip().split(">mStepTracking=")[0])
    if u.netloc not in SHOPS or u.scheme != "https":
        return None
    query = [(k, v) for k, v in parse_qsl(u.query) if k in ("event", "lang", "productId", "production")]
    addr = u._replace(query=urlencode(query), fragment="").geturl()
    try:
        address(addr, SHOPS)
    except ValueError:
        return None
    return addr


def links(doc, base):
    return [urljoin(base, a["href"].strip()) for a in doc.select("a[href]")]


def shop_links(doc, url):
    items = links(doc, url) + [n["data-src"] for n in doc.select("iframe[data-src]")]
    for el in doc.select("[onclick]"):
        items += re.findall(r"https://[^'\s\")]+", el["onclick"])
    return list(dict.fromkeys(u for u in map(clean_shop, items) if u))


def indices(towns, today):
    year = today.year - int(today.month < 7)
    for yr in [year, year + 1] if 4 <= today.month <= 9 else [year]:
        yield "brancaccio", f"https://teatrobrancaccio.it/stagione-sezione/stagione-{yr}-{yr + 1}/"
        yield "carcano", f"https://www.teatrocarcano.com/rassegne/stagione-{yr % 100}-{(yr + 1) % 100}.htm"
        yield "sistina", f"https://ilsistina.it/stagione-{yr}-{yr + 1}/"
        yield "nazionale", f"https://teatronazionale.it/stagione-{yr}-{yr + 1}/"
    for venue in towns[1]["theatres"]:
        if "www.teatrodiroma.net/" in venue["site"]:
            yield venue["id"], venue["site"]
    yield "scala", "https://www.teatroallascala.org/it/calendario.html"
    yield "elfo", "https://www.elfo.org/rassegne/tutti-gli-spettacoli.htm"
    yield "piccolo", "https://www.piccoloteatro.org/it/pages/prossimi-spettacoli"
    yield "manzoni", "https://www.teatromanzoni.it/programma/"
    yield "ambra", "https://www.ambrajovinelli.org/stagione/"
    yield "arcimboldi", "https://www.teatroarcimboldi.it/teatro/"


def discover(source, index, doc, today):
    """Yield only links to individual productions on this same venue's site."""
    for a in doc.select("a[href]"):
        url = urljoin(index, a["href"].strip()).split("#")[0]
        if urlsplit(url).netloc != urlsplit(index).netloc:
            continue
        path = urlsplit(url).path
        if re.search(
            r"scuole|under-?30|anteprima|abbonament|annullato|laboratori|/tour/|/incontri", path, re.I
        ):
            continue
        if source == "scala":
            cell = a.find_parent(class_="mcl-d")
            if not cell or not re.search(r"/stagione/\d+-\d+/(opera|balletto|concerti)/", path):
                continue
            days = dates(cell.get("id", "").strip("_").replace("-", " "))
            if not days or not today <= days[0] <= today + timedelta(days=120):
                continue
        elif source.startswith("teatro-"):
            if not path.startswith(urlsplit(index).path) or path == urlsplit(index).path:
                continue
        elif source == "nazionale":
            if "/produzione/" not in path:
                continue
            card = a.find_parent("div")
            if not card or not card.h6 or not card.p:
                continue
            yield url, (text(card.h6), text(card.p), int(re.search(r"20\d\d", index)[0]))
            continue
        elif not re.search(
            {
                "brancaccio": r"^/spettacoli/stagione-20\d\d-20\d\d/[^/]+/",
                "carcano": r"^/eventi/20\d\d-20\d\d/[^/]+\.htm$",
                "sistina": r"^/[\w-]+/?$",
                "elfo": r"^/spettacoli/20\d\d-20\d\d/[^/]+\.htm$",
                "piccolo": r"^/it/20\d\d-20\d\d/[^/]+$",
                "manzoni": r"^/eventi/[^/]+/",
                "ambra": r"^/[\w-]+/?$",
                "arcimboldi": r"^/fat-event/[^/]+/",
            }[source],
            path,
        ):
            continue
        elif source == "ambra" and not a.find_parent(class_="edgtf-news-item"):
            continue
        elif source == "sistina" and not (a.img and re.search(r"202[6-9]", text(a.parent.parent))):
            continue
        yield url, None


def extract(source, url, doc, hint=None):
    """Read title, venue ID, confirmed dates and the show's own purchase page. No descriptions."""
    title = text(doc.select_one("h1"))
    offers = shop_links(doc, url)

    def shop(pattern):
        return next((u for u in offers if re.search(pattern, u)), None)

    venue = "teatro-" + source
    ticket = None
    days = []
    if source == "piccolo":
        title = text(doc.select_one("h1"))
        venue = "piccolo-" + key(text(doc.select_one(".field--name-field-theatre")))
        days = [
            date.fromisoformat(t["datetime"][:10])
            for t in doc.select(".field--name-field-period time[datetime]")
        ]
        ticket = shop(r"ticketshop\.piccoloteatro\.org/selection/.+productId=\d+")
    elif source == "elfo":
        venue = "teatro-elfo-puccini"
        days = dates(text(doc.select_one("p.Data")))
        ticket = shop(r"ticket\.elfo\.org/selection/.+productId=\d+")
    elif source == "manzoni":
        days = dates(text(doc.select_one("h4")))
        ticket = shop(r"teatromanzoni.it/acquista-online/\?event=\d+$")
    elif source == "carcano":
        for row in doc.select("#table tbody tr"):
            if row.select_one("a[href^='/acquista-biglietti/']") and not re.search(
                "esaurito|annullat", text(row), re.I
            ):
                days.append(numeric(text(row)[:10]))
        if days:
            ticket = url + "#table"
    elif source == "scala":
        for row in doc.select(".cal__run"):
            if re.search(r"scuol|under ?30|riservat|annullat|esaurito", text(row), re.I):
                continue
            if row.select_one("time[datetime]") and any(
                text(a).lower() in ("acquista", "ultimi posti") and a["href"].startswith("https://")
                for a in row.select("a[href]")
            ):
                days.append(date.fromisoformat(row.select_one("time")["datetime"][:10]))
        if days:
            ticket = url
    elif source == "ambra":
        venue = "teatro-ambra-jovinelli"
        raw = text(doc.select_one("h2"))
        title = re.split(r"\b(?:dal|il) \d", raw, flags=re.I)[0].strip()
        days = dates(raw)
        ticket = shop(r"teatroambrajovinelli\.vivaticket\.it/it/event/.+/\d+")
    elif source.startswith("teatro-"):
        venue = source
        options = {}
        for slot in doc.select(".timeslots[data-day-id]"):
            if re.search("scuol|riservat|annullat|esaurito", text(slot), re.I):
                continue
            for a in slot.select("a[href]"):
                u = clean_shop(a["href"])
                if u and re.search(r"teatrodiroma\.vivaticket\.it/it/event/.+/\d+", u):
                    options.setdefault(u, []).append(numeric(slot["data-day-id"]))
        if len(options) == 1:
            ticket, days = next(iter(options.items()))
    elif source == "brancaccio":
        season = int(re.search(r"stagione-(20\d\d)", url)[1])
        for item in doc.select("table.schedule-table-aside .day-number"):
            if re.fullmatch(r"\d{1,2}/\d{1,2}", text(item)):
                d, m = map(int, text(item).split("/"))
                days.append(date(season + int(m < 7), m, d))
        if not days:
            days = dates(text(doc.select_one(".evento-date")))
        ticket = shop(
            r"eventim-inhouse.de/ticketshop/webticket/shop\?production=\d+|ticketone.it/(event/|eventseries/)[^/]*-\d+"
        )
    elif source == "nazionale" and hint:
        title, period, season = hint
        days = dates(period, season)
        ticket = shop(r"ticketone.it/(event/|eventseries/)[^/]*-\d+")
    elif source == "arcimboldi":
        venue = "teatro-degli-arcimboldi"
        if "STM Studio" in text(doc):
            venue = "stm-studio-teatro-degli-arcimboldi"
        title = text(doc.title).split(" - Teatro")[0]
        days = dates(text(doc.select_one("h3"))[:160])
        ticket = shop(r"teatroarcimboldi.eventim-inhouse.it/webshop/webticket/shop\?production=\d+")
    if (
        not title
        or len(title) > 115
        or not ticket
        or not days
        or re.search(
            r"\b(annullat[oa]|rinviato|spostato|esaurito|scuole|conferenza|incontro con|visita guidata|sold out|under ?30)\b",
            title,
            re.I,
        )
    ):
        return None
    # Avoid film screenings, lecture series and multi-show packages.
    info = text(doc.select_one(".field--name-field-show-info, .wysiwyg"))[:360]
    if re.search(
        r"lezioni di storia|anteprima del film|incontri di storia|archeocard|conferenza|proiezione del film",
        info + " " + ticket,
        re.I,
    ):
        return None
    if source == "elfo" and "/selection/package" in ticket:
        return None
    genre = "other"
    for g, pattern in [
        ("musical", r"\bmusical\b"),
        ("opera", r"/opera/"),
        ("dance", r"ballett|danza|/balletto/"),
        ("concert", r"concert|/concerti/|filarmonica|violoncellista|sounds of legends"),
        ("play", r"\bprosa\b"),
    ]:
        if re.search(pattern, title + " " + url + " " + info[:130], re.I):
            genre = g
            break
    if genre == "other" and (
        source.startswith("teatro-") or source in ["elfo", "ambra", "carcano", "piccolo"]
    ):
        genre = "play"
    return dict(
        title=title,
        theatre=venue,
        first=min(days).isoformat(),
        last=max(days).isoformat(),
        genre=genre,
        tickets=ticket,
        page=url,
    )

"""Madrid: the houses whose licences allow their programme to be used again."""

import re
from datetime import date
from urllib.parse import quote, urljoin

from .tools import Source, by_weekday, month, show, text, venue

ID = "madrid"
TOWN = dict(name="Madrid", country="ES", zone="Europe/Madrid", latitude=40.4168, longitude=-3.7038, radius=25)

COMEDIA = "https://teatroclasico.inaem.gob.es"
ZARZUELA = "https://teatrodelazarzuela.inaem.gob.es"
CONDEDUQUE = "https://www.condeduquemadrid.es"
ESPANOL = "https://www.teatroespanol.es"

PAGES = {
    "teatroclasico.inaem.gob.es": r"https://teatroclasico\.inaem\.gob\.es(/\d{4}/\d\d/\d\d/[a-z0-9-]+)?/?",
    "teatrodelazarzuela.inaem.gob.es": r"https://teatrodelazarzuela\.inaem\.gob\.es(/es/temporada/[a-z-]+-\d{4}-\d{4}/[A-Za-z0-9%-]+)?/?",
    "www.condeduquemadrid.es": r"https://www\.condeduquemadrid\.es(/actividades/[a-z0-9-]+)?/?",
    "www.teatroespanol.es": r"https://www\.teatroespanol\.es(/[a-z0-9-]+)?/?",
    # The city's ticket shop, read only to see whether a show is sold out.
    "tienda.madrid-destino.com": r"https://tienda\.madrid-destino\.com(/es/(conde-duque|teatro-espanol)/[a-z0-9-]+)?/?",
}
TICKETS = {
    "entradasinaem.es": r"https://entradasinaem\.es/espectaculo/[a-z0-9()-]+/[CZ]\d{6}",
    "tienda.madrid-destino.com": r"https://tienda\.madrid-destino\.com/es/(conde-duque|teatro-espanol)/[a-z0-9-]+",
}
DELAYS = {}
NOTES = [
    'Teatro de la Comedia, Teatro de la Zarzuela (Madrid): Origen de los datos: <a href="https://www.cultura.gob.es/cultura/artesescenicas/proteccion-datos/aviso-legal-inaem">INAEM</a>',
    'Condeduque (Madrid): <a href="https://www.condeduquemadrid.es">condeduquemadrid.es</a>, <a href="https://creativecommons.org/licenses/by-sa/2.5/es/">Creative Commons BY-SA 2.5 ES</a>',
    'Teatro Español (Madrid): Información obtenida del Sitio Web <a href="https://www.teatroespanol.es">teatroespanol.es</a>, <a href="https://creativecommons.org/licenses/by/4.0/deed.es">Creative Commons BY 4.0</a>',
]

# "martes" is no March.
MONTH = r"\b(?:ene|feb|mar(?!tes)|abr|may|jun|jul|ago|sep|oct|nov|dic)[a-z]*"
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
GENRES = {"Teatro": "play", "Danza": "dance", "Música": "concert"}
FOR_CHILDREN = re.compile(r"\b(infantil|bebés|talleres|taller)\b", re.I)
OFF = re.compile(r"\b(cancelad|aplazad|suspendid)[oa]s?\b", re.I)


def on(year, number, day):
    try:
        return date(year, number, day)
    except ValueError:
        return None


def spanish(words, today, season=None):
    """Every day named in "Del 28 de enero al 13 de febrero de 2027" or "7 – 24 ENE 2027". A year also counts for the days before it.

    Without any year, `season` (the year in which it begins) settles it, or else the weekdays.
    """
    words = words.lower()
    dated, waiting, undated = [], [], []
    for word in re.findall(rf"\b20\d\d\b|\b\d{{1,2}}\b|{MONTH}", words):
        if re.fullmatch(r"20\d\d", word):
            # In "30 octubre 27 diciembre 2026" and "18 diciembre 3 enero 2027" only the last day has its year.
            dated += [on(int(word) - (m > undated[-1][1]), m, d) for d, m in undated]
            undated = []
        elif word.isdigit():
            waiting.append(int(word))
        else:
            undated += [(d, month(word, "es")) for d in waiting]
            waiting = []
    if undated and not dated:
        if season is not None:
            dated, undated = [on(season + (m < 8), m, d) for d, m in undated], []
        else:
            named = re.findall(rf"({'|'.join(WEEKDAYS)}),? (\d{{1,2}})\b", words)
            if [int(n) for _, n in named] == [d for d, _ in undated]:
                dated = [by_weekday(d, m, WEEKDAYS.index(w), today) for (w, _), (d, m) in zip(named, undated)]
                undated = []
    # A day without a month or a year, or one that is in no calendar, leaves the run uncertain.
    return dated if all(dated) and not (undated or waiting) else []


def seasons(today):
    """The years in which a season begins: the current one and, from April on, the one that is then announced."""
    now = today.year - (today.month < 8)
    return [now, now + 1] if 4 <= today.month < 8 else [now]


def each(cards, read):
    """What `read` makes of every card. A damaged card costs one run and not the whole house."""
    for card in cards:
        try:
            if not OFF.search(text(card)):
                yield read(card)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print("Card skipped:", type(error).__name__, text(card)[:80])


def shop_link(node, selector, wanted=r"((comprar|¡?últimas) )?entradas!?"):
    """The button that sells this one show. Sold-out shows keep the link with other words on it."""
    for button in node.select(selector):
        url = button["href"].strip().split("?")[0].rstrip("/")
        host = url.split("/")[2] if url.startswith("https://") else ""
        if re.fullmatch(TICKETS.get(host, "-"), url) and re.fullmatch(wanted, text(button), re.I):
            return url
    return None


def sold_out(reader, tickets):
    """The city's shop states for each show, in its data for search engines, whether seats are left. Without an answer the house's button counts."""
    page = reader.page(tickets) if tickets else None
    states = set(re.findall(r"schema\.org/(SoldOut|InStock|LimitedAvailability|PreOrder|PreSale)\b", str(page))) if page else set()
    return states == {"SoldOut"}


def run(title, stage, days, genre, tickets, page):
    """As show(), but an address of an unexpected form costs one run and not the whole town."""
    return show(title, stage, days, genre, tickets, page) if re.fullmatch(PAGES.get(page.split("/")[2], "-"), page) else None


def comedia(reader, today):
    halls = {"sala-principal": "teatro-de-la-comedia", "sala-tirso-de-molina": "teatro-de-la-comedia-sala-tirso-de-molina"}
    for year in seasons(today):
        for hall, stage in halls.items():
            label = f"{year % 100}-{(year + 1) % 100}"
            index = reader.page(f"{COMEDIA}/{hall}-temporada-{label}/")
            if not index:
                continue
            # Some cards leave the year out; the heading of the page then has to name the season.
            season = year if label in text(index.h1) else None

            def read(card):
                link, words = card.select_one(".post-grid-content-title a"), text(card.select_one(".post-preview"))
                when = re.search(rf"((?:(?:\d{{1,2}}|20\d\d|{MONTH}|[–y,-])\s+)+)Sala\b", words, re.I)
                # "Público familiar a partir de 6 años" is still a play for everybody.
                if not when or re.search(r"\bbebés\b|a partir de [0-5] años", words, re.I):
                    return None
                genre = "concert" if text(link).startswith("Concierto") else "play"
                return run(text(link), stage, spanish(when[1], today, season), genre, shop_link(card, ".post-link a[href]"), link["href"])

            yield from each(index.select("article.post-grid"), read)


# Left out: "nuevos-publicos", for schools and families.
SECTIONS = {
    "lirica": "opera",
    "danza": "dance",
    "conciertos": "concert",
    "ciclo-de-lied": "concert",
    "ambigu": "concert",
    "teatro-musical-de-camara": "other",
}


def zarzuela(reader, today):
    for year in seasons(today):
        for section, genre in SECTIONS.items():
            index = reader.page(f"{ZARZUELA}/es/temporada/{section}-{year}-{year + 1}")

            def read(card):
                when = text(card.select_one("p.entradilla"))
                days = spanish(when, today)
                # Weekends months apart, divided by ";", are no run.
                if not days or max(days) < today or ";" in when:
                    return None
                # Some addresses are written with "ñ" or an accent.
                url = urljoin(ZARZUELA, quote(card.h3.a["href"].strip(), safe="/%"))
                page = reader.page(url)
                if not page:
                    return None
                stage = "teatro-de-la-zarzuela-ambigu" if section == "ambigu" else "teatro-de-la-zarzuela"
                return run(text(card.h3), stage, days, genre, shop_link(page, ".descripcionWrapper .contButton a[href]"), url)

            yield from each([li for li in index.select("li") if li.select_one("h3.titulo a")] if index else [], read)


def mixed_case(title, page):
    """"JANUS LESTER" as "Janus Lester", if the page of the show writes it so."""
    found = re.findall(rf"\b{re.escape(title)}\b", text(page.select_one("main")), re.I) if page else []
    return next((f for f in found if f[0].isupper() and not f.isupper()), title)


def condeduque(reader, today):
    def read(card):
        labels = [text(n) for n in card.select(".field--name-field-category .field--name-name")]
        about = text(card.select_one(".island"))
        # Readings and talks carry the label "Pensamiento + Literatura", also among the concerts.
        if any("Pensamiento" in n for n in labels) or FOR_CHILDREN.search(" ".join([*labels, about])):
            return None
        tickets = shop_link(card, ".field--name-field-ticketing-links a[href]")
        if not tickets or sold_out(reader, tickets):
            return None
        genre = "opera" if re.search(r"\bópera\b", about, re.I) else GENRES.get(labels[0], "other") if len(labels) == 1 else "other"
        link = card.select_one("h2.title a")
        title, url = text(link).replace("\u200b", ""), urljoin(CONDEDUQUE, link["href"])
        if title.isupper():
            title = mixed_case(title, reader.page(url))
        days = spanish(text(card.select_one(".field--name-field-friendly-date")), today)
        return run(title, "condeduque", days, genre, tickets, url)

    for section in ("artes-escenicas", "musica"):
        index = reader.page(f"{CONDEDUQUE}/programacion/{section}")
        yield from each(index.select(".node--type-activity.node--view-mode-teaser") if index else [], read)


ROOMS = {
    "Sala principal": "teatro-espanol",
    "Sala pequeña": "teatro-espanol-sala-margarita-xirgu",
    "Salón de los balcones": "teatro-espanol-salon-de-los-balcones",
}


def espanol(reader, today):
    def read(card):
        link, place = card.select_one(".title a"), text(card.select_one(".field--name-field-location"))
        room = next((id for name, id in ROOMS.items() if place.startswith(name)), None)
        tickets = shop_link(card, ".field-name-field-ticketing-links a[href]")
        if not room or not tickets or sold_out(reader, tickets):
            return None
        url = urljoin(ESPANOL, link["href"])
        page = reader.page(url)
        labels = [text(n) for n in page.select("main .group-tags .field__item")] if page else []
        genre = GENRES.get(labels[0], "other") if len(labels) == 1 else "other"
        return run(text(link), room, spanish(text(card.select_one(".date-range")), today), genre, tickets, url)

    # Four shows a page, behind the button "Cargar más".
    for number in range(10):
        index = reader.page(f"{ESPANOL}/programacion" + (f"?page={number}" if number else ""))
        yield from each(index.select(".show-content") if index else [], read)
        if not index or not index.select_one(".pager a[rel=next]"):
            break


SOURCES = [
    Source(
        "comedia",
        [
            venue("teatro-de-la-comedia", "Teatro de la Comedia", 40.4156, -3.7004, COMEDIA),
            venue("teatro-de-la-comedia-sala-tirso-de-molina", "Teatro de la Comedia, Sala Tirso de Molina", 40.4156, -3.7004, COMEDIA),
        ],
        comedia,
    ),
    Source(
        "zarzuela",
        [
            venue("teatro-de-la-zarzuela", "Teatro de la Zarzuela", 40.4172, -3.6967, ZARZUELA),
            venue("teatro-de-la-zarzuela-ambigu", "Teatro de la Zarzuela, Ambigú", 40.4172, -3.6967, ZARZUELA),
        ],
        zarzuela,
    ),
    Source("condeduque", [venue("condeduque", "Condeduque", 40.4278, -3.7106, CONDEDUQUE)], condeduque),
    Source(
        "espanol",
        [
            venue("teatro-espanol", "Teatro Español", 40.4149, -3.7002, ESPANOL),
            venue("teatro-espanol-sala-margarita-xirgu", "Teatro Español, Sala Margarita Xirgu", 40.4149, -3.7002, ESPANOL),
            venue("teatro-espanol-salon-de-los-balcones", "Teatro Español, Salón de los Balcones", 40.4149, -3.7002, ESPANOL),
        ],
        espanol,
    ),
]

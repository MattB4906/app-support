"""Los Angeles: the producing companies and the houses whose terms allow it. The Pantages, the Ahmanson and LA Opera do not."""

import json
import re
from datetime import date, datetime
from urllib.parse import urljoin, urlsplit

from .tools import Source, by_weekday, english_range, key, links, month, show, text, venue

ID = "los-angeles"
TOWN = dict(name="Los Angeles", country="US", zone="America/Los_Angeles", latitude=34.052, longitude=-118.244, radius=60)

PLAYHOUSE = "https://www.pasadenaplayhouse.org"
NOISE = "https://www.anoisewithin.org"
SCR = "https://www.scr.org"
ODYSSEY = "https://odysseytheatre.com"
ANTAEUS = "https://antaeus.org"
FOUNTAIN = "https://www.fountaintheatre.com"
MIRADA = "https://lamiradatheatre.gov"
WEST = "https://musical.org"
REDCAT = "https://www.redcat.org"
CAP = "https://cap.ucla.edu"
BROAD = "https://broadstage.org"
SORAYA = "https://thesoraya.org"

PAGES = {
    "www.pasadenaplayhouse.org": r"https://www\.pasadenaplayhouse\.org(/event/[a-z0-9-]+)?/?",
    "www.anoisewithin.org": r"https://www\.anoisewithin\.org(/play/[a-z0-9-]+)?/?",
    "www.scr.org": r"https://www\.scr\.org(/plays/productions/\d\d-\d\d-season/[a-z0-9-]+)?/?",
    "odysseytheatre.com": r"https://odysseytheatre\.com(/whats-on/[a-z0-9-]+)?/?",
    "antaeus.org": r"https://antaeus\.org(/show-details/[a-z0-9-]+)?/?",
    "www.fountaintheatre.com": r"https://www\.fountaintheatre\.com(/events/[a-z0-9-]+)?/?",
    "lamiradatheatre.gov": r"https://lamiradatheatre\.gov(/current_events(/[a-z0-9_-]+){1,2})?/?",
    "musical.org": r"https://musical\.org(/events/[a-z0-9-]+)?/?",
    "www.redcat.org": r"https://www\.redcat\.org(/events/[a-z0-9-]+)?/?",
    "cap.ucla.edu": r"https://cap\.ucla\.edu(/event/[a-z0-9-]+)?/?",
    "broadstage.org": r"https://broadstage\.org(/tickets-shows/calendar/[a-z0-9-]+)?/?",
    "thesoraya.org": r"https://thesoraya\.org(/whats-on/en/[a-z0-9-]+)?/?",
}
TICKETS = {
    "www.pasadenaplayhouse.org": r"https://www\.pasadenaplayhouse\.org/event/[a-z0-9-]+/#show-calendar",
    "www.anoisewithin.org": r"https://www\.anoisewithin\.org/play/[a-z0-9-]+/",
    "www.scr.org": r"https://www\.scr\.org/plays/productions/\d\d-\d\d-season/[a-z0-9-]+/(#tickets)?",
    "odysseytheatre.com": r"https://odysseytheatre\.com/(tickets\?eid=\d+|whats-on/[a-z0-9-]+/?)",
    # The numbers are Antaeus, REDCAT and the Fountain.
    "ci.ovationtix.com": r"https://ci\.ovationtix\.com/(35088|34348|34420)/production/\d+",
    "cart.lamiradatheatre.com": r"https://cart\.lamiradatheatre\.com/(overview/\d+|\d+/\d+)",
    "musical.org": r"https://musical\.org/events/[a-z0-9-]+/#shows",
    "ucla.evenue.net": r"https://ucla\.evenue\.net/(promotions/[A-Z0-9]+|event/[A-Z0-9]+/\d+)",
    # The shop puts the number of the show behind a "#", which the app takes for a front page. The show's page has the same button.
    "broadstage.org": r"https://broadstage\.org/tickets-shows/calendar/[a-z0-9-]+/?",
    "tickets.thesoraya.org": r"https://tickets\.thesoraya\.org/([Oo]nline/(?:map|seat)Select\.asp\?doWork::WSmap::loadMap=Load&createBO::WSmap=1&BOparam::WSmap::loadMap::performance_ids"
    r"|[Oo]nline/default\.asp\?doWork::WScontent::loadArticle=Load&BOparam::WScontent::loadArticle::article_id)=[0-9A-Fa-f-]{36}",
}
# This robots.txt has its Crawl-delay above the User-agent line, where the parser does not look.
DELAYS = {"odysseytheatre.com": 10}
NOTES = []

DANCE = re.compile(r"\b(danc(e|es|ers?|ing)|ballet|flamenco)\b", re.I)
MUSICAL = re.compile(r"\bmusical\b(?! (comedy|director|guest))", re.I)
MUSIC = re.compile(r"\b(concerts?|orchestra|quartet|quintet|trio|band|piano|chorale|recital|jazz|blues|songs?|music|musicians|singer|vocalist|pianist|violinist|choral|conductor)\b", re.I)


def run(title, theatre, days, genre, tickets, page):
    """One odd address would hold up the whole town, so a show whose address has another form is left out."""
    forms = [(page, PAGES), (tickets, TICKETS)]
    if all(url and re.fullmatch(known.get(urlsplit(url).netloc, "-"), url) for url, known in forms):
        return show(title, theatre, days, genre, tickets, page)


def each(entries, read):
    """One damaged entry must not cost the house its other shows."""
    for entry in entries:
        try:
            yield read(entry)
        except (ValueError, TypeError, IndexError, AttributeError, KeyError) as error:
            print("Skipped one entry:", type(error).__name__, error)


def button(page, selector):
    """The first link that sells. Houses often keep the link and only change its words."""
    return next((a for a in page.select(selector) if not re.search(r"sold ?out|cancel|postponed|wait ?list", text(a), re.I)), None) if page else None


def event(page, kind="TheaterEvent"):
    """The page's own description of the show for search engines."""
    for script in page.select('script[type="application/ld+json"]') if page else []:
        try:
            data = json.loads(script.string or "", strict=False)
        except ValueError:
            continue
        for node in data.get("@graph", [data]) if isinstance(data, dict) else []:
            if node.get("@type") == kind:
                return node
    return {}


def summary(page):
    node = page.select_one('meta[name="description"], meta[property="og:description"]')
    return node.get("content", "") if node else ""


def drama(*words):
    """For companies that stage plays, and now and then a musical."""
    return "musical" if MUSICAL.search(" ".join(words)) else "play"


def seasons(today):
    """First years of the season that is running and of the next, which is announced in spring."""
    first = today.year - (today.month < 8)
    return first, first + 1


def playhouse(reader, today):
    index = reader.page(PLAYHOUSE + "/tickets-events/")

    def one(card):
        url, title = card["href"], text(card.h3)
        page = reader.page(url)
        if button(page, '#show-calendar a[href*="my.pasadenaplayhouse.org/"]'):
            return run(title, "pasadena-playhouse", english_range(text(card.select_one(".collage-caption"))), drama(title, summary(page)), url + "#show-calendar", url)

    yield from each(index.select('.comp-collage a.push-up[href*="/event/"]'), one)


def noise(reader, today):
    index = reader.page(NOISE + "/shows/")

    def one(url):
        page = reader.page(url)
        label = page and page.find(string=re.compile("Performance Dates"))
        # The list of performances with its "Book Now" buttons is on the page itself.
        if label and button(page, '.play-instance.available a[href*="EventInstanceId="]'):
            days = english_range(text(label.parent.parent).split("Performance Dates")[1])
            return run(text(page.title).split(" | ")[0], "a-noise-within", days, drama(summary(page)), url, url)

    yield from each(links(index, NOISE, 'a[href*="/play/"]'), one)


def south_coast(reader, today):
    for year in seasons(today):
        short = f"{year % 100}-{(year + 1) % 100:02d}-season"
        index = reader.page(f"{SCR}/plays/plays-landing/{year}-{(year + 1) % 100:02d}-season/")

        def one(url):
            page = reader.page(url)
            data = event(page)
            offers = data.get("offers") or {}
            offers = offers if isinstance(offers, list) else [offers]
            # The buttons are there before the sale begins.
            later = any("PreOrder" in o.get("availability", "") and o.get("validFrom", "")[:10] > today.isoformat() for o in offers)
            sale = page and page.find("a", href=re.compile(r"^https://cart\.scr\.org/\d+/\d+$"))
            if not data or later or not sale or page.find(string=re.compile(r"^\s*Theatre for Young Audiences")):
                return None
            days = next((d for d in (english_range(text(h)) for h in page.select("h6")) if d), [])
            tickets = url + "#tickets" if page.select_one("#tickets") else url
            return run(data["name"], "south-coast-repertory", days, drama(summary(page), data.get("description", "")), tickets, url)

        yield from each(links(index, SCR, f'main a[href*="/plays/productions/{short}/"]') if index else [], one)


def odyssey(reader, today):
    index = reader.page(ODYSSEY + "/whats-on/")

    def one(card):
        link = card.select_one(".show-listing__title a")
        days = english_range(text(card.select_one(".show-listing__date")))
        if not link or not days or days[-1] < today or "benefit" in text(link).lower():
            return None
        page = reader.page(link["href"])
        # Further down stands the button of another show.
        sale = button(page, ".show-header__wrapper .button--offsite a, .show-additional-info__wrapper .button--offsite a")
        title = text(link)
        genre = "dance" if DANCE.search(title) else "concert" if MUSIC.search(title) else "other" if "Visiting" in text(card) else "play"
        tickets = sale and urljoin(ODYSSEY, sale["href"]).replace("http:", "https:")
        if tickets and tickets.endswith("/dance"):  # A page without the show's own number: its button is on the show's page.
            tickets = link["href"]
        return run(title, "odyssey-theatre", days, genre, tickets, link["href"])

    yield from each(index.select(".show-listing__show"), one)


def antaeus(reader, today):
    index = reader.page(ANTAEUS + "/plays-events")

    def one(url):
        if re.search("academy|masterclass|class-", url):
            return None
        page = reader.page(url)
        data = event(page)
        sale = data and next((a["href"] for a in page.select('a[href*="/production/"]') if text(a) == "Buy Tickets"), None)
        if sale:
            days = [date.fromisoformat(data[k][:10]) for k in ("startDate", "endDate")]
            return run(data["name"], "antaeus-theatre", days, drama(summary(page)), sale.split("?")[0], url)

    yield from each(links(index, ANTAEUS, 'a[href*="/show-details/"]'), one)


def fountain(reader, today):
    index = reader.page(FOUNTAIN + "/")
    form = re.compile(PAGES["www.fountaintheatre.com"])
    urls = [u for u in links(index, FOUNTAIN, 'a[href*="/events/"]') if form.fullmatch(u)]

    def one(url):
        page = reader.page(url)
        data = event(page, "Event")
        if not data or data["endDate"][:10] < today.isoformat():
            return None
        # The home page shows only some; each event links to the one before and after it.
        urls.extend([u for u in links(page, FOUNTAIN, 'a[href*="/events/"]') if form.fullmatch(u) and u not in urls][: 20 - len(urls)])
        title = data["name"].split(" — ")[0]
        words = title + " " + text(page.select_one(".eventitem-column-content"))
        if title.isupper():
            # The text below writes the name with small letters too.
            title = next((m for m in re.findall(re.escape(title), words, re.I) if not m.isupper()), title.capitalize())
        sale = button(page, 'a[href*="/34420/production/"]')
        if sale and not re.search(r"\bbenefit\b", words, re.I):
            days = [date.fromisoformat(data[k][:10]) for k in ("startDate", "endDate")]
            genre = "dance" if DANCE.search(words) else "concert" if re.search(r"\bconcert\b", title, re.I) else drama(words)
            return run(title, "fountain-theatre", days, genre, sale["href"].split("?")[0], url)

    yield from each(urls, one)


def la_mirada(reader, today):
    def one(card):
        kinds = " ".join(card["class"])
        link, sale = card.select_one("h3.entry-title a"), button(card, "a.btn_red")
        if not link or not sale or re.search("young-audiences|category-teens|phantom-projects", kinds):
            return None
        words = text(card)
        genre = "other"
        if re.search(r"Gilbert & Sullivan|\boper(a|etta)\b", words):
            genre = "opera"
        elif MUSICAL.search(words):
            genre = "musical"
        elif "category-dance" in kinds:
            genre = "dance"
        elif "category-concerts" in kinds:
            genre = "concert"
        elif "category-broadway_series" in kinds:
            page = reader.page(link["href"])
            genre = "play" if page and re.search(r"\b(play|drama)\b", text(page.select_one("article") or page.main), re.I) else "other"
        return run(text(link), "la-mirada-theatre", english_range(text(card.select_one(".play_date"))), genre, sale["href"], link["href"])

    urls = [MIRADA + "/tickets/"]
    for url in urls:
        index = reader.page(url)
        if not index:
            continue
        urls += [u for u in links(index, MIRADA, 'a[href*="/tickets/page/"]') if u not in urls and len(urls) < 6]
        yield from each(index.select("article.post"), one)


def west(reader, today):
    index = reader.page(WEST + "/calendar-of-events/")
    names = {}
    for a in index.select(f'a[href^="{WEST}/events/"]'):
        names[a["href"]] = names.get(a["href"]) or text(a)

    def one(entry):
        url, title = entry
        if re.search("class|scholarship|education|travel|community", url):
            return None
        page = reader.page(url)
        days = []
        for line in page.select("#shows .event-instance-listing-container-sub") if page else []:
            if button(line, 'a[href^="/choose-seats/?wii="]'):
                days.append(datetime.strptime(text(line.select_one(".event-instance-listing-date")), "%A, %B %d, %Y").date())
        return run(title, "carpenter-center", days, "concert" if "songbook" in url else "musical", url + "#shows", url)

    yield from each(names.items(), one)


def redcat(reader, today):
    index = reader.page(REDCAT + "/")
    sold = {}

    def one(card):
        if text(card.select_one(".metier")) not in ("Theater", "Dance", "Music", "Multiple"):
            return None
        url = REDCAT + card["href"]
        page = reader.page(url)
        if not page or "CalArts" in text(page.h1):
            return None
        facts = {text(t).lower(): text(t.find_next_sibling("dd")) for t in page.select(".tickets dl dt")}
        kinds = facts.get("genre") or facts.get("genres", "")
        genre = next((g for word, g in (("Theater", "play"), ("Dance", "dance"), ("Music", "concert")) if word in kinds), None)
        # The dates have no year. The season has, and these names lie within one; a Fall/Winter does not.
        season = re.fullmatch(r"(?:Winter/Spring|Spring|Spring/Summer|Summer|Summer/Fall|Fall) (20\d\d)", facts.get("season", ""))
        sale = button(page, '.tickets a[href*="/34348/production/"]')
        if not genre or not season or not sale:
            return None
        days, current = [], None
        for word in re.findall(r"[A-Za-z]{3,}|\b\d{1,2}\b", facts.get("date", "")):
            if not word.isdigit():
                current = month(word, "en") or current
            elif current:
                days.append(date(int(season[1]), current, int(word)))
        tickets, title = sale["href"].split("?")[0], text(page.h1)
        if tickets in sold:
            # Two pieces of one evening share their ticket.
            sold[tickets]["title"] += " / " + title
            return None
        found = run(title, "redcat", days, genre, tickets, url)
        if found:
            sold[tickets] = found

    for _ in each(index.select('a.event-card-stacked[href^="/events/"]'), one):
        pass
    yield from sold.values()


def cap(reader, today):
    index = reader.page(CAP + "/calendar")
    halls = {"The Nimoy": "nimoy-theater", "Royce Hall": "royce-hall", "Freud Playhouse": "freud-playhouse"}

    def one(card):
        field = {k: text(card.select_one(".views-field-field-event-" + k)) for k in ("type", "venue", "genre", "title")}
        if field["type"] != "Live performance" or field["venue"] not in halls:
            return None
        url = CAP + card["href"]
        page = reader.page(url)
        if not page:
            return None
        # The datetime attributes mix two clocks, so the visible words count.
        found = [re.match(r"\w{3}, (\w{3} \d+, 20\d\d) at", text(t)) for t in page.select("time")]
        days = [datetime.strptime(m[1], "%b %d, %Y").date() for m in found if m]
        sale = button(page, 'a[href^="https://ucla.evenue.net/promotions/"], a[href^="https://ucla.evenue.net/event/"]')
        title = re.sub(r" 20\d\d-\d\d$", "", text(page.h1))
        # The heading is at times only the artist; then the page's title goes on with the name of the piece.
        if field["title"] and key(text(page.title).replace("&", "and")).startswith(key(f"{title} {field['title']}")):
            title += ": " + field["title"]
        kinds = field["genre"]
        genre = "play" if "Theater" in kinds else "dance" if "Dance" in kinds else "concert" if re.search("Music|Classical|Electronic|Jazz", kinds) or "Concert" in text(page.title) else "other"
        return run(title, halls[field["venue"]], days, genre, sale and sale["href"].split("?")[0], url)

    yield from each(index.select('a.views-row[href^="/event/"]'), one)


def broad_stage(reader, today):
    for year in seasons(today):
        index = reader.page(f"{BROAD}/{year % 100}{(year + 1) % 100:02d}-season/")

        def one(url):
            if url.endswith("/calendar/") or "nat-geo" in url:
                return None
            page = reader.page(url)
            if not page:
                return None
            rows = [r for r in page.select(".showtime-item") if button(r, 'a[href*="/ticket/#/instances/"]')]
            days = [datetime.strptime(text(r.h3), "%m/%d/%Y").date() for r in rows]
            sale = next((a["href"] for a in page.select('a[href*="/ticket/#/"]') if "Get Tickets" in text(a)), None)
            if not sale and len(rows) == 1:
                sale = rows[0].select_one('a[href*="/ticket/#/instances/"]')["href"]
            title = re.sub(r" \d\d/\d\d$", "", text(page.title).split(" | ")[0])
            # No label: the first lines after the buttons say what it is.
            lead = title + " " + text(page.body).split("Season Ticket Package")[-1][:350]
            genre = "other"
            if DANCE.search(title):
                genre = "dance"
            elif re.search(r"\b(play|theatrical)\b", lead):
                genre = "play"
            elif MUSIC.search(lead) and not re.search("comedian|acrobat", lead, re.I):
                genre = "concert"
            return run(title, "broadstage", days, genre, sale and url, url)

        yield from each(links(index, BROAD, 'a[href^="/tickets-shows/calendar/"]') if index else [], one)


def soraya(reader, today):
    seen = {}
    listing = SORAYA + "/en/whats-on-search/"

    def one(card):
        link, sale, name = card.select_one("a.c-event-card__permalink"), button(card, "a.c-btn-book"), card.select_one(".c-event-card__title")
        if not link or not sale or link["href"] in seen:
            return None
        days = []
        # No year is printed, but the weekday settles it.
        for weekday, name_of_month, day in re.findall(r"\b([A-Z][a-z]{2}) ([A-Z][a-z]{2}) (\d{1,2})\b", text(card.select_one(".c-event-card__daterange"))):
            days.append(by_weekday(int(day), month(name_of_month, "en"), "Mon Tue Wed Thu Fri Sat Sun".split().index(weekday), today))
        # On its last evening a run has only that day left.
        if days and days[-1]:
            kind = genre if genre != "other" else "dance" if DANCE.search(text(name)) else "concert" if MUSIC.search(text(name)) else "other"
            # The card breaks the title into lines; the show's page has it in one.
            page = reader.page(link["href"])
            title, heading = text(page and page.title).split(" | ")[0], text(page and page.h1)
            # The heading is often shorter. Where it is the same, its small letters count.
            title = heading if key(heading) == key(title) else title
            seen[link["href"]] = run(title, "the-soraya", days, kind, sale["href"], link["href"])

    kinds = [("dance", "dance"), ("flamenco-tango", "dance"), ("classical", "concert"), ("jazz", "concert"), ("vocal-pop", "concert")]
    for start, genre in [(f"{SORAYA}/en/whats-on/genres/{k}/", g) for k, g in kinds] + [(listing, "other")]:
        urls = [start]
        for url in urls:
            index = reader.page(url)
            if not index:
                continue
            urls += [u for u in links(index, SORAYA, 'a[href*="/page/"]') if u.startswith(start) and u not in urls and len(urls) < 7]
            for _ in each(index.select(".c-event-card"), one):
                pass
    yield from seen.values()


SOURCES = [
    Source("pasadena-playhouse", [venue("pasadena-playhouse", "Pasadena Playhouse", 34.1456, -118.1369, PLAYHOUSE, "Pasadena")], playhouse),
    Source("a-noise-within", [venue("a-noise-within", "A Noise Within", 34.15, -118.0813, NOISE, "Pasadena")], noise),
    Source("la-mirada", [venue("la-mirada-theatre", "La Mirada Theatre for the Performing Arts", 33.8962, -118.0099, MIRADA, "La Mirada")], la_mirada),
    Source("musical-theatre-west", [venue("carpenter-center", "Carpenter Performing Arts Center", 33.7881, -118.1119, WEST, "Long Beach")], west),
    Source("south-coast-repertory", [venue("south-coast-repertory", "South Coast Repertory", 33.6921, -117.8824, SCR, "Costa Mesa")], south_coast),
    Source("odyssey", [venue("odyssey-theatre", "Odyssey Theatre", 34.0422, -118.4397, ODYSSEY)], odyssey),
    Source("antaeus", [venue("antaeus-theatre", "Antaeus Theatre Company", 34.1462, -118.2548, ANTAEUS, "Glendale")], antaeus),
    Source("fountain", [venue("fountain-theatre", "Fountain Theatre", 34.0952, -118.2999, FOUNTAIN)], fountain),
    Source("redcat", [venue("redcat", "REDCAT", 34.0551, -118.2505, REDCAT)], redcat),
    Source(
        "cap-ucla",
        [
            venue("nimoy-theater", "UCLA Nimoy Theater", 34.0576, -118.443, CAP),
            venue("royce-hall", "Royce Hall", 34.0728, -118.4419, CAP),
            venue("freud-playhouse", "Freud Playhouse", 34.076, -118.44, CAP),
        ],
        cap,
    ),
    Source("broadstage", [venue("broadstage", "BroadStage", 34.0229, -118.4899, BROAD, "Santa Monica")], broad_stage),
    Source("the-soraya", [venue("the-soraya", "The Soraya", 34.2417, -118.5283, SORAYA, "Northridge")], soraya),
]

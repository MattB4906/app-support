"""Generate one StageDoor list, retaining the last good publication if coverage collapses."""

import json
import os
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from sources import (
    DANCE,
    MONTHS,
    discover,
    extract,
    indices,
    key,
    links,
    shop_links,
    text,
)
from houses.tools import NOT_A_SHOW
from towns import DELAYS, HOSTS, LEGACY, PAGES, SOURCES, TOWNS, summary
from validate import SITES, address, require, validate, validate_show, validate_town

ROOT = Path(__file__).resolve().parents[2]
PROGRAMME = ROOT / "stagedoor/shows.json"
STATE = Path(__file__).with_name("pending.json")
BOX_OFFICES = {"ticket.elfo.org", "ticketshop.piccoloteatro.org", "ticketing.teatrofrancoparenti.it"}
FETCH = SITES | BOX_OFFICES | {"ilsistina.18tickets.it"} | HOSTS
AGENT = "StageDoor"
ROBOTS = {}
MISSING_ROBOTS = set()
TODAY = datetime.now(ZoneInfo("Europe/Rome")).date()
_scratch = TemporaryDirectory(prefix="stage-programme-")
CACHE = Path(os.environ.get("STAGEDOOR_CACHE", _scratch.name))
REFUSED = set()
LAST = {}
ERRORS = defaultdict(int)
# Pages that gave no answer, by host, and those that are really gone. Only a programme read without gaps may take a run away.
MISSED = defaultdict(int)
GONE = set()
STARTED = time.monotonic()
# The job may take 35 minutes. What is not read by then counts as missed, and everything else is still published.
LONGEST = 25 * 60
DAYS = 14
# What a changed page can lead to in a reader.
UNREADABLE = (ValueError, TypeError, IndexError, AttributeError, KeyError, OSError, HTTPException)
AHEAD = 240


class Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname != urlsplit(req.full_url).hostname:
            raise ValueError("external redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def allowed(u):
    """Asks robots.txt once per host and run. Only for the modules in houses/: the older ones were read by hand."""
    if u.netloc not in HOSTS:
        return True
    if u.netloc not in ROBOTS:
        rules = RobotFileParser()
        for _ in range(2):  # A lost connection is no answer. A refusal is, and is not asked again.
            raw = download(f"https://{u.netloc}/robots.txt", None)
            if raw is not None or u.netloc in MISSING_ROBOTS:
                break
        if raw is None and u.netloc not in MISSING_ROBOTS:
            REFUSED.add(u.netloc)
            return False
        rules.parse((raw or b"").decode("utf-8", "replace").splitlines())
        ROBOTS[u.netloc] = rules
    return ROBOTS[u.netloc].can_fetch(AGENT, u.geturl())


def pause(host):
    rules = ROBOTS.get(host)
    return max(1.2, float(rules and rules.crawl_delay(AGENT) or 0), DELAYS.get(host, 0))


def download(url, kind):
    host = urlsplit(url).netloc
    if host in REFUSED or ERRORS[host] >= 3 or time.monotonic() - STARTED > LONGEST or os.getenv("OFFLINE"):
        return None
    time.sleep(max(0, LAST.get(host, 0) + pause(host) - time.monotonic()))
    LAST[host] = time.monotonic()
    try:
        req = Request(
            url,
            headers={
                "User-Agent": "StageDoor/1.1 (+https://mattb4906.github.io/app-support/stagedoor/)",
                "Accept": kind or "text/plain",
            },
        )
        with build_opener(Redirects).open(req, timeout=20) as res:
            if res.status != 200 or (kind and res.headers.get_content_type() != kind):
                return None
            data = res.read(6_000_001)
            if len(data) > 6_000_000:
                return None
            size = res.headers.get("Content-Length", "")
            require(not size.isdigit() or int(size) == len(data), "answer cut short")
            ERRORS[host] = 0
            return data
    except HTTPError as e:
        if e.code in (401, 403, 429):
            REFUSED.add(host)
        elif e.code in (404, 410):
            GONE.add(url)
            if not kind:
                MISSING_ROBOTS.add(host)
        if e.code >= 500:
            ERRORS[host] += 1
    except (ValueError, OSError, HTTPException):
        ERRORS[host] += 1
    return None


def fetch(url, kind):
    u = urlsplit(url)
    require(u.scheme == "https" and u.netloc in FETCH and not u.fragment, "unknown host")
    file = CACHE / sha256(url.encode()).hexdigest()
    if not file.exists():
        may = allowed(u)
        data = download(url, kind) if may else None
        if data is None:
            if (may and url not in GONE) or u.netloc in REFUSED:
                MISSED[u.netloc] += 1
            return None
        file.write_bytes(data)
    return file.read_bytes()


def get(url):
    data = fetch(url, "text/html")
    return None if data is None else BeautifulSoup(data, "html.parser")


def get_json(url):
    data = fetch(url, "application/json")
    return None if data is None else json.loads(data)


def get_text(url):
    data = fetch(url, "text/plain")
    return None if data is None else data.decode("utf-8", "replace")


class Reader:
    """What a collector may ask for: one page, one public feed or one plain text of its own hosts."""

    page = staticmethod(get)
    json = staticmethod(get_json)
    text = staticmethod(get_text)


def source_for(s):
    v = s["theatre"]
    if v.startswith("piccolo-"):
        return "piccolo"
    if v in ["teatro-argentina", "teatro-india", "teatro-valle", "teatro-torlonia"]:
        return v
    for part in [
        "elfo",
        "manzoni",
        "parenti",
        "nazionale",
        "arcimboldi",
        "carcano",
        "scala",
        "sistina",
        "brancaccio",
        "ambra",
    ]:
        if part in v:
            return part
    raise ValueError("unknown venue")


def relevant(s, doc):
    raw = text(doc)
    title = key(s["title"]).split("-")
    labels = key(raw)
    significant = {w for w in title if len(w) >= min(4, max(map(len, title)))}
    return bool(significant) and len(significant.intersection(labels.split("-"))) >= max(
        1, len(significant) // 2
    )


def evidence(day, body):
    d = date.fromisoformat(day)
    return bool(
        re.search(rf"(?<!\d)0?{d.day}(?!\d)", body)
        and (MONTHS[d.month - 1] in body or re.search(rf"[/.-]0?{d.month}(?!\d)", body))
    )


def fully_booked(shop):
    # Some pages also contain a hidden sold-out message template. Count real performances only.
    performances = shop.select("li.performance")
    return bool(performances) and all("sold_out" in row.get("class", []) for row in performances)


@lru_cache(maxsize=400)
def availability(url):
    if urlsplit(url).netloc not in BOX_OFFICES:
        return None
    doc = get(url)
    if not doc or not doc.select_one("h1"):
        return None
    return fully_booked(doc), text(doc).lower()[:3000]


def check(s, doc, hint, parsed):
    """Existing individually selected runs may be narrower than the theatre's season interval."""
    url = s.get("page", DANCE)
    src = source_for(s)
    if doc is None:
        return "uncertain"
    heading = " ".join(text(t) for t in doc.select("title,h1,.evento-date,.event-status,.sold-out")[:5])
    if re.search(r"\b(annullat[oa]|rinviato|sold out|tutto esaurito)\b", heading, re.I):
        return "withdrawn"
    if not relevant(s, doc):
        return "uncertain"
    if src == "scala" and not parsed and doc.select(".cal__run") and "esaurito" in text(doc).lower():
        return "withdrawn"
    if src == "carcano" and not parsed and doc.select("#table tr") and "esaurito" in text(doc).lower():
        return "withdrawn"
    box = availability(s["tickets"])
    if box and box[0]:
        return "withdrawn"
    body = text(doc).lower()
    if src == "parenti":
        # The venue displays its ticket selector dynamically. Its server-rendered heading gives the run.
        if not doc.select_one('button[aria-label^="Acquista"]'):
            return "uncertain"
        body = " ".join(text(t) for t in doc.select("title,h1")).lower()
        if box:
            body += " " + box[1]
    elif src == "sistina":
        if s["tickets"] not in shop_links(doc, url):
            return "uncertain"
        shop = get(s["tickets"])
        if shop is None:
            return "uncertain"
        body += " " + text(shop).lower()
    elif src == "nazionale":
        if not hint or s["tickets"] not in shop_links(doc, url):
            return "uncertain"
        body = hint[1].lower()
    elif src not in ("scala", "carcano") and s["tickets"] not in shop_links(doc, url):
        return "uncertain"
    if src in ("scala", "carcano"):
        return "confirmed" if parsed else "uncertain"
    if parsed and (parsed["last"] < s["first"] or parsed["first"] > s["last"]):
        return "uncertain"
    if (
        parsed
        and parsed["tickets"] == s["tickets"]
        and parsed["first"] <= s["first"] <= s["last"] <= parsed["last"]
    ):
        return "confirmed"
    if all(evidence(s[k], body) for k in ("first", "last")):
        return "confirmed"
    return "uncertain"


def by_host(jobs, fn):
    work = defaultdict(list)
    for job in jobs:
        work[urlsplit(job[1]).netloc].append(job)

    def serial(group):
        results = []
        for args in group:
            try:
                results.extend(fn(*args))
            except UNREADABLE as exc:
                print("Parser skipped", args[0], type(exc).__name__)
        return results

    with ThreadPoolExecutor(5) as pool:
        return [r for result in pool.map(serial, work.values()) for r in result]


def programme_index(source, url):
    queue = [url]
    seen = set()
    while queue and len(seen) < 8:
        page = queue.pop(0)
        if page in seen:
            continue
        seen.add(page)
        doc = get(page)
        if doc is None:
            continue
        for link, hint in discover(source, url, doc, TODAY):
            try:
                address(link, SITES)
            except ValueError:
                continue
            yield source, link, hint
        for u in links(doc, page):
            if re.fullmatch(re.escape(url) + r"(?:\?pg=\d+|\?page=\d+|page/\d+/)", u):
                queue.append(u)


def read(source, url, old, hint):
    doc = get(url)
    if doc is None:
        return
    parsed = None
    try:
        parsed = extract(source, url, doc, hint)
    except (ValueError, AttributeError, IndexError):
        pass
    if old:
        for s in old:
            status = check(s, doc, hint, parsed)
            if status == "confirmed" and parsed and source in ("scala", "carcano") and len(old) == 1:
                s = dict(s, first=parsed["first"], last=parsed["last"])
            yield status, s
    elif parsed:
        if not (
            TODAY.isoformat() <= parsed["last"]
            and parsed["first"] <= (TODAY + timedelta(days=105)).isoformat()
        ):
            return
        span = (date.fromisoformat(parsed["last"]) - date.fromisoformat(parsed["first"])).days
        if span > 45 or re.search(
            "riservat. alle scuole|annullato|tutto esaurito|sold out|rinviato", text(doc)[:3500], re.I
        ):
            return
        if source == "brancaccio" and not doc.select_one("table.schedule-table-aside .day-number"):
            return
        if source in ("arcimboldi", "nazionale") and span > 7:
            return
        if source == "elfo" and (
            "under 30" in text(doc.select_one("h1")).lower() or "prima della prima" in text(doc).lower()[:300]
        ):
            return
        if urlsplit(parsed["tickets"]).netloc in BOX_OFFICES:
            box = availability(parsed["tickets"])
            if not box or box[0]:
                return
        parsed["id"] = parsed["theatre"] + "-" + key(parsed["title"]) + "-" + parsed["first"]
        yield "new", parsed


def refresh(data, pending):
    for city in data["towns"]:
        # The file of version 1.1 (5) had one date for its two towns and no radius.
        city.setdefault("updated", data["updated"])
        city.setdefault("radius", TOWNS[city["id"]]["radius"])
    data["towns"] = [t for t in map(known_town, data["towns"]) if t]
    validate(data)
    old = defaultdict(list)
    for city in data["towns"]:
        if city["id"] not in LEGACY:
            continue
        for s in city["shows"]:
            if s["last"] >= TODAY.isoformat():
                old[s.get("page", DANCE)].append(s)
    jobs = {url: (source_for(shows[0]), url, shows, None) for url, shows in old.items()}
    known = {u.split("?")[0] for u in jobs}
    new_count = defaultdict(int)
    for src, url, hint in by_host(indices(data["towns"], TODAY), programme_index):
        base = url.split("?")[0]
        if url in jobs:
            if hint:
                jobs[url] = (src, url, old.get(url, []), hint)
        elif base not in known and new_count[src] < 65:
            new_count[src] += 1
            known.add(base)
            jobs[url] = (src, url, [], hint)
    # Keep a rolling window. Most shows in the index have ended or already have a record.
    print("Candidates by source", dict(new_count), flush=True)
    results = by_host(jobs.values(), read)
    checked = {s["id"]: (status, s) for status, s in results if status != "new"}
    towns, skipped, failed = [], {}, []
    for city in data["towns"]:
        if city["id"] in LEGACY:
            towns.append(attempt(city, pending, skipped, failed, lambda c: recheck(c, checked, results, pending)))
    others = list(SOURCES)
    before = {t["id"]: t for t in data["towns"]}

    def other(town):
        city = before.get(town) or dict(id=town, updated=None, shows=[])
        return attempt(city, pending, skipped, failed, lambda c: collect(c, SOURCES[town], pending))

    # No two towns share a website, so each keeps its own pauses and all can be read at once.
    with ThreadPoolExecutor(20) as pool:
        towns += [t for t in pool.map(other, others) if t["shows"]]
    # A town whose module was taken out of houses/ leaves the file.
    require(any(t["id"] not in failed for t in towns), "no city could be checked")
    for host in sorted(REFUSED | {h for h, n in ERRORS.items() if n}):
        print("No answer from", host, "- refused" if host in REFUSED else "- errors")
    if skipped:
        print(f"{len(skipped)} unresolved runs retained temporarily. See pending.json for their last verification dates.")
        print("::warning::Some venue pages were inconclusive. The next run will retry them.")
    data = dict(format=1, updated=summary(towns), towns=towns)
    validate(data)
    return data, skipped


def known_town(city):
    """The published town by the rules of today: a module taken out or changed since must not hold up the others."""
    if city["id"] in LEGACY:
        return city
    if city["id"] not in SOURCES:
        print("Taken out", city["id"])
        return None
    venues = {v["id"] for s in SOURCES[city["id"]] for v in s.venues}
    city = dict(city, **TOWNS[city["id"]], shows=[s for s in city["shows"] if s["theatre"] in venues and sound(s, venues, city["id"])])
    return dict(city, theatres=theatres(city)) if city["shows"] else None


def attempt(city, pending, skipped, failed, work):
    """One city. A failure keeps its last good programme with its own old date and holds nobody else up."""
    try:
        shows, unresolved = work(deepcopy(city))
        town = dict(id=city["id"], **TOWNS[city["id"]], updated=TODAY.isoformat(), theatres=theatres(dict(city, shows=shows)), shows=shows)
        validate_town(town, set())
    except Exception as error:  # Whatever it is, it is this town's trouble only.
        failed.append(city["id"])
        print(f"::warning::{city['id']} keeps its programme of {city['updated']}: {type(error).__name__} {error}")
        # No run stays longer without a confirmation than in a town that could be checked.
        left = [s for s in city["shows"] if s["last"] >= TODAY.isoformat() and grace(s["id"], city, pending)]
        if left or city["id"] not in LEGACY:  # The two first towns may never be empty.
            city = dict(city, shows=left)
            city["theatres"] = theatres(city)
        ids = {s["id"] for s in city["shows"]}
        skipped.update({sid: day for sid, day in pending.items() if sid in ids})
        return city
    skipped.update(unresolved)
    return town


def theatres(city):
    """The houses of the sources, or those already in the file for the two first towns."""
    if city["id"] in LEGACY:
        return city["theatres"]
    playing = {s["theatre"] for s in city["shows"]}
    return [v for s in SOURCES[city["id"]] for v in s.venues if v["id"] in playing]


def grace(sid, city, pending):
    """The day a run was last confirmed, or None when that is too long ago."""
    last = pending.get(sid, city["updated"])
    return last if last and (TODAY - date.fromisoformat(last)).days <= DAYS else None


def same_run(a, b):
    return a["theatre"] == b["theatre"] and key(a["title"]) == key(b["title"]) and a["last"] >= b["first"] and b["last"] >= a["first"]


def ordered(shows):
    return sorted(shows, key=lambda s: (s["first"], s["title"]))


def recheck(city, checked, results, pending):
    """Milan and Rome: every known run is looked up on its own page."""
    active = [s for s in city["shows"] if s["last"] >= TODAY.isoformat()]
    venues = {v["id"] for v in city["theatres"]}
    verified, expired, kept, waiting, unresolved = 0, 0, [], {}, defaultdict(int)
    for previous in active:
        sid = previous["id"]
        status, s = checked.get(sid, ("uncertain", previous))
        if status == "withdrawn":
            print("Withdrawn", sid)
            continue
        if status == "confirmed":
            verified += 1
        else:
            unresolved[source_for(s)] += 1
            last = grace(sid, city, pending)
            if not last:
                expired += 1
                continue
            waiting[sid] = last
        if s["last"] >= TODAY.isoformat():
            kept.append(s)
    additions = []
    for status, s in results:
        if status != "new" or s["theatre"] not in venues:
            continue
        if any(r["id"] == s["id"] or r["tickets"] == s["tickets"] or same_run(r, s) for r in kept + additions):
            continue
        additions.append(s)
        print("Added", s["id"])
    print(city["id"], len(active), "active,", verified, "confirmed,", len(additions), "new, unresolved", dict(unresolved))
    # A house that has been silent for too long no longer holds up the others.
    known = len(active) - expired
    require(verified >= known * 0.65 and verified + len(additions) >= 3, "too few independently confirmed runs")
    require(len(kept) >= known * 0.7 and len(additions) <= max(40, len(active) // 2), "unusual programme change")
    return ordered(kept + additions), waiting


def collect(city, sources, pending):
    """Every other town: each source reads its whole programme again. A source that finds too little is treated as broken."""
    active = [s for s in city["shows"] if s["last"] >= TODAY.isoformat()]
    shows, waiting, confirmed, working = [], {}, 0, 0
    for source in sources:
        venues = {v["id"] for v in source.venues}
        before = [s for s in active if s["theatre"] in venues]
        found, whole, canceled = [], True, set()
        missed = sum(MISSED[host] for host in PAGES[city["id"]])
        try:
            for s in source.read(Reader, TODAY):
                if s and NOT_A_SHOW.search(s["title"]):
                    canceled.add(s["tickets"])
                if s and usable(s, venues) and sound(s, venues, city["id"]):
                    found.append(s)
        except UNREADABLE as error:
            whole = False
            print(f"::warning::{source.id} could not be read to the end: {type(error).__name__} {error}")
        gaps = sum(MISSED[host] for host in PAGES[city["id"]]) - missed
        whole = whole and not gaps
        merged, matched = [], set()
        for s in found:
            old = next((o for o in before if o["id"] not in matched and (o["tickets"] == s["tickets"] or same_run(o, s))), None)
            if old:
                matched.add(old["id"])
                # Houses that list only the dates to come would otherwise move the first day of a run that has begun.
                if old["first"] < TODAY.isoformat() and s["first"] > old["first"]:
                    s = dict(s, first=old["first"])
            s = dict(s, id=old["id"] if old else "-".join([s["theatre"], key(s["title"]) or "show", s["first"]]))
            if not any(r["id"] == s["id"] or r["tickets"] == s["tickets"] or same_run(r, s) for r in shows + merged):
                merged.append(s)
        # Below 60 % of the known runs the source counts as broken. In a house with two or three, one that ends is no sign of that.
        works = bool(found) and (len(matched) >= len(before) * 0.6 or (whole and len(before) < 5))
        working += works
        confirmed += len(merged)
        shows += merged
        lost = [o for o in before if o["id"] not in matched and o["tickets"] not in canceled]
        print(("" if works else "::warning::") + f"{source.id}: {len(merged)} runs, {len(merged) - len(matched)} new, {len(lost)} gone" + ("" if works else ", source incomplete") + (f", {gaps} pages without an answer" if gaps else ""))
        if not (works and whole):
            for o in lost:
                last = grace(o["id"], city, pending)
                if last:
                    waiting[o["id"]] = last
                    shows.append(o)
    require(working and confirmed >= 3 and confirmed >= len(shows) * 0.5, "too few independently confirmed runs")
    return ordered(shows), waiting


def sound(s, venues, town):
    """One run with an odd address or title is left out instead of holding up its town."""
    try:
        validate_show(dict(s, id="new"), venues, set(), town)
    except ValueError as error:
        print("Left out", s["title"], error)
        return False
    return True


def usable(s, venues):
    """A run in one of the source's houses that is not over and begins within the season ahead."""
    return (
        s["theatre"] in venues
        and TODAY.isoformat() <= s["last"]
        and s["first"] <= (TODAY + timedelta(days=AHEAD)).isoformat()
        and not NOT_A_SHOW.search(s["title"])
    )


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    data, unresolved = refresh(
        json.loads(PROGRAMME.read_text("utf-8")), json.loads(STATE.read_text("utf-8")) if STATE.exists() else {}
    )
    for path, content in [(PROGRAMME, data), (STATE, unresolved)]:
        path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", "utf-8")

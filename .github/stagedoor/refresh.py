"""Generate one StageDoor list, retaining the last good publication if coverage collapses."""

import json
import os
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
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
from validate import SITES, address, require, validate

ROOT = Path(__file__).resolve().parents[2]
PROGRAMME = ROOT / "stagedoor/shows.json"
STATE = Path(__file__).with_name("pending.json")
BOX_OFFICES = {"ticket.elfo.org", "ticketshop.piccoloteatro.org", "ticketing.teatrofrancoparenti.it"}
FETCH = SITES | BOX_OFFICES | {"ilsistina.18tickets.it"}
TODAY = datetime.now(ZoneInfo("Europe/Rome")).date()
_scratch = TemporaryDirectory(prefix="stage-programme-")
CACHE = Path(os.environ.get("STAGEDOOR_CACHE", _scratch.name))
REFUSED = set()
LAST = {}
ERRORS = defaultdict(int)
DAYS = 14


class Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname != urlsplit(req.full_url).hostname:
            raise ValueError("external redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get(url):
    u = urlsplit(url)
    require(u.scheme == "https" and u.netloc in FETCH and not u.fragment, "unknown host")
    file = CACHE / sha256(url.encode()).hexdigest()
    if not file.exists():
        if u.netloc in REFUSED or ERRORS[u.netloc] >= 3 or os.getenv("OFFLINE"):
            return None
        time.sleep(max(0, LAST.get(u.netloc, 0) + 1.2 - time.monotonic()))
        LAST[u.netloc] = time.monotonic()
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": "StageDoor/1.1 (+https://mattb4906.github.io/app-support/stagedoor/)",
                    "Accept": "text/html",
                },
            )
            with build_opener(Redirects).open(req, timeout=12) as res:
                if res.status != 200 or res.headers.get_content_type() != "text/html":
                    return None
                data = res.read(4_000_001)
                if len(data) > 4_000_000:
                    return None
                file.write_bytes(data)
                ERRORS[u.netloc] = 0
        except HTTPError as e:
            if e.code in (401, 403, 429):
                REFUSED.add(u.netloc)
            if e.code >= 500:
                ERRORS[u.netloc] += 1
            return None
        except (ValueError, OSError):
            ERRORS[u.netloc] += 1
            return None
    return BeautifulSoup(file.read_bytes(), "html.parser")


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
            except (ValueError, TypeError, IndexError, AttributeError, KeyError, OSError) as exc:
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
    validate(data)
    old = defaultdict(list)
    for city in data["towns"]:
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
    skipped = {}
    for city in data["towns"]:
        active = [s for s in city["shows"] if s["last"] >= TODAY.isoformat()]
        venues = {v["id"] for v in city["theatres"]}
        verified, kept, unresolved = 0, [], defaultdict(int)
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
                last = pending.get(sid, data["updated"])
                if (TODAY - date.fromisoformat(last)).days > DAYS:
                    continue
                skipped[sid] = last
            if s["last"] >= TODAY.isoformat():
                kept.append(s)
        additions = []
        for status, s in results:
            if status != "new" or s["theatre"] not in venues:
                continue
            if any(
                r["id"] == s["id"]
                or r["tickets"] == s["tickets"]
                or (
                    r["theatre"] == s["theatre"]
                    and key(r["title"]) == key(s["title"])
                    and r["last"] >= s["first"]
                    and s["last"] >= r["first"]
                )
                for r in kept + additions
            ):
                continue
            additions.append(s)
            print("Added", s["id"])
        print(
            city["id"],
            len(active),
            "active,",
            verified,
            "confirmed,",
            len(additions),
            "new, unresolved",
            dict(unresolved),
        )
        city["shows"] = sorted(kept + additions, key=lambda s: (s["first"], s["title"]))
        require(
            verified >= len(active) * 0.65 and verified + len(additions) >= 3,
            "too few independently confirmed runs in " + city["id"],
        )
        require(
            len(kept) >= len(active) * 0.7 and len(additions) <= max(40, len(active) // 2),
            "unusual programme change",
        )
    if skipped:
        print(
            f"{len(skipped)} unresolved runs retained temporarily. See pending.json for their last verification dates."
        )
        print("::warning::Some venue pages were inconclusive. The next run will retry them.")
    data["updated"] = TODAY.isoformat()
    validate(data)
    return data, skipped


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    data, unresolved = refresh(
        json.loads(PROGRAMME.read_text()), json.loads(STATE.read_text()) if STATE.exists() else {}
    )
    for path, content in [(PROGRAMME, data), (STATE, unresolved)]:
        path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n")

#!/usr/bin/env python3
"""Checks lotteries.json, the hand-kept list of lotteries, rush and other low-price tickets.

    python3 lotteries_check.py [FILE] [--max-age DAYS] [--today YYYY-MM-DD]

Reads the file only, never the network. Ends with 0 when all is well, 1 when something is wrong or an
entry was checked more than DAYS days ago, 2 when the file or the command cannot be read.
The rules are those of the app's reader, which leaves out silently what it cannot read, and a little stricter.
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

TOWN = ("id", "name", "country", "zone", "latitude", "longitude", "radius", "offers")
OFFER = ("id", "title", "otherTitles", "theatre", "town", "last", "kind", "where", "by", "price", "priceTo", "currency",
         "opens", "closes", "draws", "payWithinMinutes", "tickets", "who", "needs", "onlySome", "link", "checked", "source")
KINDS = ("lottery", "rush", "standingRoom", "payWhatYouCan", "lowPrice")
PLACES = ("web", "app", "boxOffice")
WHO = ("everyone", "student", "senior", "under25", "under30", "teen", "veteran")
NEEDS = ("photoID", "studentID", "account", "adult", "usResident")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
# Each way to name a moment: its fields and the numbers they may hold.
WAYS = {
    "daysBefore": {"daysBefore": (0, 14)},
    "minutesBefore": {"minutesBefore": (0, 2880)},
    "weekday": {"weeksBefore": (0, 4)},
    "dayOfMonth": {"dayOfMonth": (1, 31), "monthsBefore": (0, 2)},
}
CURTAIN = 20 * 60  # an evening at eight, to see whether the moments are in order
FIRST_LAST = date(2027, 1, 5)  # no show that ended before the list began
LONGEST_RUN = 730  # days after the check; nobody announces a last day later than that
# Country, clock and place of the towns the list has. Another town is only checked for its form until it is added here.
PLACES_OF_TOWNS = {
    "new-york": ("US", "America/New_York", 40.759, -73.986),
    "los-angeles": ("US", "America/Los_Angeles", 34.052, -118.244),
}
# Hosts of which only the front page may be named: their terms, or what the design says.
FRONT_PAGES = {
    "telecharge.com": ("Telecharge", "https://rush.telecharge.com/"),
    "broadwayinhollywood.com": ("the Pantages", "https://www.broadwayinhollywood.com/"),
}


def is_whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_text(value):
    return isinstance(value, str) and value != "" and value == value.strip()


def day_of(value):
    """A date written YYYY-MM-DD, or None."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date(*map(int, value.split("-")))
    except ValueError:
        return None


def is_link(value):
    if not is_text(value) or not value.startswith("https://") or re.search(r"[\s<>\"\\]", value):
        return False
    try:
        parts = urlsplit(value)
        host = host_of(value)
        # The last part of a name is never a number, so an IP address is no link.
        return "." in host and re.fullmatch(r"(?!.*\.\.)[a-z0-9.-]*\.[a-z][a-z0-9-]*", host) is not None and parts.username is None and parts.port is None
    except ValueError:
        return False


def host_of(link):
    """The host in small letters, without the final dot that means the same place."""
    host = urlsplit(link).hostname or ""
    return host[:-1] if host.endswith(".") else host


def is_of(host, owner):
    return host == owner or host.endswith("." + owner)


def link_problems(name, link):
    if not is_link(link):
        return [f"{name} is not an https address"]
    host = host_of(link)
    if is_of(host, "socialtoaster.com"):
        return [f"{name}: not socialtoaster.com, which only runs the form behind a lottery"]
    return [f"{name}: of {who} only {front}" for owner, (who, front) in FRONT_PAGES.items() if is_of(host, owner) and link != front]


def moment_problems(moment, weekend_days):
    if not isinstance(moment, dict):
        return ["is not a moment"]
    ways = [way for way in WAYS if way in moment]
    if len(ways) != 1:
        return ["needs exactly one of " + ", ".join(WAYS)]
    way, found = ways[0], []
    needed = set(WAYS[way]) | {way} | (set() if way == "minutesBefore" else {"at"})
    allowed = needed | ({"weekendDaysOn"} if way == "daysBefore" else set())
    found += [f"lacks {name}" for name in sorted(needed - set(moment))]
    found += [f"has the unknown field {name}" for name in sorted(set(moment) - allowed)]
    for name, (low, high) in WAYS[way].items():
        if name in moment and not (is_whole(moment[name]) and low <= moment[name] <= high):
            found.append(f"{name} is not a whole number from {low} to {high}")
    if "at" in needed and "at" in moment and not (isinstance(moment["at"], str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", moment["at"])):
        found.append("at is not an hour like 09:00")
    if way == "weekday" and moment["weekday"] not in WEEKDAYS:
        found.append("weekday is not a day of the week")
    if "weekendDaysOn" in moment:
        if moment["weekendDaysOn"] not in WEEKDAYS:
            found.append("weekendDaysOn is not a day of the week")
        if not weekend_days:
            found.append("weekendDaysOn needs weekendDays in the entry")
    return found


def moment_for(moment, day, weekend_days):
    """The moment of a performance at eight in the evening of that day, on the theatre's clock."""
    if "minutesBefore" in moment:
        return datetime(day.year, day.month, day.day) + timedelta(minutes=CURTAIN - moment["minutesBefore"])
    hour, minute = map(int, moment["at"].split(":"))
    if "daysBefore" in moment:
        back = moment["daysBefore"]
        if "weekendDaysOn" in moment and WEEKDAYS[day.weekday()] in weekend_days:
            back = (day.weekday() - WEEKDAYS.index(moment["weekendDaysOn"])) % 7 or 7
        then = day - timedelta(days=back)
    elif "weekday" in moment:
        then = day + timedelta(days=WEEKDAYS.index(moment["weekday"]) - day.weekday() - 7 * moment["weeksBefore"])
    else:
        months = day.year * 12 + day.month - 1 - moment["monthsBefore"]
        first = date(months // 12, months % 12 + 1, 1)
        length = ((first + timedelta(days=31)).replace(day=1) - first).days
        then = first.replace(day=min(moment["dayOfMonth"], length))
    return datetime(then.year, then.month, then.day, hour, minute)


def order_problems(offer, weekend_days, checked):
    """Closing and draws come after the opening and before the performance, the last draw not before entry closes, and draws stand in order."""
    found = []
    for step in range(7):
        day = date(checked.year, checked.month, 11) + timedelta(days=step)
        at = {name: moment_for(offer[name], day, weekend_days) for name in ("opens", "closes") if offer[name]}
        draws = [moment_for(draw, day, weekend_days) for draw in offer["draws"] or []]
        if "opens" in at and "closes" in at and at["closes"] <= at["opens"]:
            found.append("closes is not after opens")
        if "opens" in at and any(draw <= at["opens"] for draw in draws):
            found.append("a draw is not after opens")
        if draws != sorted(draws):
            found.append("draws are not in order")
        curtain = datetime(day.year, day.month, day.day) + timedelta(minutes=CURTAIN)
        found += [f"{name} is not before the performance" for name in ("opens", "closes") if name in at and at[name] >= curtain]
        if any(draw >= curtain for draw in draws):
            found.append("a draw is not before the performance")
        if "closes" in at and draws and max(draws) < at["closes"]:
            found.append("the last draw is before entry closes")
    return sorted(set(found))


def words_problems(name, value, allowed, may_be_empty):
    if not isinstance(value, list) or not all(isinstance(word, str) for word in value):
        return [f"{name} is not a list of words"]
    found = [f"{name} has the unknown value {word}" for word in value if word not in allowed]
    if len(set(value)) != len(value):
        found.append(f"{name} names something twice")
    if not value and not may_be_empty:
        found.append(f"{name} is empty")
    return found


def offer_problems(offer, today):
    found = [f"lacks {name}" for name in OFFER if name not in offer]
    found += [f"has the unknown field {name}" for name in offer if name not in OFFER + ("weekendDays",)]
    if found:
        return found
    if not (isinstance(offer["id"], str) and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", offer["id"])):
        found.append("id is not made of small letters, digits and single hyphens")
    if not is_text(offer["theatre"]):
        found.append("theatre is missing")
    found += [f"{name} is neither a text nor null" for name in ("title", "town", "by") if offer[name] is not None and not is_text(offer[name])]
    others = offer["otherTitles"]
    if not isinstance(others, list) or not all(is_text(other) for other in others):
        found.append("otherTitles is not a list of texts")
    elif others and offer["title"] is None:
        found.append("otherTitles without a title")
    elif offer["title"] in others or len(set(others)) != len(others):
        found.append("otherTitles repeats a title")
    if offer["kind"] not in KINDS:
        found.append(f"unknown kind {offer['kind']}")
    if offer["where"] not in PLACES:
        found.append(f"unknown where {offer['where']}")
    if offer["where"] == "app" and offer["by"] is None:
        found.append("where is app, but by does not name it")

    checked, last = day_of(offer["checked"]), day_of(offer["last"])
    if checked is None:
        found.append("checked is not a date like 2026-12-28")
    elif checked > today:
        found.append("checked is in the future")
    if offer["last"] is not None:
        if last is None:
            found.append("last is neither a date like 2027-01-31 nor null")
        elif checked and last < checked:
            found.append("last is before checked")
        elif last < FIRST_LAST:
            found.append(f"last is before {FIRST_LAST}")
        elif checked and (last - checked).days > LONGEST_RUN:
            found.append(f"last is more than {LONGEST_RUN} days after checked")
        if offer["title"] is None:
            found.append("last without a title")

    prices = {name: offer[name] for name in ("price", "priceTo") if offer[name] is not None}
    wrong = [name for name, value in prices.items() if not (isinstance(value, str) and re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,2})?", value))]
    found += [f"{name} is not an amount like 45 or 20.64, written as text" for name in wrong]
    found += [f"{name} is not above 0" for name, value in prices.items() if name not in wrong and float(value) == 0]
    if "priceTo" in prices and "price" not in prices:
        found.append("priceTo without a price")
    elif len(prices) == 2 and not wrong and float(prices["priceTo"]) <= float(prices["price"]):
        found.append("priceTo is not above price")
    if not (isinstance(offer["currency"], str) and re.fullmatch(r"[A-Z]{3}", offer["currency"])):
        found.append("currency is not a code like USD")

    weekend_days, moments = offer.get("weekendDays", []), []
    if "weekendDays" in offer:
        moments += words_problems("weekendDays", weekend_days, WEEKDAYS, False)
        if '"weekendDaysOn"' not in json.dumps([offer["opens"], offer["closes"], offer["draws"]]):
            moments.append("weekendDays is not used by any moment")
    for name in ("opens", "closes"):
        if offer[name] is not None:
            moments += [f"{name} {problem}" for problem in moment_problems(offer[name], weekend_days)]
    if offer["draws"] is not None:
        if not isinstance(offer["draws"], list) or not offer["draws"]:
            moments.append("draws is neither null nor a list of moments")
        else:
            moments += [f"draws {problem}" for draw in offer["draws"] for problem in moment_problems(draw, weekend_days)]
    if not moments and checked:
        moments = order_problems(offer, weekend_days, checked)
    found += moments

    for name, high in (("payWithinMinutes", 10080), ("tickets", 20)):
        if offer[name] is not None and not (is_whole(offer[name]) and 1 <= offer[name] <= high):
            found.append(f"{name} is neither a whole number from 1 to {high} nor null")
    found += words_problems("who", offer["who"], WHO, False)
    if isinstance(offer["who"], list) and "everyone" in offer["who"] and len(offer["who"]) > 1:
        found.append("who names everyone and others")
    found += words_problems("needs", offer["needs"], NEEDS, True)
    if offer["who"] == ["student"] and isinstance(offer["needs"], list) and "studentID" not in offer["needs"]:
        found.append("who is student only, but needs does not name studentID")
    if not isinstance(offer["onlySome"], bool):
        found.append("onlySome is not true or false")
    for name in ("link", "source"):
        found += link_problems(name, offer[name])
    return found


def town_problems(town):
    found = [f"lacks {name}" for name in TOWN if name not in town]
    found += [f"has the unknown field {name}" for name in town if name not in TOWN]
    if found:
        return found
    if not (isinstance(town["id"], str) and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", town["id"])):
        found.append("id is not made of small letters, digits and single hyphens")
    if not is_text(town["name"]):
        found.append("name is missing")
    if not (isinstance(town["country"], str) and re.fullmatch(r"[A-Z]{2}", town["country"])):
        found.append("country is not a code like US")
    zone = town["zone"]
    if not (isinstance(zone, str) and re.fullmatch(r"[A-Za-z_]+(/[A-Za-z_+\-0-9]+)+", zone)) or not zone_exists(zone):
        found.append("zone is not a time zone like America/New_York")
    for name, low, high in (("latitude", -90, 90), ("longitude", -180, 180), ("radius", 1, 100)):
        if not is_number(town[name]) or not low <= town[name] <= high:
            found.append(f"{name} is not a number from {low} to {high}")
    if town["latitude"] == 0 and town["longitude"] == 0:
        found.append("the place is 0, 0")
    if isinstance(town["id"], str) and town["id"] in PLACES_OF_TOWNS:
        country, clock, latitude, longitude = PLACES_OF_TOWNS[town["id"]]
        if town["country"] != country:
            found.append(f"country is not {country}")
        if zone != clock:
            found.append(f"zone is not {clock}")
        for name, right in (("latitude", latitude), ("longitude", longitude)):
            if is_number(town[name]) and abs(town[name] - right) > 0.5:
                found.append(f"{name} is not near {right}")
    if not isinstance(town["offers"], list):
        found.append("offers is not a list")
    elif not town["offers"]:
        found.append("the town has no offers")
    return found


def together_problems(data):
    """What only shows when entries are compared: one offer twice, one show with two last days, one house in two towns."""
    found, same, lasts, houses = [], {}, {}, {}
    for town, offer in offers(data):
        name = f"{town.get('id')}/{offer.get('id')}"
        values = {field: json.dumps(offer.get(field), sort_keys=True) for field in ("title", "theatre", "kind", "where", "by", "last")}
        who = offer.get("who")
        values["who"] = json.dumps(sorted(who) if isinstance(who, list) and all(isinstance(word, str) for word in who) else who)
        show = (town.get("id"), values["title"], values["theatre"])
        key = show + tuple(values[field] for field in ("kind", "where", "by", "who"))
        if key in same:
            found.append(f"{name}: the same offer as {same[key]}")
        same.setdefault(key, name)
        if offer.get("title") is not None and lasts.setdefault(show, (values["last"], name))[0] != values["last"]:
            found.append(f"{name}: another last day than {lasts[show][1]}, the same show")
        if houses.setdefault(values["theatre"], (town.get("id"), name))[0] != town.get("id"):
            found.append(f"{name}: the theatre stands in another town at {houses[values['theatre']][1]}")
    return found


def zone_exists(name):
    if ZoneInfo is None:
        return True
    try:
        ZoneInfo(name)
        return True
    except Exception:
        # A machine without any time zone data cannot tell; then the form of the name has to do.
        try:
            ZoneInfo("Europe/Rome")
        except Exception:
            return True
        return False


def once(pairs):
    """A field written twice in one entry would win silently."""
    names = [name for name, _ in pairs]
    double = sorted({name for name in names if names.count(name) > 1})
    if double:
        raise ValueError("the field " + ", ".join(double) + " is written twice in one entry")
    return dict(pairs)


def constant(name):
    raise ValueError(name + " is not a number")


def read(text):
    return json.loads(text, object_pairs_hook=once, parse_constant=constant)


def offers(data):
    """(town, offer) for everything that looks like an offer."""
    for town in data.get("towns", []) if isinstance(data, dict) and isinstance(data.get("towns"), list) else []:
        for offer in town.get("offers", []) if isinstance(town, dict) and isinstance(town.get("offers"), list) else []:
            if isinstance(offer, dict):
                yield town, offer


def problems(data, today):
    if not isinstance(data, dict):
        return ["the file is not an object"]
    found = [f"the file has the unknown field {name}" for name in data if name not in ("format", "towns")]
    if not is_whole(data.get("format")) or data["format"] != 1:
        found.append("format is not 1")
    if not isinstance(data.get("towns"), list) or not data["towns"]:
        return found + ["towns is not a list with towns"]
    towns, ids = set(), set()
    for number, town in enumerate(data["towns"], 1):
        if not isinstance(town, dict):
            found.append(f"town {number} is not an object")
            continue
        name = str(town.get("id") or f"town {number}")
        found += [f"{name}: {problem}" for problem in town_problems(town)]
        if name in towns:
            found.append(f"{name}: the id of the town is used twice")
        towns.add(name)
        for place, offer in enumerate(town["offers"] if isinstance(town.get("offers"), list) else [], 1):
            if not isinstance(offer, dict):
                found.append(f"{name}: offer {place} is not an object")
                continue
            key = str(offer.get("id") or f"offer {place}")
            found += [f"{name}/{key}: {problem}" for problem in offer_problems(offer, today)]
            if key in ids:
                found.append(f"{name}/{key}: the id is used twice")
            ids.add(key)
    return found + together_problems(data)


def too_old(data, today, days):
    """Entries checked more than so many days ago, the oldest first. Entries whose show has ended need no new check."""
    found = []
    for town, offer in offers(data):
        checked, last = day_of(offer.get("checked")), day_of(offer.get("last"))
        if checked and (today - checked).days > days and not (last and last < today):
            found.append(((today - checked).days, f"{town.get('id')}/{offer.get('id')}", offer["checked"]))
    return sorted(found, key=lambda entry: (-entry[0], entry[1]))


def whole_days(text):
    if not re.fullmatch(r"[0-9]{1,4}", text):
        raise argparse.ArgumentTypeError("a number of days, 0 or more")
    return int(text)


def a_day(text):
    found = day_of(text)
    if found is None:
        raise argparse.ArgumentTypeError("a date like 2026-12-28")
    return found


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Checks lotteries.json. Reads the file only, never the network.")
    parser.add_argument("file", nargs="?", type=Path, default=Path(__file__).with_name("lotteries.json"))
    parser.add_argument("--max-age", type=whole_days, metavar="DAYS", help="fail when an entry was checked more than DAYS days ago")
    parser.add_argument("--today", type=a_day, default=None, metavar="DATE", help="the day to count from, otherwise today in UTC")
    options = parser.parse_args(arguments)
    # The latest day anywhere on earth, so that a check made this evening in Los Angeles or this morning in Italy is not "in the future".
    today = options.today or datetime.now(timezone.utc).date()
    latest = options.today or (datetime.now(timezone.utc) + timedelta(hours=14)).date()
    try:
        data = read(options.file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        print(f"{options.file}: cannot be read: {error}", file=sys.stderr)
        return 2
    wrong = problems(data, latest)
    old = [] if options.max_age is None else too_old(data, today, options.max_age)
    for problem in wrong:
        print("WRONG  " + problem)
    for age, name, checked in old:
        print(f"OLD    {name}: checked {checked}, {age} days ago")
    count = len(list(offers(data)))
    print(f"{count} offers, {len(wrong)} wrong, {len(old)} too old")
    return 1 if wrong or old else 0


if __name__ == "__main__":
    sys.exit(main())

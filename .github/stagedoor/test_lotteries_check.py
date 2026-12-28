"""python3 -m unittest test_lotteries_check, or run this file. No network."""
import contextlib
import copy
import io
import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import lotteries_check as check

TODAY = date(2026, 12, 28)
WICKED = {
    "id": "wicked-lottery", "title": "Wicked", "otherTitles": [], "theatre": "Gershwin Theatre", "town": None, "last": None,
    "kind": "lottery", "where": "web", "by": "Broadway Direct", "price": "55", "priceTo": None, "currency": "USD",
    "opens": {"daysBefore": 1, "at": "09:00"}, "closes": {"daysBefore": 1, "at": "15:00"}, "draws": [{"daysBefore": 1, "at": "15:00"}],
    "payWithinMinutes": 60, "tickets": 2, "who": ["everyone"], "needs": ["photoID"], "onlySome": True,
    "link": "https://wickedthemusical.com/tickets/", "checked": "2026-12-28", "source": "https://wickedthemusical.com/faqs/",
}
HAMILTON = {**WICKED, "id": "hamilton-lottery", "title": "Hamilton", "theatre": "Richard Rodgers Theatre"}
TOWN = {"id": "new-york", "name": "New York", "country": "US", "zone": "America/New_York", "latitude": 40.759, "longitude": -73.986, "radius": 25}
ANGELES = {"id": "los-angeles", "name": "Los Angeles", "country": "US", "zone": "America/Los_Angeles", "latitude": 34.052, "longitude": -118.244, "radius": 60}


def whole(*offers, **town):
    return {"format": 1, "towns": [{**TOWN, **town, "offers": list(offers)}]}


def found(**changes):
    return check.problems(whole({**copy.deepcopy(WICKED), **changes}), TODAY)


class Offers(unittest.TestCase):
    def wrong(self, part, **changes):
        self.assertTrue(any(part in problem for problem in found(**changes)), f"{part!r} not in {found(**changes)}")

    def test_the_example_of_the_design_is_right(self):
        self.assertEqual(found(), [])

    def test_a_missing_field_and_an_unknown_field(self):
        entry = copy.deepcopy(WICKED)
        del entry["who"]
        entry["prize"] = "55"
        self.assertEqual(check.problems(whole(entry), TODAY),
                         ["new-york/wicked-lottery: lacks who", "new-york/wicked-lottery: has the unknown field prize"])

    def test_ids(self):
        for id in ("Wicked", "wicked lottery", "wicked--lottery", "-wicked", "", 5, None):
            self.wrong("id is not made", id=id)
        self.assertIn("new-york/wicked-lottery: the id is used twice", check.problems(whole(WICKED, WICKED), TODAY))

    def test_the_same_id_in_two_towns(self):
        data = whole(WICKED)
        data["towns"].append({**ANGELES, "offers": [{**HAMILTON, "id": "wicked-lottery"}]})
        self.assertEqual(check.problems(data, TODAY), ["los-angeles/wicked-lottery: the id is used twice"])

    def test_dates(self):
        for day in ("2026-2-28", "2026-02-30", "28.12.2026", 20261228, None, "2026-12-28\n"):
            self.wrong("checked is not a date", checked=day)
        self.wrong("checked is in the future", checked="2026-12-29")
        self.wrong("last is before checked", last="2026-12-27")
        self.wrong("last is neither", last="soon")
        self.wrong("last without a title", title=None, last="2027-01-31")
        self.wrong("last is before 2027-01-05", last="2026-12-31")
        self.wrong("last is before 2027-01-05", last="2027-01-04")
        self.wrong("last is more than 730 days after checked", last="2199-01-01")
        for day in ("2027-01-05", "2028-12-27"):
            self.assertEqual(found(last=day), [])

    def test_allowed_values(self):
        self.wrong("unknown kind", kind="raffle")
        self.wrong("unknown kind", kind=None)
        self.wrong("unknown where", where="phone")
        self.wrong("who has the unknown value under40", who=["under40"])
        self.wrong("who is empty", who=[])
        self.wrong("who names everyone and others", who=["everyone", "student"])
        self.wrong("who names something twice", who=["student", "student"])
        self.wrong("needs has the unknown value passport", needs=["passport"])
        self.wrong("needs is not a list", needs="photoID")
        self.wrong("onlySome", onlySome=1)
        self.wrong("by does not name it", where="app", by=None)

    def test_a_student_brings_a_student_id(self):
        self.wrong("does not name studentID", who=["student"], needs=["photoID"])
        self.assertEqual(found(who=["student"], needs=["studentID"]), [])
        self.assertEqual(found(who=["student", "senior"], needs=["photoID"]), [])

    def test_titles(self):
        self.assertEqual(found(title=None), [])
        self.wrong("title is neither", title="")
        self.wrong("title is neither", title=" Wicked")
        self.wrong("otherTitles without a title", title=None, otherTitles=["Wicked"])
        self.wrong("otherTitles repeats", otherTitles=["Wicked"])
        self.wrong("otherTitles is not a list", otherTitles=None)
        self.wrong("theatre is missing", theatre=None)

    def test_prices(self):
        self.assertEqual(found(price="20.64"), [])
        self.assertEqual(found(price="10", priceTo="40"), [])
        self.assertEqual(found(price=None), [])
        for price in (55, "$55", "55,00", "-5", "55.123", "", "٥٥"):
            self.wrong("price is not an amount", price=price)
        for price in ("0", "0.00"):
            self.wrong("price is not above 0", price=price)
        self.wrong("priceTo without a price", price=None, priceTo="40")
        self.wrong("priceTo is not above price", price="100", priceTo="40")
        self.wrong("currency", currency="usd")

    def test_numbers(self):
        for number in (0, 21, 2.0, "2", True):
            self.wrong("tickets", tickets=number)
        self.wrong("payWithinMinutes", payWithinMinutes=0)
        self.wrong("payWithinMinutes", payWithinMinutes=10081)

    def test_links(self):
        for link in ("http://wickedthemusical.com/", "wickedthemusical.com", "https://", "https://a b.com/", "https://me@wicked.com/", None, "javascript:alert(1)"):
            self.wrong("link is not an https address", link=link)
        self.wrong("source is not an https address", source=None)
        self.wrong("Telecharge", link="https://www.telecharge.com/Broadway")
        self.wrong("Pantages", link="https://www.broadwayinhollywood.com/buy/special-offers")
        self.assertEqual(found(link="https://rush.telecharge.com/"), [])
        self.assertEqual(found(link="https://www.broadwayinhollywood.com/", source="https://www.broadwayinhollywood.com/"), [])
        self.wrong("source: of the Pantages", source="https://www.broadwayinhollywood.com/buy/special-offers")
        self.wrong("source: of Telecharge", source="https://www.telecharge.com/Broadway")

    def test_links_in_disguise(self):
        self.wrong("link: of Telecharge", link="https://rush.telecharge.com./lottery")
        self.wrong("link: of the Pantages", link="https://broadwayinhollywood.com./buy")
        for link in ("https://my.socialtoaster.com/st/", "https://socialtoaster.com", "https://MY.SocialToaster.com./x"):
            self.wrong("link: not socialtoaster.com", link=link)
            self.wrong("source: not socialtoaster.com", source=link)
        for link in ("https://192.168.1.1/", "https://192.168.1.1./", "https://[2606:4700::1111]/", "https://3232235777/", "https://a..com/"):
            self.wrong("link is not an https address", link=link)
        self.assertEqual(found(link="https://nottelecharge.com/lottery"), [])


class Moments(unittest.TestCase):
    def wrong(self, part, moment, **changes):
        problems = found(opens=moment, closes=None, draws=None, **changes)
        self.assertTrue(any(part in problem for problem in problems), f"{part!r} not in {problems}")

    def test_the_four_ways(self):
        for moment in ({"daysBefore": 0, "at": "00:00"}, {"daysBefore": 14, "at": "23:59"}, {"minutesBefore": 30},
                       {"weekday": "friday", "at": "10:00", "weeksBefore": 2}, {"dayOfMonth": 15, "at": "00:00", "monthsBefore": 2}):
            self.assertEqual(found(opens=moment, closes=None, draws=None), [], moment)

    def test_what_is_no_moment(self):
        self.wrong("is not a moment", "09:00")
        self.wrong("needs exactly one", {"at": "09:00"})
        self.wrong("needs exactly one", {"daysBefore": 1, "minutesBefore": 30, "at": "09:00"})
        self.wrong("lacks at", {"daysBefore": 1})
        self.wrong("lacks weeksBefore", {"weekday": "friday", "at": "10:00"})
        self.wrong("lacks monthsBefore", {"dayOfMonth": 14, "at": "10:00"})
        self.wrong("unknown field at", {"minutesBefore": 30, "at": "10:00"})
        self.wrong("unknown field zone", {"daysBefore": 1, "at": "10:00", "zone": "x"})

    def test_values_out_of_range(self):
        for days in (-1, 15, 1.0, "1", True, None):
            self.wrong("daysBefore is not a whole number", {"daysBefore": days, "at": "09:00"})
        for hour in ("9:00", "24:00", "09:60", "09:00:00", "noon", None, 900):
            self.wrong("at is not an hour", {"daysBefore": 1, "at": hour})
        self.wrong("minutesBefore is not", {"minutesBefore": 2881})
        self.wrong("weekday is not", {"weekday": "Friday", "at": "10:00", "weeksBefore": 1})
        self.wrong("dayOfMonth is not", {"dayOfMonth": 32, "at": "10:00", "monthsBefore": 1})

    def test_the_weekend(self):
        friday = {"daysBefore": 1, "at": "09:30", "weekendDaysOn": "friday"}
        self.assertEqual(found(opens=None, closes=friday, draws=None, weekendDays=["saturday", "sunday"]), [])
        self.wrong("needs weekendDays", friday)
        self.wrong("weekendDays has the unknown value", friday, weekendDays=["weekend"])
        self.wrong("weekendDaysOn is not", {**friday, "weekendDaysOn": 5}, weekendDays=["sunday"])
        self.wrong("weekendDays is not used", {"daysBefore": 1, "at": "09:30"}, weekendDays=["sunday"])

    def test_draws(self):
        for draws in ([], {"daysBefore": 1, "at": "15:00"}, "15:00"):
            self.assertIn("new-york/wicked-lottery: draws is neither null nor a list of moments", found(draws=draws))
        self.assertEqual(found(draws=None), [])

    def test_the_order(self):
        self.assertIn("new-york/wicked-lottery: closes is not after opens", found(closes={"daysBefore": 1, "at": "09:00"}))
        self.assertIn("new-york/wicked-lottery: a draw is not after opens", found(draws=[{"daysBefore": 2, "at": "15:00"}]))
        self.assertIn("new-york/wicked-lottery: draws are not in order", found(draws=[{"daysBefore": 1, "at": "15:00"}, {"daysBefore": 1, "at": "10:00"}]))

    def test_nothing_after_the_curtain(self):
        late = {"daysBefore": 0, "at": "23:59"}
        self.assertIn("new-york/wicked-lottery: closes is not before the performance", found(closes=late, draws=None))
        self.assertIn("new-york/wicked-lottery: a draw is not before the performance", found(draws=[late]))
        self.assertIn("new-york/wicked-lottery: opens is not before the performance", found(opens=late, closes=None, draws=None))
        self.assertEqual(found(closes={"daysBefore": 0, "at": "17:00"}, draws=[{"daysBefore": 0, "at": "17:30"}]), [])

    def test_the_last_draw_does_not_come_before_the_closing(self):
        early, closing = {"daysBefore": 1, "at": "10:00"}, {"daysBefore": 1, "at": "15:00"}
        self.assertEqual(found(draws=[early]), ["new-york/wicked-lottery: the last draw is before entry closes"])
        self.assertEqual(found(draws=[early, closing]), [])

    def test_what_a_moment_means(self):
        def at(day, moment, weekend=()):
            return check.moment_for(moment, day, weekend)
        friday = {"daysBefore": 1, "at": "09:30", "weekendDaysOn": "friday"}
        self.assertEqual(at(date(2027, 1, 10), friday, ["saturday", "sunday"]), datetime(2027, 1, 8, 9, 30))
        self.assertEqual(at(date(2027, 1, 13), friday, ["saturday", "sunday"]), datetime(2027, 1, 12, 9, 30))
        self.assertEqual(at(date(2027, 1, 10), {"weekday": "friday", "at": "10:00", "weeksBefore": 2}), datetime(2026, 12, 25, 10))
        self.assertEqual(at(date(2027, 1, 10), {"dayOfMonth": 15, "at": "00:00", "monthsBefore": 2}), datetime(2026, 11, 15))
        self.assertEqual(at(date(2027, 3, 10), {"dayOfMonth": 31, "at": "12:00", "monthsBefore": 1}), datetime(2027, 2, 28, 12))
        self.assertEqual(at(date(2027, 1, 10), {"minutesBefore": 30}), datetime(2027, 1, 10, 19, 30))


class Whole(unittest.TestCase):
    def test_the_file(self):
        self.assertEqual(check.problems([], TODAY), ["the file is not an object"])
        self.assertIn("format is not 1", check.problems({**whole(WICKED), "format": 2}, TODAY))
        self.assertIn("format is not 1", check.problems({**whole(WICKED), "format": True}, TODAY))
        self.assertIn("the file has the unknown field updated", check.problems({**whole(WICKED), "updated": "x"}, TODAY))
        self.assertIn("towns is not a list with towns", check.problems({"format": 1, "towns": []}, TODAY))
        self.assertIn("new-york: offer 1 is not an object", check.problems(whole("Wicked"), TODAY))

    def test_towns(self):
        for changes, part in (({"latitude": 91}, "latitude"), ({"longitude": -181}, "longitude"), ({"latitude": "40"}, "latitude"),
                              ({"latitude": 0, "longitude": 0}, "0, 0"), ({"radius": 0}, "radius"), ({"radius": 101}, "radius"),
                              ({"country": "USA"}, "country"), ({"zone": "New York"}, "zone"), ({"id": "New York"}, "id is not"), ({"name": ""}, "name")):
            problems = check.problems(whole(WICKED, **changes), TODAY)
            self.assertTrue(any(part in problem for problem in problems), (changes, problems))
        self.assertIn("new-york: has the unknown field updated", check.problems(whole(WICKED, updated="x"), TODAY))
        data = whole()
        self.assertIn("new-york: the id of the town is used twice", check.problems({**data, "towns": data["towns"] * 2}, TODAY))

    def test_a_known_town_stands_where_it_is(self):
        for changes, part in (({"zone": "America/Los_Angeles"}, "zone is not America/New_York"), ({"longitude": 73.986}, "longitude is not near"),
                              ({"latitude": -40.759}, "latitude is not near"), ({"country": "CA"}, "country is not US")):
            self.assertIn(part, " ".join(check.problems(whole(WICKED, **changes), TODAY)))

    def test_a_town_without_offers(self):
        self.assertEqual(check.problems(whole(), TODAY), ["new-york: the town has no offers"])

    def test_the_same_offer_twice(self):
        again = {**WICKED, "id": "wicked-again", "price": "45"}
        self.assertEqual(check.problems(whole(WICKED, again), TODAY), ["new-york/wicked-again: the same offer as new-york/wicked-lottery"])
        for changes in ({"kind": "rush"}, {"where": "boxOffice"}, {"by": "TodayTix"}, {"who": ["senior"]}, {"title": None}):
            self.assertEqual(check.problems(whole(WICKED, {**again, **changes}), TODAY), [])
        mixed = [{**WICKED, "id": id, "who": who} for id, who in (("one", ["senior", "veteran"]), ("two", ["veteran", "senior"]))]
        self.assertEqual(check.problems(whole(*mixed), TODAY), ["new-york/two: the same offer as new-york/one"])

    def test_one_show_has_one_last_day(self):
        rush = {**WICKED, "id": "wicked-rush", "kind": "rush"}
        for last in ("2027-02-01", None):
            self.assertEqual(check.problems(whole({**WICKED, "last": "2027-01-31"}, {**rush, "last": last}), TODAY),
                             ["new-york/wicked-rush: another last day than new-york/wicked-lottery, the same show"])
        self.assertEqual(check.problems(whole({**WICKED, "last": "2027-01-31"}, {**rush, "last": "2027-01-31"}), TODAY), [])

    def test_a_theatre_stands_in_one_town(self):
        data = whole(WICKED)
        data["towns"].append({**ANGELES, "offers": [{**WICKED, "id": "moved", "kind": "rush"}]})
        self.assertEqual(check.problems(data, TODAY), ["los-angeles/moved: the theatre stands in another town at new-york/wicked-lottery"])

    def test_a_field_written_twice_is_refused(self):
        with self.assertRaises(ValueError):
            check.read('{"format": 1, "format": 1}')
        with self.assertRaises(ValueError):
            check.read('{"format": NaN}')

    def test_ages(self):
        old, ended = {**WICKED, "id": "old", "checked": "2026-11-22"}, {**WICKED, "id": "ended", "checked": "2026-11-01", "last": "2026-12-27"}
        edge = {**WICKED, "id": "edge", "checked": "2026-11-23"}
        self.assertEqual(check.too_old(whole(WICKED, old, ended, edge), TODAY, 35), [(36, "new-york/old", "2026-11-22")])

    def run_it(self, text, *arguments):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "lotteries.json")
            path.write_text(text, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                return check.main([str(path), "--today", "2027-02-02", *arguments]), out.getvalue()

    def test_the_way_it_ends(self):
        text = json.dumps(whole(WICKED))
        self.assertEqual(self.run_it(text)[0], 0)
        self.assertEqual(self.run_it(text, "--max-age", "36")[0], 0)
        code, said = self.run_it(text, "--max-age", "35")
        self.assertEqual(code, 1)
        self.assertIn("new-york/wicked-lottery: checked 2026-12-28, 36 days ago", said)
        self.assertEqual(self.run_it(json.dumps(whole({**WICKED, "kind": "raffle"})))[0], 1)
        self.assertEqual(self.run_it("not json")[0], 2)

    def test_the_real_file(self):
        path = Path(__file__).with_name("lotteries.json")
        if not path.exists():
            self.skipTest("no lotteries.json beside this file")
        data = check.read(path.read_text(encoding="utf-8"))
        newest = max(check.day_of(offer["checked"]) for _, offer in check.offers(data))
        self.assertEqual(check.problems(data, newest), [])


if __name__ == "__main__":
    unittest.main()

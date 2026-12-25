"""Small, fictional offline fixtures. Run from this directory with python -m unittest."""

import re
from datetime import date
from json import loads
from math import cos, hypot, radians
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

import credits
import refresh as r
import towns
from houses.tools import Source, by_weekday, english_range
from sources import clean_shop, dates, extract
from towns import TOWNS
from validate import late, validate

PAGE = "https://www.teatrocarcano.com/eventi/2026-2027/faro.htm"


def html(body):
    return BeautifulSoup(body, "html.parser")


def entry(i, venue="teatro-carcano"):
    return dict(
        id="lanterna-" + str(i),
        theatre=venue,
        title="La lanterna",
        first="2027-01-05",
        last="2027-01-09",
        page=PAGE,
        tickets=PAGE + "#table",
        genre="play",
    )


def sample():
    return dict(
        format=1,
        updated="2026-12-25",
        towns=[
            dict(
                TOWNS[name],
                id=name,
                updated="2026-12-25",
                theatres=[
                    dict(
                        id=v,
                        name="Teatro",
                        latitude=TOWNS[name]["latitude"],
                        longitude=TOWNS[name]["longitude"],
                        site="https://www.teatrocarcano.com/",
                    )
                ],
                shows=[entry(i, v) for i in range(base, base + 10)],
            )
            for name, v, base in [("milano", "teatro-carcano", 0), ("roma", "teatro-india", 10)]
        ],
    )


class Programmes(TestCase):
    def setUp(self):
        # Never the network, and only the two first towns unless a test brings its own.
        house = {"www.teatrocarcano.com": r"https://www\.teatrocarcano\.com/eventi/[a-z0-9/.?=-]+(#table)?"}
        for change in [patch.dict(towns.PAGES, new=house), patch.dict(towns.TICKETS, new=house), patch.object(r, "SOURCES", {}), patch.object(r, "MISSED", r.defaultdict(int))]:
            change.start()
            self.addCleanup(change.stop)
        self.lost = patch.object(r, "download", side_effect=AssertionError("network"))
        self.lost.start()
        self.addCleanup(self.lost.stop)

    def test_dates(self):
        self.assertEqual(dates("29 dicembre / 6 gennaio 2027"), [date(2026, 12, 29), date(2027, 1, 6)])
        self.assertEqual(dates("9 – 12 gennaio 2027"), [date(2027, 1, 9), date(2027, 1, 12)])
        self.assertEqual(dates("9 gennaio"), [])

    def test_english_dates(self):
        for words, days in [
            ("December 2, 2026 – January 3, 2027", (date(2026, 12, 2), date(2027, 1, 3))),
            ("Dec. 28 - Jan 3, 2027", (date(2026, 12, 28), date(2027, 1, 3))),
            ("Feb. 5 – 28, 2027", (date(2027, 2, 5), date(2027, 2, 28))),
            ("Friday, March 5th, 2027", (date(2027, 3, 5),)),
            ("February 23 - March 21", ()),
            ("January 9 at 8:00", ()),
        ]:
            self.assertEqual(tuple(english_range(words)), days, words)

    def test_a_weekday_settles_the_year(self):
        self.assertEqual(by_weekday(30, 1, 5, date(2026, 12, 25)), date(2027, 1, 30))
        self.assertIsNone(by_weekday(30, 1, 4, date(2026, 12, 25)))

    def test_tickets(self):
        self.assertEqual(
            clean_shop("https://www.ticketone.it/event/faro-123/?affiliate=ABC&utm_source=ad"),
            "https://www.ticketone.it/event/faro-123/",
        )
        for link in [
            "http://www.ticketone.it/event/faro/",
            "https://noticket.example/",
            "https://www.ticketone.it@other.example/",
        ]:
            self.assertIsNone(clean_shop(link))

    def test_carcano(self):
        doc = html("""<h1>La lanterna</h1><table id="table"><tbody>
        <tr><td>05/01/2027</td><td>Esaurito</td></tr>
        <tr><td>06/01/2027</td><td><a href="/acquista-biglietti/1">Acquista</a></td></tr>
        </tbody></table>""")
        show = extract("carcano", PAGE, doc)
        self.assertEqual(show["first"], "2027-01-06")
        self.assertEqual(show["tickets"], PAGE + "#table")

    def test_rome(self):
        page = "https://www.teatrodiroma.net/spettacoli/teatro-india/lanterna/"
        doc = html("""<h1>La lanterna</h1><div class="timeslots" data-day-id="09/01/2027">
        <a href="https://teatrodiroma.vivaticket.it/it/event/lanterna/1234">Acquista</a></div>""")
        self.assertEqual(extract("teatro-india", page, doc)["first"], "2027-01-09")
        self.assertIsNone(extract("teatro-india", page, html("<h1>La lanterna</h1>")))

    def test_no_private_fields_or_untrusted_urls(self):
        for k, v in [
            ("cast", "una persona"),
            ("tickets", "https://other.example/faro"),
            ("tickets", "https://www.ticketone.it/event/faro/?affiliate=ABC"),
        ]:
            data = sample()
            data["towns"][0]["shows"][0][k] = v
            with self.assertRaises(ValueError):
                validate(data)

    @patch.object(r, "TODAY", date(2026, 12, 26))
    def test_nothing_is_published_when_every_city_fails(self):
        with patch.object(r, "by_host", side_effect=[[], []]):
            with self.assertRaises(ValueError):
                r.refresh(sample(), {})

    @patch.object(r, "TODAY", date(2026, 12, 26))
    def test_a_failed_city_keeps_its_programme_and_its_date(self):
        data = sample()
        milan = [("confirmed", s) for s in data["towns"][0]["shows"]]
        with patch.object(r, "by_host", side_effect=[[], milan]):
            updated, pending = r.refresh(data, {"lanterna-12": "2026-12-20", "lanterna-3": "2026-12-20"})
        self.assertEqual([t["updated"] for t in updated["towns"]], ["2026-12-26", "2026-12-25"])
        self.assertEqual(updated["updated"], "2026-12-25", "Version 1.1 (5) must not call Rome fresher than it is")
        self.assertEqual(len(updated["towns"][1]["shows"]), 10)
        self.assertEqual(pending, {"lanterna-12": "2026-12-20"})

    @patch.object(r, "TODAY", date(2026, 12, 26))
    def test_the_file_of_build_5_is_taken_over(self):
        data = sample()
        for town in data["towns"]:
            del town["updated"], town["radius"]
        verified = [("confirmed", s) for t in data["towns"] for s in t["shows"]]
        with patch.object(r, "by_host", side_effect=[[], verified]):
            updated, _ = r.refresh(data, {})
        self.assertEqual([(t["radius"], t["updated"]) for t in updated["towns"]], [(25, "2026-12-26")] * 2)
        # What version 1.1 (5) reads is all still there.
        self.assertEqual(updated["format"], 1)
        self.assertEqual([t["id"] for t in updated["towns"]], ["milano", "roma"])

    @patch.object(r, "TODAY", date(2026, 12, 26))
    def test_unreachable_pages_do_not_gain_freshness(self):
        data = sample()
        verified = [("confirmed", s) for t in data["towns"] for s in t["shows"][2:]]
        with patch.object(r, "by_host", side_effect=[[], verified]):
            updated, pending = r.refresh(data, {"lanterna-0": "2026-12-01"})
        self.assertEqual(len(updated["towns"][0]["shows"]), 9)
        self.assertEqual(pending["lanterna-1"], "2026-12-25")
        self.assertNotIn("lanterna-0", pending)

    def other_town(self, found, shows, today, pending=None, updated="2026-12-20"):
        """One invented house, read whole. Returns the shows and what waits for confirmation."""

        def read(reader, day):
            if isinstance(found, Exception):
                raise found
            return [{k: v for k, v in s.items() if k != "id"} for s in found]

        source = Source("carcano", [dict(id="teatro-carcano")], read)
        with patch.object(r, "TODAY", date.fromisoformat(today)):
            return r.collect(dict(id="new", updated=updated, shows=shows), [source], pending or {})

    def runs(self, *numbers, first="2027-01-05"):
        return [
            dict(entry(i), title="Lanterna " + "abcdefgh"[i], tickets=PAGE + f"?event={i}#table", first=first)
            for i in numbers
        ]

    def test_another_town_keeps_ids_and_the_first_day_of_a_run_that_has_begun(self):
        before = self.runs(1, 2, 3)
        shows, waiting = self.other_town(self.runs(1, 2, 3, 4, first="2027-01-07"), before, "2027-01-06")
        self.assertEqual([s["id"] for s in shows][:3], ["lanterna-1", "lanterna-2", "lanterna-3"])
        self.assertEqual([s["first"] for s in shows], ["2027-01-05"] * 3 + ["2027-01-07"])
        self.assertEqual(shows[3]["id"], "teatro-carcano-lanterna-e-2027-01-07")
        self.assertEqual(waiting, {})

    def test_another_town_drops_what_its_house_no_longer_lists(self):
        shows, waiting = self.other_town(self.runs(1, 2, 3), self.runs(1, 2, 3, 4), "2026-12-26")
        self.assertEqual(len(shows), 3)
        self.assertEqual(waiting, {})

    def test_another_town_is_not_refreshed_from_a_broken_house(self):
        for found in [[], ValueError("markup"), self.runs(1)]:
            with self.assertRaises(ValueError):
                self.other_town(found, self.runs(1, 2, 3, 4), "2026-12-26")

    def test_a_page_without_an_answer_takes_no_run_away(self):
        def missing(reader, day):
            for s in self.runs(1, 2, 3):
                yield {k: v for k, v in s.items() if k != "id"}
            r.MISSED["www.teatrocarcano.com"] += 1

        source = Source("carcano", [dict(id="teatro-carcano")], missing)
        with patch.object(r, "TODAY", date(2026, 12, 26)):
            shows, waiting = r.collect(dict(id="new", updated="2026-12-25", shows=self.runs(1, 2, 3, 4)), [source], {})
        self.assertEqual((len(shows), waiting), (4, {"lanterna-4": "2026-12-25"}))

    def test_a_canceled_run_goes_even_when_a_page_is_missing(self):
        def read(reader, day):
            r.MISSED["www.teatrocarcano.com"] += 1
            return self.runs(1, 2, 3) + [dict(self.runs(5)[0], title="ANNULLATO Lanterna f")]

        source = Source("carcano", [dict(id="teatro-carcano")], read)
        with patch.object(r, "TODAY", date(2026, 12, 26)):
            shows, waiting = r.collect(dict(id="new", updated="2026-12-25", shows=self.runs(1, 2, 3, 5)), [source], {})
        self.assertEqual((len(shows), waiting), (3, {}))

    def test_a_small_house_may_lose_a_run(self):
        big = Source("carcano", [dict(id="teatro-carcano")], lambda reader, day: self.runs(1, 2, 3))
        small = Source("small", [dict(id="piccolo-faro")], lambda reader, day: [dict(self.runs(4)[0], theatre="piccolo-faro")])
        before = self.runs(1, 2, 3) + [dict(s, theatre="piccolo-faro") for s in self.runs(4, 5)]
        with patch.object(r, "TODAY", date(2026, 12, 26)):
            shows, waiting = r.collect(dict(id="new", updated="2026-12-25", shows=before), [big, small], {})
        self.assertEqual((len(shows), waiting), (4, {}))

    def test_a_title_without_latin_letters_does_not_stop_its_town(self):
        shows, _ = self.other_town(self.runs(1, 2, 3) + [dict(self.runs(4)[0], title="銀河鉄道の夜")], [], "2026-12-26", updated=None)
        self.assertIn("teatro-carcano-show-2027-01-05", [s["id"] for s in shows])

    def test_a_connection_lost_midway_is_one_missing_page(self):
        class Cut:
            status, headers = 200, None

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, size):
                raise r.HTTPException("incomplete")

        self.lost.stop()
        try:
            with patch.object(r, "build_opener") as opener, patch.object(r.time, "sleep"):
                Cut.headers = type("H", (), {"get_content_type": lambda self: "text/html"})()
                opener.return_value.open.return_value = Cut()
                before = r.MISSED["www.teatrocarcano.com"]
                self.assertIsNone(r.fetch("https://www.teatrocarcano.com/eventi/cut", "text/html"))
                self.assertEqual(r.MISSED["www.teatrocarcano.com"], before + 1)
        finally:
            self.lost.start()

    @patch.object(r, "TODAY", date(2027, 1, 8))
    def test_a_town_that_fails_for_long_loses_its_runs_one_by_one(self):
        city = dict(id="roma", updated="2026-12-25", theatres=[], shows=[dict(entry(1), last="2027-01-07"), entry(2), entry(3)])
        failed = []

        def broken(city):
            raise RuntimeError("anything")

        kept = r.attempt(city, {"lanterna-2": "2026-12-20"}, {}, failed, broken)
        self.assertEqual(([s["id"] for s in kept["shows"]], kept["updated"], failed), (["lanterna-3"], "2026-12-25", ["roma"]))

    @patch.object(r, "TODAY", date(2027, 1, 12))
    def test_a_house_silent_for_too_long_frees_its_town(self):
        shows = [dict(entry(i), last="2027-02-01") for i in range(10)]
        checked = {s["id"]: ("confirmed", s) for s in shows[:5]}
        city = dict(id="milano", updated="2026-12-25", theatres=[dict(id="teatro-carcano")], shows=shows)
        kept, waiting = r.recheck(city, checked, [], {})
        self.assertEqual((len(kept), waiting), (5, {}))

    def test_a_town_taken_out_leaves_the_file(self):
        self.assertIsNone(r.known_town(dict(id="atlantis", shows=[])))

    def test_tours_and_canceled_entries_are_left_out(self):
        extra = dict(self.runs(5)[0], title="Lanterna: visita guidata")
        shows, _ = self.other_town(self.runs(1, 2, 3) + [extra], [], "2026-12-26", updated=None)
        self.assertEqual(len(shows), 3)

    def test_one_odd_address_costs_one_run_only(self):
        extra = dict(self.runs(5)[0], tickets="https://www.teatrocarcano.com/")
        shows, _ = self.other_town(self.runs(1, 2, 3) + [extra], [], "2026-12-26", updated=None)
        self.assertEqual(len(shows), 3)

    def test_only_real_sold_out_rows_count(self):
        full = '<li class="performance sold_out">Sold out</li>'
        self.assertTrue(r.fully_booked(html(full + full)))
        self.assertFalse(r.fully_booked(html(full + '<li class="performance limited">Seats</li>')))
        self.assertFalse(r.fully_booked(html('<div class="sold_out">Hidden message</div>')))

    def test_a_late_town_is_named_but_stays_valid(self):
        towns = [dict(id=t, updated="2026-12-24") for t in TOWNS if t != "verona"]
        towns[0]["updated"] = "2026-12-20"
        self.assertEqual(late(dict(towns=towns), 4, date(2026, 12, 25)), ["milano", "verona"])

    def test_the_support_page_names_every_house(self):
        self.assertEqual(credits.PAGE.read_text("utf-8"), credits.render(credits.PAGE.read_text("utf-8"), loads(r.PROGRAMME.read_text("utf-8"))))

    def test_no_house_makes_up_a_show_from_a_page_that_is_gone_or_empty(self):
        class Gone:
            page = json = text = staticmethod(lambda url: None)

        class Empty:
            page = staticmethod(lambda url: html("<html><title>Pagina</title><h1>Programma</h1></html>"))
            json = staticmethod(lambda url: {})
            text = staticmethod(lambda url: "")

        for sources in towns.SOURCES.values():
            for source in sources:
                for reader in (Gone, Empty):
                    try:
                        self.assertEqual([s for s in source.read(reader, date(2027, 1, 5)) if s], [], source.id)
                    except r.UNREADABLE:
                        pass

    def test_every_house_lies_in_its_town_and_has_its_own_id(self):
        houses = [(t, v) for t, sources in towns.SOURCES.items() for s in sources for v in s.venues]
        self.assertEqual(len({v["id"] for _, v in houses}), len(houses))
        for town, house in houses:
            middle = TOWNS[town]
            north = (house["latitude"] - middle["latitude"]) * 111.2
            east = (house["longitude"] - middle["longitude"]) * 111.3 * cos(radians(middle["latitude"]))
            self.assertLess(hypot(north, east), middle["radius"], house["id"])
            self.assertTrue(re.fullmatch(towns.PAGES[town][urlsplit(house["site"]).netloc], house["site"]), house["site"])

    def test_no_lecture_or_screening(self):
        doc = html("""<h1>La lanterna</h1><div class="field--name-field-theatre">Teatro Grassi</div>
        <div class="field--name-field-period"><time datetime="2027-01-09"></time></div>
        <div class="field--name-field-show-info">Lezioni di storia</div>
        <a href="https://ticketshop.piccoloteatro.org/selection/event/date?productId=123">Acquista</a>""")
        self.assertIsNone(extract("piccolo", "https://www.piccoloteatro.org/it/2026-2027/lanterna", doc))

    def test_cancelled_and_broken_page_are_distinct(self):
        s = entry(5)
        self.assertEqual(r.check(s, html("<h1>La lanterna — annullato</h1>"), None, None), "withdrawn")
        self.assertEqual(r.check(s, html("<h1>La lanterna</h1>"), None, None), "uncertain")

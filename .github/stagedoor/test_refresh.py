"""Small, fictional offline fixtures. Run from this directory with python -m unittest."""

from datetime import date
from unittest import TestCase
from unittest.mock import patch

from bs4 import BeautifulSoup

import refresh as r
from sources import clean_shop, dates, extract
from validate import validate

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
                id=name,
                name=name,
                latitude=45,
                longitude=9,
                country="IT",
                zone="Europe/Rome",
                theatres=[
                    dict(id=v, name="Teatro", latitude=45, longitude=9, site="https://www.teatrocarcano.com/")
                ],
                shows=[entry(i, v) for i in range(base, base + 10)],
            )
            for name, v, base in [("milano", "teatro-carcano", 0), ("roma", "teatro-india", 10)]
        ],
    )


class Programmes(TestCase):
    def test_dates(self):
        self.assertEqual(dates("29 dicembre / 6 gennaio 2027"), [date(2026, 12, 29), date(2027, 1, 6)])
        self.assertEqual(dates("9 – 12 gennaio 2027"), [date(2027, 1, 9), date(2027, 1, 12)])
        self.assertEqual(dates("9 gennaio"), [])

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
    def test_failed_city_does_not_publish(self):
        with patch.object(r, "by_host", side_effect=[[], []]):
            with self.assertRaises(ValueError):
                r.refresh(sample(), {})

    @patch.object(r, "TODAY", date(2026, 12, 26))
    def test_unreachable_pages_do_not_gain_freshness(self):
        data = sample()
        verified = [("confirmed", s) for t in data["towns"] for s in t["shows"][2:]]
        with patch.object(r, "by_host", side_effect=[[], verified]):
            updated, pending = r.refresh(data, {"lanterna-0": "2026-12-01"})
        self.assertEqual(len(updated["towns"][0]["shows"]), 9)
        self.assertEqual(pending["lanterna-1"], "2026-12-25")
        self.assertNotIn("lanterna-0", pending)

    def test_only_real_sold_out_rows_count(self):
        full = '<li class="performance sold_out">Sold out</li>'
        self.assertTrue(r.fully_booked(html(full + full)))
        self.assertFalse(r.fully_booked(html(full + '<li class="performance limited">Seats</li>')))
        self.assertFalse(r.fully_booked(html('<div class="sold_out">Hidden message</div>')))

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

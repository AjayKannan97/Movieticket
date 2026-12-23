import json
import os
import unittest
from datetime import date, datetime, timezone

from seatfinder.cinemark import CinemarkBlocked
from seatfinder.search import MAX_FETCHES, BadInput, parse_params, run_search

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
TODAY = date(2026, 12, 22)
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
GOOD = {"zip": "75024", "radius": "10", "start": "2026-12-23", "end": "2026-12-24", "n": "4"}


def load(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def theaters(n, step=0.5):
    return [
        {
            "theaterId": i + 1,
            "theaterName": "T%d" % (i + 1),
            "distanceInMiles": round(step * (i + 1), 2),
            "timeZone": "America/Chicago",
        }
        for i in range(n)
    ]


class FakeClient:
    def __init__(self, pages, movies=None, block_on=None):
        self.pages = pages
        self.movies = movies if movies is not None else load("showtimes_231.json")
        self.block_on = block_on
        self.page_calls = []
        self.show_calls = []

    def theaters_page(self, zipcode, page):
        self.page_calls.append(page)
        data = self.pages[page - 1]
        return {"data": data, "hasNextPage": page < len(self.pages)}

    def showtimes(self, theater_id, day, tz):
        self.show_calls.append((theater_id, day))
        if self.block_on and len(self.show_calls) == self.block_on:
            raise CinemarkBlocked("blocked!")
        return self.movies


class ParseTests(unittest.TestCase):
    def test_parse_ok(self):
        p = parse_params(GOOD, TODAY)
        self.assertEqual((p["zip"], p["radius_km"], p["n"]), ("75024", 10.0, 4))
        self.assertEqual((p["start"], p["end"]), (date(2026, 12, 23), date(2026, 12, 24)))

    def test_parse_rejects(self):
        bads = [
            {"zip": "7502"},
            {"zip": "abcde"},
            {"zip": "750245"},
            {"zip": ""},
            {"radius": "0"},
            {"radius": "-5"},
            {"radius": "500"},
            {"radius": "nan"},
            {"radius": "ten"},
            {"start": "2026-12-25", "end": "2026-12-24"},
            {"start": "2026-12-01"},
            {"start": "tomorrow"},
            {"n": "0"},
            {"n": "x"},
            {"n": "21"},
            {"n": "2.5"},
            {"end": "2027-02-01"},
        ]
        for bad in bads:
            q = dict(GOOD)
            q.update(bad)
            with self.assertRaises(BadInput, msg=str(bad)):
                parse_params(q, TODAY)

    def test_parse_missing_field(self):
        with self.assertRaises(BadInput):
            parse_params({"zip": "75024"}, TODAY)

    def test_time_window_parsed(self):
        from datetime import time
        p = parse_params(dict(GOOD, tfrom="18:00", tto="21:30"), TODAY)
        self.assertEqual((p["time_from"], p["time_to"]), (time(18, 0), time(21, 30)))
        p = parse_params(GOOD, TODAY)
        self.assertEqual((p["time_from"], p["time_to"]), (None, None))
        p = parse_params(dict(GOOD, tfrom="", tto="21:30"), TODAY)
        self.assertEqual((p["time_from"], p["time_to"]), (None, time(21, 30)))

    def test_time_window_rejects_garbage(self):
        for bad in [{"tfrom": "25:00"}, {"tto": "evening"}, {"tfrom": "18"}, {"tto": "18:60"}]:
            with self.assertRaises(BadInput, msg=str(bad)):
                parse_params(dict(GOOD, **bad), TODAY)


class SearchTests(unittest.TestCase):
    def run_it(self, client, **over):
        q = dict(GOOD)
        q.update(over)
        return list(run_search(parse_params(q, TODAY), client, NOW))

    def test_happy_path_events(self):
        c = FakeClient([theaters(3, step=2.0)])  # 2, 4, 6 mi; 10 km = 6.21 mi → all 3
        ev = self.run_it(c)
        self.assertEqual(ev[0]["type"], "theaters")
        self.assertEqual(ev[0]["count"], 3)
        prog = [e for e in ev if e["type"] == "progress"]
        self.assertEqual(len(prog), 6)
        self.assertEqual((prog[-1]["done"], prog[-1]["total"]), (6, 6))
        self.assertEqual(ev[-1]["type"], "result")
        self.assertEqual((ev[-1]["theaterCount"], ev[-1]["dayCount"]), (3, 2))
        self.assertGreater(ev[-1]["showtimeCount"], 0)
        self.assertTrue(ev[-1]["movies"])
        self.assertEqual(len(c.show_calls), 6)

    def test_no_theaters(self):
        c = FakeClient([theaters(3, step=2.0)])
        ev = self.run_it(c, radius="0.1")
        self.assertEqual([e["type"] for e in ev], ["error"])
        self.assertIn("No Cinemark theaters within", ev[0]["message"])
        self.assertEqual(c.show_calls, [])

    def test_too_wide(self):
        c = FakeClient([theaters(10, step=0.5)])
        ev = self.run_it(c, end="2026-12-29")  # 10 theaters × 7 days = 70
        self.assertEqual([e["type"] for e in ev], ["error"])
        self.assertIn("70", ev[0]["message"])
        self.assertIn(str(MAX_FETCHES), ev[0]["message"])
        self.assertEqual(c.show_calls, [])

    def test_blocked_stops(self):
        c = FakeClient([theaters(3, step=2.0)], block_on=2)
        ev = self.run_it(c)
        self.assertEqual(ev[-1], {"type": "error", "message": "blocked!"})
        self.assertNotIn("result", [e["type"] for e in ev])
        self.assertEqual(len(c.show_calls), 2)

    def test_blocked_on_theater_list(self):
        class C(FakeClient):
            def theaters_page(self, zipcode, page):
                raise CinemarkBlocked("no list")

        ev = self.run_it(C([[]]))
        self.assertEqual(ev, [{"type": "error", "message": "no list"}])

    def test_stops_paging_past_radius(self):
        c = FakeClient([theaters(3, step=4.0), theaters(3, step=20.0)])  # page 1 ends at 12 mi
        self.run_it(c)
        self.assertEqual(c.page_calls, [1])

    def test_pages_until_radius_covered(self):
        p1 = theaters(2, step=1.0)  # 1, 2 mi — all inside
        p2 = [dict(t, theaterId=t["theaterId"] + 10, distanceInMiles=t["distanceInMiles"] + 2) for t in theaters(2, step=1.0)]  # 3, 4 mi
        c = FakeClient([p1, p2])
        ev = self.run_it(c)
        self.assertEqual(c.page_calls, [1, 2])
        self.assertEqual(ev[0]["count"], 4)

    def test_duplicate_theater_across_pages(self):
        p = theaters(2, step=1.0)
        c = FakeClient([p, p])
        ev = self.run_it(c)
        self.assertEqual(ev[0]["count"], 2)

    def test_no_showtimes_gives_empty_result(self):
        c = FakeClient([theaters(1, step=1.0)], movies=[])
        ev = self.run_it(c)
        self.assertEqual(ev[-1]["type"], "result")
        self.assertEqual((ev[-1]["movies"], ev[-1]["showtimeCount"]), ([], 0))

    def test_time_window_filters_results(self):
        c = FakeClient([theaters(1, step=1.0)])
        all_ = self.run_it(c)[-1]["showtimeCount"]
        some = self.run_it(c, tfrom="18:00", tto="21:00")
        self.assertEqual(some[-1]["type"], "result")
        self.assertLess(some[-1]["showtimeCount"], all_)
        for m in some[-1]["movies"]:
            for s in m["ranked"]:
                self.assertTrue("18:00:00" <= s["localStart"][11:] <= "21:00:00", s["localStart"])

    def test_non_string_timezone_does_not_crash(self):
        t = theaters(1, step=1.0)
        t[0]["timeZone"] = ["X"]
        c = FakeClient([t])
        ev = self.run_it(c)
        self.assertEqual(ev[-1]["type"], "result")

    def test_non_ascii_digit_zip_rejected(self):
        with self.assertRaises(BadInput):
            parse_params(dict(GOOD, zip="\u0660\u0660\u0660\u0660\u0660"), TODAY)


if __name__ == "__main__":
    unittest.main()

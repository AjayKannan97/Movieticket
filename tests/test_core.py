import json
import os
import unittest
from datetime import date, datetime, time, timezone

from seatfinder.core import (
    date_range,
    extract_showtimes,
    in_time_window,
    group_results,
    km_to_miles,
    label,
    seat_map_url,
    theaters_in_radius,
)

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
THEATER = {
    "theaterId": 231,
    "theaterName": "West Plano",
    "distanceInMiles": 2.3,
    "timeZone": "America/Chicago",
}
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
D = date(2026, 12, 23)


def mk(id, start, free, total, **kw):
    s = {
        "id": id,
        "linkedShowtimeId": 0,
        "startTime": start,
        "seatsAvailable": free,
        "totalSeats": total,
        "status": 0,
        "isPrivateWatchParty": False,
    }
    s.update(kw)
    return s


def movie(shows):
    return [
        {
            "cinemarkMovieId": 110907,
            "movieTitle": "M",
            "movieRating": "PG-13",
            "movieRuntimeMinutes": 161,
            "moviePosterUrl": "p",
            "showtimesByPrintType": [{"printTypeName": "XD", "showtimes": shows}],
        }
    ]


class UnitsAndDates(unittest.TestCase):
    def test_km_miles(self):
        self.assertAlmostEqual(km_to_miles(10), 6.2137, places=3)

    def test_date_range_inclusive(self):
        self.assertEqual(len(date_range(date(2026, 12, 23), date(2026, 12, 25))), 3)
        self.assertEqual(
            date_range(date(2026, 12, 23), date(2026, 12, 23)), [date(2026, 12, 23)]
        )

    def test_radius_filter_sorted(self):
        ts = [
            {"theaterId": 1, "distanceInMiles": 9.0},
            {"theaterId": 2, "distanceInMiles": 2.3},
            {"theaterId": 3, "distanceInMiles": 6.3},
        ]
        self.assertEqual([t["theaterId"] for t in theaters_in_radius(ts, 10)], [2])
        self.assertEqual([t["theaterId"] for t in theaters_in_radius(ts, 11)], [2, 3])

    def test_radius_filter_skips_missing_distance(self):
        ts = [{"theaterId": 1}, {"theaterId": 2, "distanceInMiles": None}]
        self.assertEqual(theaters_in_radius(ts, 10), [])


class Labels(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(label(128, 273, 4), "likely")
        self.assertEqual(label(31, 273, 4), "maybe")
        self.assertEqual(label(7, 180, 4), "tight")
        self.assertEqual(label(15, 273, 4), "tight")
        self.assertEqual(label(10, 20, 4), "maybe")


class Links(unittest.TestCase):
    def test_seat_map_url(self):
        u = seat_map_url(231, 110907, 871214, 871210, datetime(2026, 12, 22, 22, 40))
        self.assertEqual(
            u,
            "https://www.cinemark.com/TicketSeatMap/?cinemarkMovieId=110907"
            "&linkedShowtimeId=871210&showtime=2026-12-22T22%3A40%3A00"
            "&showtimeId=871214&theaterId=231",
        )


class Extract(unittest.TestCase):
    def test_utc_to_local_across_midnight(self):
        r = extract_showtimes(
            THEATER, movie([mk(1, "2026-12-24T04:40:00.000Z", 128, 273)]), 4, NOW, D, D
        )
        self.assertEqual(r[0]["localStart"], "2026-12-23T22:40:00")
        self.assertIn("showtime=2026-12-23T22%3A40%3A00", r[0]["url"])
        self.assertEqual((r[0]["free"], r[0]["total"], r[0]["label"]), (128, 273, "likely"))
        self.assertEqual(r[0]["format"], "XD")

    def test_filters(self):
        shows = [
            mk(1, "2026-12-24T01:00:00.000Z", 3, 273),
            mk(2, "2026-12-23T11:00:00.000Z", 100, 273),
            mk(3, "2026-12-24T01:00:00.000Z", 100, 273, status=1),
            mk(4, "2026-12-24T01:00:00.000Z", 100, 273, isPrivateWatchParty=True),
            mk(5, "2026-12-24T01:00:00.000Z", None, 273),
            mk(6, "2026-12-24T01:00:00.000Z", 100, 0),
            mk(7, "2026-12-25T01:00:00.000Z", 100, 273),
            mk(8, "2026-12-24T01:00:00.000Z", 4, 273),
            mk(9, "not-a-date", 100, 273),
        ]
        got = extract_showtimes(THEATER, movie(shows), 4, NOW, D, D)
        self.assertEqual([s["showtimeId"] for s in got], [8])

    def test_missing_print_types(self):
        self.assertEqual(extract_showtimes(THEATER, [{"movieTitle": "M"}], 4, NOW, D, D), [])
        self.assertEqual(
            extract_showtimes(
                THEATER, [{"movieTitle": "M", "showtimesByPrintType": None}], 4, NOW, D, D
            ),
            [],
        )

    def test_group_dedupes_and_orders(self):
        a = extract_showtimes(
            THEATER, movie([mk(1, "2026-12-24T01:00:00.000Z", 100, 273)]), 4, NOW, D, D
        )
        g = group_results(a + a, [THEATER])
        self.assertEqual(len(g), 1)
        self.assertEqual(len(g[0]["theaters"][0]["showtimes"]), 1)
        self.assertEqual(g[0]["theaters"][0]["distanceKm"], 3.7)
        self.assertEqual(g[0]["theaters"][0]["name"], "West Plano")

    def test_group_nearest_theater_first(self):
        far = dict(THEATER, theaterId=5, theaterName="Far", distanceInMiles=5.0)
        a = extract_showtimes(far, movie([mk(1, "2026-12-24T01:00:00.000Z", 100, 273)]), 4, NOW, D, D)
        b = extract_showtimes(THEATER, movie([mk(2, "2026-12-24T02:00:00.000Z", 100, 273)]), 4, NOW, D, D)
        g = group_results(a + b, [far, THEATER])
        self.assertEqual([t["name"] for t in g[0]["theaters"]], ["West Plano", "Far"])

    def test_fixture_parses(self):
        with open(os.path.join(FIX, "showtimes_231.json")) as f:
            movies = json.load(f)
        r = extract_showtimes(
            THEATER,
            movies,
            1,
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            date(2026, 12, 1),
            date(2027, 1, 31),
        )
        self.assertTrue(len(r) > 0)
        self.assertTrue(all(s["free"] >= 1 and s["total"] > 0 for s in r))


class OddFeedData(unittest.TestCase):
    def test_non_string_title_does_not_crash(self):
        mv = movie([mk(1, "2026-12-24T01:00:00.000Z", 100, 273)])
        mv[0]["movieTitle"] = 123
        r = extract_showtimes(THEATER, mv, 4, NOW, D, D)
        self.assertEqual(r[0]["movieTitle"], "Untitled")
        self.assertEqual(len(group_results(r, [THEATER])), 1)

    def test_unhashable_ids_skipped(self):
        mv = movie([mk([1], "2026-12-24T01:00:00.000Z", 100, 273),
                    mk(2, "2026-12-24T01:00:00.000Z", 100, 273)])
        r = extract_showtimes(THEATER, mv, 4, NOW, D, D)
        self.assertEqual([s["showtimeId"] for s in r], [2])
        mv[0]["cinemarkMovieId"] = {"a": 1}
        r = extract_showtimes(THEATER, mv, 4, NOW, D, D)
        self.assertEqual(len(group_results(r, [THEATER])), 1)

    def test_odd_text_fields(self):
        mv = movie([mk(1, "2026-12-24T01:00:00.000Z", 100, 273)])
        mv[0].update(movieRating=7, moviePosterUrl=None, movieRuntimeMinutes="x")
        mv[0]["showtimesByPrintType"][0]["printTypeName"] = ["XD"]
        r = extract_showtimes(dict(THEATER, timeZone=["bad"]), mv, 4, NOW, D, date(2026, 12, 24))
        self.assertEqual((r[0]["rating"], r[0]["format"], r[0]["runtimeMin"]), ("", "", None))


class TimeWindow(unittest.TestCase):
    def test_window(self):
        t = time
        self.assertTrue(in_time_window(t(18, 0), None, None))
        self.assertTrue(in_time_window(t(18, 0), t(18, 0), t(21, 0)))   # inclusive start
        self.assertTrue(in_time_window(t(21, 0), t(18, 0), t(21, 0)))   # inclusive end
        self.assertFalse(in_time_window(t(17, 59), t(18, 0), t(21, 0)))
        self.assertFalse(in_time_window(t(21, 1), t(18, 0), t(21, 0)))
        self.assertTrue(in_time_window(t(23, 0), t(18, 0), None))       # open end
        self.assertFalse(in_time_window(t(9, 0), t(18, 0), None))
        self.assertTrue(in_time_window(t(9, 0), None, t(12, 0)))        # open start
        self.assertFalse(in_time_window(t(13, 0), None, t(12, 0)))

    def test_window_wraps_midnight(self):
        t = time
        self.assertTrue(in_time_window(t(23, 30), t(21, 0), t(1, 0)))
        self.assertTrue(in_time_window(t(0, 30), t(21, 0), t(1, 0)))
        self.assertFalse(in_time_window(t(15, 0), t(21, 0), t(1, 0)))

    def test_extract_applies_window_in_theater_local_time(self):
        shows = [mk(1, "2026-12-23T17:00:00.000Z", 100, 273),   # 11:00 local
                 mk(2, "2026-12-24T01:00:00.000Z", 100, 273),   # 19:00 local
                 mk(3, "2026-12-24T04:40:00.000Z", 100, 273)]   # 22:40 local
        r = extract_showtimes(THEATER, movie(shows), 4, NOW, D, D, time(18, 0), time(21, 0))
        self.assertEqual([s["showtimeId"] for s in r], [2])
        r = extract_showtimes(THEATER, movie(shows), 4, NOW, D, D)
        self.assertEqual(len(r), 3)


class Ranking(unittest.TestCase):
    def test_ranked_by_share_of_free_seats(self):
        far = dict(THEATER, theaterId=5, theaterName="Far", distanceInMiles=5.0)
        near = extract_showtimes(THEATER, movie([
            mk(1, "2026-12-24T01:00:00.000Z", 50, 200),    # 25%
            mk(2, "2026-12-24T02:00:00.000Z", 180, 200),   # 90%
        ]), 4, NOW, D, D)
        other = extract_showtimes(far, movie([
            mk(3, "2026-12-24T03:00:00.000Z", 60, 100),    # 60%
        ]), 4, NOW, D, D)
        g = group_results(near + other, [THEATER, far])
        ranked = g[0]["ranked"]
        self.assertEqual([s["showtimeId"] for s in ranked], [2, 3, 1])
        self.assertEqual((ranked[1]["theaterName"], ranked[1]["distanceKm"]), ("Far", 8.0))
        self.assertAlmostEqual(g[0]["bestShare"], 0.9)

    def test_ties_break_on_more_seats_then_nearer_then_earlier(self):
        far = dict(THEATER, theaterId=5, theaterName="Far", distanceInMiles=5.0)
        a = extract_showtimes(far, movie([mk(1, "2026-12-24T01:00:00.000Z", 100, 200)]), 4, NOW, D, D)
        b = extract_showtimes(THEATER, movie([
            mk(2, "2026-12-24T03:00:00.000Z", 100, 200),
            mk(3, "2026-12-24T02:00:00.000Z", 100, 200),
            mk(4, "2026-12-24T02:30:00.000Z", 150, 300),
        ]), 4, NOW, D, D)
        g = group_results(a + b, [THEATER, far])
        self.assertEqual([s["showtimeId"] for s in g[0]["ranked"]], [4, 3, 2, 1])

    def test_grouped_view_still_present(self):
        a = extract_showtimes(THEATER, movie([mk(1, "2026-12-24T01:00:00.000Z", 100, 273)]), 4, NOW, D, D)
        g = group_results(a, [THEATER])
        self.assertEqual(len(g[0]["theaters"][0]["showtimes"]), 1)


if __name__ == "__main__":
    unittest.main()

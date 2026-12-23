import json
import tempfile
import unittest
from datetime import date

from seatfinder.cinemark import CinemarkBlocked, Client


class Fake:
    """Fake fetch + clock + sleep + wall time."""

    def __init__(self, responses=None):
        self.calls = []
        self.sleeps = []
        self.t = 100.0
        self.wall_t = 1_000_000.0
        self.responses = responses or []

    def fetch(self, url):
        self.calls.append(url)
        if self.responses:
            return self.responses.pop(0)
        body = {"data": [], "hasNextPage": False} if "showtimes" not in url else []
        return 200, "application/json; charset=utf-8", json.dumps(body).encode()

    def clock(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s

    def wall(self):
        return self.wall_t


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def client(self, fake):
        return Client(
            cache_dir=self.tmp.name,
            min_interval=2.0,
            fetch=fake.fetch,
            clock=fake.clock,
            sleep=fake.sleep,
            wall=fake.wall,
        )

    def test_paces_requests(self):
        f = Fake()
        c = self.client(f)
        c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        c.showtimes(231, date(2026, 12, 24), "America/Chicago")
        self.assertEqual(len(f.calls), 2)
        self.assertEqual(len(f.sleeps), 1)
        self.assertAlmostEqual(f.sleeps[0], 2.0)

    def test_cache_hit_skips_fetch(self):
        f = Fake()
        c = self.client(f)
        c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        self.assertEqual(len(f.calls), 1)
        self.assertEqual(f.sleeps, [])

    def test_showtime_cache_expires(self):
        f = Fake()
        c = self.client(f)
        c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        f.wall_t += 601
        f.t += 601
        c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        self.assertEqual(len(f.calls), 2)

    def test_theater_cache_lasts_a_day(self):
        f = Fake()
        c = self.client(f)
        c.theaters_page("75024", 1)
        f.wall_t += 3600
        c.theaters_page("75024", 1)
        self.assertEqual(len(f.calls), 1)
        f.wall_t += 86400
        c.theaters_page("75024", 1)
        self.assertEqual(len(f.calls), 2)

    def test_html_200_is_blocked(self):
        f = Fake([(200, "text/html", b"<html>Just a moment...</html>")])
        with self.assertRaises(CinemarkBlocked):
            self.client(f).showtimes(231, date(2026, 12, 23), "America/Chicago")

    def test_json_type_with_html_body_is_blocked(self):
        f = Fake([(200, "application/json", b"<html>nope</html>")])
        with self.assertRaises(CinemarkBlocked):
            self.client(f).showtimes(231, date(2026, 12, 23), "America/Chicago")

    def test_403_is_blocked(self):
        f = Fake([(403, "text/html", b"")])
        with self.assertRaises(CinemarkBlocked):
            self.client(f).theaters_page("75024", 1)

    def test_wrong_shape_is_blocked(self):
        f = Fake([(200, "application/json", b'{"oops": 1}')])
        with self.assertRaises(CinemarkBlocked):
            self.client(f).showtimes(231, date(2026, 12, 23), "America/Chicago")

    def test_only_papi_paths(self):
        f = Fake()
        c = self.client(f)
        c.theaters_page("75024", 1)
        c.theaters_page("75024", 2)
        c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        self.assertEqual(len(f.calls), 3)
        for url in f.calls:
            self.assertTrue(url.startswith("https://www.cinemark.com/papi/theaters"), url)
            self.assertNotIn("seatmap", url.lower())
        self.assertIn("timeZone=America%2FChicago", f.calls[2])
        self.assertIn("date=2026-12-23", f.calls[2])

    def test_blocked_not_cached(self):
        f = Fake([(403, "text/html", b"")])
        c = self.client(f)
        with self.assertRaises(CinemarkBlocked):
            c.showtimes(231, date(2026, 12, 23), "America/Chicago")
        self.assertEqual(c.showtimes(231, date(2026, 12, 23), "America/Chicago"), [])
        self.assertEqual(len(f.calls), 2)

    def test_fetch_exception_is_blocked(self):
        def boom(url):
            raise OSError("no network")

        f = Fake()
        c = Client(cache_dir=self.tmp.name, fetch=boom, clock=f.clock, sleep=f.sleep, wall=f.wall)
        with self.assertRaises(CinemarkBlocked):
            c.theaters_page("75024", 1)


class RedirectTests(unittest.TestCase):
    def test_redirects_are_refused(self):
        from seatfinder.cinemark import _NoRedirect
        self.assertIsNone(
            _NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/")
        )

    def test_request_log_is_bounded(self):
        import tempfile
        f = Fake()
        with tempfile.TemporaryDirectory() as d:
            c = Client(cache_dir=d, min_interval=0, fetch=f.fetch, clock=f.clock, sleep=f.sleep, wall=f.wall)
            for i in range(300):
                c.showtimes(i + 1, date(2026, 12, 23), "UTC")
            self.assertLessEqual(len(c.request_log), 200)


if __name__ == "__main__":
    unittest.main()

import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta

from seatfinder.server import make_server


class FakeClient:
    def theaters_page(self, zipcode, page):
        return {
            "data": [
                {"theaterId": 1, "theaterName": "T1", "distanceInMiles": 1.0, "timeZone": "America/Chicago"}
            ],
            "hasNextPage": False,
        }

    def showtimes(self, theater_id, day, tz):
        start = (date.today() + timedelta(days=2)).isoformat() + "T18:00:00.000Z"
        return [
            {
                "cinemarkMovieId": 9,
                "movieTitle": "<b>Film</b>",
                "showtimesByPrintType": [
                    {
                        "printTypeName": "Standard",
                        "showtimes": [
                            {"id": 5, "linkedShowtimeId": 0, "startTime": start,
                             "seatsAvailable": 100, "totalSeats": 200, "status": 0}
                        ],
                    }
                ],
            }
        ]


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0, client=FakeClient())
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path, headers=None):
        req = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, "", e.read().decode()

    def test_index(self):
        status, ctype, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("Seat", body)

    def test_static_traversal_rejected(self):
        self.assertEqual(self.get("/static/../run.py")[0], 404)
        self.assertEqual(self.get("/static/..%2Frun.py")[0], 404)
        self.assertEqual(self.get("/static/nope.js")[0], 404)

    def test_static_ok(self):
        self.assertEqual(self.get("/static/runs.js")[0], 200)

    def test_search_bad_input(self):
        status, _, body = self.get("/api/search?zip=bad")
        lines = [json.loads(x) for x in body.splitlines() if x]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["type"], "error")

    def test_search_stream(self):
        d = (date.today() + timedelta(days=2)).isoformat()
        status, ctype, body = self.get(
            "/api/search?zip=75024&radius=10&start=%s&end=%s&n=4" % (d, d)
        )
        self.assertIn("ndjson", ctype)
        lines = [json.loads(x) for x in body.splitlines() if x]
        self.assertEqual([e["type"] for e in lines], ["theaters", "progress", "result"])
        self.assertEqual(lines[-1]["showtimeCount"], 1)

    def test_bookmarklet(self):
        status, _, body = self.get("/bookmarklet.js?n=4")
        self.assertEqual(status, 200)
        self.assertIn("findRuns", body)
        self.assertIn("var N=4;", body)
        self.assertEqual(self.get("/bookmarklet.js?n=abc")[0], 400)
        self.assertEqual(self.get("/bookmarklet.js?n=99")[0], 400)
        self.assertEqual(self.get("/bookmarklet.js")[0], 400)

    def test_foreign_host_rejected(self):
        self.assertEqual(self.get("/", headers={"Host": "evil.example"})[0], 403)

    def test_foreign_origin_rejected(self):
        self.assertEqual(self.get("/api/search?zip=75024", headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.get("/", headers={"Origin": self.base})[0], 200)

    def test_unknown_path(self):
        self.assertEqual(self.get("/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()

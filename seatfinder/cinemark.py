"""Paced, disk-cached reader for Cinemark's theater and showtime JSON feeds.

Only ever requests paths under /papi/theaters. Seat map and ticketing paths are
off limits to automated clients (Cinemark's robots.txt) and are never requested.
"""
import collections
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from typing import Callable, List, Optional, Tuple
from urllib.parse import quote, urlencode

BASE = "https://www.cinemark.com/papi/theaters"
THEATER_TTL = 24 * 3600
SHOWTIME_TTL = 10 * 60
PAGE_SIZE = 50
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

Fetch = Callable[[str], Tuple[int, str, bytes]]


class CinemarkBlocked(Exception):
    """Cinemark did not return usable data. The message is shown to the user."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it could lead outside the theater feeds."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _default_fetch(url: str) -> Tuple[int, str, bytes]:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with _OPENER.open(req, timeout=20) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "") if e.headers else "", b""


class Client:
    def __init__(
        self,
        cache_dir: str = ".cache",
        min_interval: float = 2.0,
        fetch: Optional[Fetch] = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        wall: Callable[[], float] = time.time,
    ):
        self.cache_dir = cache_dir
        self.min_interval = min_interval
        self._fetch = fetch or _default_fetch
        self._clock = clock
        self._sleep = sleep
        self._wall = wall
        self._lock = threading.Lock()
        self._last = None  # clock time of the last real request
        # most recent URLs actually requested
        self.request_log = collections.deque(maxlen=200)

    # -- public feeds -------------------------------------------------------

    def theaters_page(self, zipcode: str, page: int) -> dict:
        url = BASE + "?" + urlencode(
            [("page", page),("pageSize", PAGE_SIZE), ("radius", 50), ("zipcode", zipcode)]
        )
        data = self._get(url, THEATER_TTL)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            self._forget(url)
            raise CinemarkBlocked("Cinemark's theater list came back in an unexpected shape.")
        return data

    def showtimes(self, theater_id: int, day: date, tz: str) -> List[dict]:
        url = "%s/%d/showtimes?date=%s&timeZone=%s" % (
            BASE,
            int(theater_id),
            day.isoformat(),
            quote(tz, safe=""),
        )
        data = self._get(url, SHOWTIME_TTL)
        if not isinstance(data, list):
            self._forget(url)
            raise CinemarkBlocked("Cinemark's showtime list came back in an unexpected shape.")
        return data

    # -- internals ----------------------------------------------------------

    def _path(self, url: str) -> str:
        return os.path.join(self.cache_dir, hashlib.sha1(url.encode()).hexdigest() + ".json")

    def _forget(self, url: str) -> None:
        try:
            os.remove(self._path(url))
        except OSError:
            pass

    def _read_cache(self, url: str, ttl: float):
        try:
            with open(self._path(url)) as f:
                entry = json.load(f)
            if 0 <= self._wall() - entry["at"] < ttl:
                return True, entry["body"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return False, None

    def _write_cache(self, url: str, body) -> None:
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            tmp = self._path(url) + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"at": self._wall(), "url": url, "body": body}, f)
            os.replace(tmp, self._path(url))
        except OSError:
            pass  # cache is best-effort

    def _get(self, url: str, ttl: float):
        if not url.startswith(BASE):
            raise ValueError("refusing to request outside the theater feeds: " + url)
        with self._lock:
            hit, body = self._read_cache(url, ttl)
            if hit:
                return body
            if self._last is not None:
                wait = self.min_interval - (self._clock() - self._last)
                if wait > 0:
                    self._sleep(wait)
            try:
                status, ctype, raw = self._fetch(url)
            except Exception as e:
                raise CinemarkBlocked("Could not reach Cinemark (%s)." % e.__class__.__name__)
            finally:
                self._last = self._clock()
                self.request_log.append(url)
            if status != 200:
                raise CinemarkBlocked(
                    "Cinemark refused the request (HTTP %s). Search stopped; try again later."
                    % status
                )
            try:
                if "json" not in (ctype or "").lower():
                    raise ValueError("not json")
                body = json.loads(raw.decode("utf-8-sig"))
            except (ValueError, UnicodeDecodeError):
                raise CinemarkBlocked(
                    "Cinemark sent a web page instead of data, likely a bot check. "
                    "Search stopped; try again later."
                )
            self._write_cache(url, body)
            return body

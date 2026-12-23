"""Search orchestration: validate input, read the feeds, emit progress and results."""
import math
import re
from datetime import date, datetime, time
from typing import Dict, Iterator, List, Optional

from . import core
from .cinemark import CinemarkBlocked

MAX_FETCHES = 60     # theater × date showtime lookups per search
MAX_RADIUS_KM = 80
MAX_DAYS = 14
MAX_GROUP = 20
MAX_PAGES = 7


class BadInput(ValueError):
    """User input problem. The message is shown to the user."""


def _need(q: Dict[str, str], key: str, what: str) -> str:
    v = (q.get(key) or "").strip()
    if not v:
        raise BadInput("Enter %s." % what)
    return v


def _date(text: str, what: str) -> date:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise BadInput("%s is not a valid date." % what)


def _time(q: Dict[str, str], key: str, what: str) -> Optional[time]:
    text = (q.get(key) or "").strip()
    if not text:
        return None
    m = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})(?::[0-9]{2})?", text)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise BadInput("%s must be a time like 18:30." % what)
    return time(int(m.group(1)), int(m.group(2)))


def parse_params(q: Dict[str, str], today: date) -> dict:
    zipcode = _need(q, "zip", "a ZIP code")
    if not re.fullmatch(r"[0-9]{5}", zipcode):
        raise BadInput("ZIP code must be 5 digits.")

    try:
        radius = float(_need(q, "radius", "a radius"))
    except ValueError:
        raise BadInput("Radius must be a number of kilometres.")
    if not math.isfinite(radius) or radius <= 0 or radius > MAX_RADIUS_KM:
        raise BadInput("Radius must be more than 0 and at most %d km." % MAX_RADIUS_KM)

    start = _date(_need(q, "start", "a start date"), "Start date")
    end = _date(_need(q, "end", "an end date"), "End date")
    if start < today:
        raise BadInput("Start date is in the past.")
    if end < start:
        raise BadInput("End date is before start date.")
    if (end - start).days + 1 > MAX_DAYS:
        raise BadInput("Date range is at most %d days." % MAX_DAYS)

    try:
        n = int(_need(q, "n", "how many seats together"))
    except ValueError:
        raise BadInput("Seats together must be a whole number.")
    if n < 1 or n > MAX_GROUP:
        raise BadInput("Seats together must be between 1 and %d." % MAX_GROUP)

    return {
        "zip": zipcode,
        "radius_km": radius,
        "start": start,
        "end": end,
        "n": n,
        "time_from": _time(q, "tfrom", "Earliest start"),
        "time_to": _time(q, "tto", "Latest start"),
    }


def _fmt_km(km: float) -> str:
    return ("%.1f" % km).rstrip("0").rstrip(".")


def _name(t: dict) -> str:
    n = t.get("theaterName")
    return n if isinstance(n, str) and n else "Cinemark"


def _find_theaters(params: dict, client) -> List[dict]:
    limit = core.km_to_miles(params["radius_km"])
    found: Dict[object, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        resp = client.theaters_page(params["zip"], page)
        data = [t for t in resp.get("data") or [] if isinstance(t, dict)]
        for t in data:
            tid = t.get("theaterId")
            if isinstance(tid, int) and not isinstance(tid, bool):
                found.setdefault(tid, t)
        # Feed is sorted nearest first: once a page reaches past the radius, stop.
        dists = [d for d in (t.get("distanceInMiles") for t in data) if isinstance(d, (int, float))]
        if not data or not resp.get("hasNextPage") or (dists and max(dists) > limit):
            break
    return core.theaters_in_radius(list(found.values()), params["radius_km"])


def run_search(params: dict, client, now: datetime) -> Iterator[dict]:
    """Yield progress events, then one result event, or one error event."""
    try:
        theaters = _find_theaters(params, client)
    except CinemarkBlocked as e:
        yield {"type": "error", "message": str(e)}
        return

    if not theaters:
        yield {
            "type": "error",
            "message": "No Cinemark theaters within %s km of %s."
            % (_fmt_km(params["radius_km"]), params["zip"]),
        }
        return

    days = core.date_range(params["start"], params["end"])
    total = len(theaters) * len(days)
    if total > MAX_FETCHES:
        yield {
            "type": "error",
            "message": "Search too wide: %d theaters × %d days = %d lookups, limit %d. "
            "Shrink radius or dates." % (len(theaters), len(days), total, MAX_FETCHES),
        }
        return

    yield {
        "type": "theaters",
        "count": len(theaters),
        "names": [_name(t) for t in theaters],
    }

    showtimes: List[dict] = []
    done = 0
    for t in theaters:
        for day in days:
            try:
                tz = t.get("timeZone")
                tz = tz if isinstance(tz, str) and tz else "UTC"
                movies = client.showtimes(t["theaterId"], day, tz)
            except CinemarkBlocked as e:
                yield {"type": "error", "message": str(e)}
                return
            showtimes.extend(
                core.extract_showtimes(
                    t,
                    movies,
                    params["n"],
                    now,
                    params["start"],
                    params["end"],
                    params.get("time_from"),
                    params.get("time_to"),
                )
            )
            done += 1
            yield {
                "type": "progress",
                "done": done,
                "total": total,
                "theater": _name(t),
                "date": day.isoformat(),
            }

    movies = core.group_results(showtimes, theaters)
    count = sum(len(th["showtimes"]) for m in movies for th in m["theaters"])
    yield {
        "type": "result",
        "movies": movies,
        "theaterCount": len(theaters),
        "dayCount": len(days),
        "showtimeCount": count,
    }

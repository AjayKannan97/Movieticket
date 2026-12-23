"""Pure logic: units, dates, showtime filtering, labels, links, grouping.

Nothing in this module touches the network.
"""
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

KM_PER_MILE = 1.609344

# "likely": plenty of room. free/total >= LIKELY_SHARE and free >= LIKELY_MULT * n
LIKELY_SHARE, LIKELY_MULT = 0.30, 3
# "tight": few left. free/total < TIGHT_SHARE or free < TIGHT_MULT * n
TIGHT_SHARE, TIGHT_MULT = 0.10, 2

SEAT_MAP_BASE = "https://www.cinemark.com/TicketSeatMap/"
ON_SALE_STATUS = 0


def km_to_miles(km: float) -> float:
    return km / KM_PER_MILE


def miles_to_km(mi: float) -> float:
    return mi * KM_PER_MILE


def date_range(start: date, end: date) -> List[date]:
    """Every date from start to end, both included."""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _distance(theater: dict) -> Optional[float]:
    d = theater.get("distanceInMiles")
    return float(d) if isinstance(d, (int, float)) and not isinstance(d, bool) else None


def theaters_in_radius(theaters: List[dict], radius_km: float) -> List[dict]:
    limit = km_to_miles(radius_km)
    inside = [t for t in theaters if _distance(t) is not None and _distance(t) <= limit]
    return sorted(inside, key=_distance)


def label(free: int, total: int, n: int) -> str:
    share = free / total
    if free < TIGHT_MULT * n or share < TIGHT_SHARE:
        return "tight"
    if share >= LIKELY_SHARE and free >= LIKELY_MULT * n:
        return "likely"
    return "maybe"


def seat_map_url(
    theater_id: int, movie_id: int, showtime_id: int, linked_id: int, local_start: datetime
) -> str:
    """Link to Cinemark's own seat map page. The app only links here, never fetches it."""
    return SEAT_MAP_BASE + "?" + urlencode(
        [
            ("cinemarkMovieId", movie_id),
            ("linkedShowtimeId", linked_id),
            ("showtime", local_start.strftime("%Y-%m-%dT%H:%M:%S")),
            ("showtimeId", showtime_id),
            ("theaterId", theater_id),
        ]
    )


def _parse_utc(value) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1]
    text = text.split(".")[0]
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_count(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _text(v, default: str = "") -> str:
    return v if isinstance(v, str) and v else default


def _key(v):
    """A feed id usable as a dict key: int or non-empty string, else None."""
    if _is_count(v) or (isinstance(v, str) and v):
        return v
    return None


def in_time_window(t: time, earliest: Optional[time], latest: Optional[time]) -> bool:
    """Is start time t inside the window? Either end may be open (None).

    If earliest is later than latest the window wraps midnight (21:00 to 01:00).
    """
    if earliest is not None and latest is not None and earliest > latest:
        return t >= earliest or t <= latest
    if earliest is not None and t < earliest:
        return False
    if latest is not None and t > latest:
        return False
    return True


def extract_showtimes(
    theater: dict,
    movies: List[dict],
    n: int,
    now: datetime,
    start: date,
    end: date,
    time_from: Optional[time] = None,
    time_to: Optional[time] = None,
) -> List[dict]:
    """Flatten one theater's showtime feed into the showtimes a group of n could use.

    time_from / time_to limit the start time of day, in the theater's local time.
    """
    try:
        tz = ZoneInfo(_text(theater.get("timeZone"), "UTC"))
    except Exception:
        tz = timezone.utc
    out = []
    for m in movies or []:
        if not isinstance(m, dict):
            continue
        for pt in m.get("showtimesByPrintType") or []:
            if not isinstance(pt, dict):
                continue
            for s in pt.get("showtimes") or []:
                if not isinstance(s, dict):
                    continue
                free, total = s.get("seatsAvailable"), s.get("totalSeats")
                if not (_is_count(free) and _is_count(total)) or total <= 0 or free < n:
                    continue
                if s.get("status") != ON_SALE_STATUS or s.get("isPrivateWatchParty"):
                    continue
                utc = _parse_utc(s.get("startTime"))
                if utc is None or utc <= now or _key(s.get("id")) is None:
                    continue
                local = utc.astimezone(tz).replace(tzinfo=None)
                if not (start <= local.date() <= end):
                    continue
                if not in_time_window(local.time().replace(second=0), time_from, time_to):
                    continue
                movie_id = _key(m.get("cinemarkMovieId"))
                runtime = m.get("movieRuntimeMinutes")
                out.append(
                    {
                        "showtimeId": s["id"],
                        "movieId": movie_id,
                        "movieTitle": _text(m.get("movieTitle"), "Untitled"),
                        "rating": _text(m.get("movieRating")),
                        "runtimeMin": runtime if _is_count(runtime) else None,
                        "poster": _text(m.get("moviePosterUrl")),
                        "theaterId": theater.get("theaterId"),
                        "format": _text(pt.get("printTypeName")),
                        "localStart": local.strftime("%Y-%m-%dT%H:%M:%S"),
                        "free": free,
                        "total": total,
                        "label": label(free, total, n),
                        "url": seat_map_url(
                            theater.get("theaterId"),
                            movie_id,
                            s["id"],
                            s.get("linkedShowtimeId") if _is_count(s.get("linkedShowtimeId")) else 0,
                            local,
                        ),
                    }
                )
    return out


def _rank_key(s: dict):
    """Best availability first: emptiest share, then most seats, then nearest, then earliest."""
    dist = s.get("distanceKm")
    return (
        -(s["free"] / s["total"]),
        -s["free"],
        dist is None,
        dist or 0,
        s["localStart"],
    )


def group_results(showtimes: List[dict], theaters: List[dict]) -> List[dict]:
    """Group showtimes by movie. Drops duplicates.

    Each movie carries two views of the same showtimes:
      "ranked"   - flat list, best availability first (see _rank_key)
      "theaters" - by theater (nearest first), then start time
    and "bestShare", the free share of its best showtime.
    """
    by_id = {t.get("theaterId"): t for t in theaters}
    seen = set()
    movies: Dict[object, dict] = {}
    for s in showtimes:
        if s["showtimeId"] in seen:
            continue
        seen.add(s["showtimeId"])
        key = s["movieId"] if s["movieId"] is not None else s["movieTitle"]
        mv = movies.setdefault(
            key,
            {
                "movieId": s["movieId"],
                "movieTitle": s["movieTitle"],
                "rating": s["rating"],
                "runtimeMin": s["runtimeMin"],
                "poster": s["poster"],
                "_t": {},
            },
        )
        th = by_id.get(s["theaterId"], {})
        dist = _distance(th)
        entry = mv["_t"].setdefault(
            s["theaterId"],
            {
                "theaterId": s["theaterId"],
                "name": _text(th.get("theaterName"), "Cinemark"),
                "distanceKm": round(miles_to_km(dist), 1) if dist is not None else None,
                "showtimes": [],
            },
        )
        s["theaterName"] = entry["name"]
        s["distanceKm"] = entry["distanceKm"]
        entry["showtimes"].append(s)
    result = []
    for mv in sorted(movies.values(), key=lambda m: m["movieTitle"].lower()):
        ths = list(mv.pop("_t").values())
        for t in ths:
            t["showtimes"].sort(key=lambda s: s["localStart"])
        ths.sort(key=lambda t: (t["distanceKm"] is None, t["distanceKm"] or 0))
        mv["theaters"] = ths
        mv["ranked"] = sorted((s for t in ths for s in t["showtimes"]), key=_rank_key)
        mv["bestShare"] = mv["ranked"][0]["free"] / mv["ranked"][0]["total"]
        result.append(mv)
    return result

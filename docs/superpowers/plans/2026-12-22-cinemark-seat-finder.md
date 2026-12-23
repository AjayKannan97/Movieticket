# Cinemark Seat Finder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web page that lists Cinemark showtimes within a radius and date range that still have room for a group to sit together, plus a bookmarklet that highlights rows with N adjacent free seats on Cinemark's seat map.

**Architecture:** Python standard-library HTTP server serves one static page and one streaming search endpoint. A paced, disk-cached client reads Cinemark's theater and showtime JSON feeds; pure functions filter, label and group the results. The bookmarklet is a self-contained script built from a tested pure run-finder; it runs only in the user's browser on a page they opened.

**Tech Stack:** Python 3.9 stdlib (`http.server`, `urllib`, `zoneinfo`, `unittest`), plain HTML/CSS/JS, Node 18 `node --test` for the run-finder.

**Spec:** `docs/superpowers/specs/2026-12-22-cinemark-seat-finder-design.md`

## Global Constraints

- No third-party packages. Python 3.9-compatible syntax (no `match`, no `X | Y` type unions at runtime).
- The app never requests `/TicketSeatMap` or `/tickets/` paths. It only builds links to them.
- Only hosts contacted: `www.cinemark.com`, paths under `/papi/theaters`.
- One Cinemark request at a time, at least 2 s apart. Cache: theaters 24 h, showtimes 10 min.
- At most 60 theater×date showtime fetches per search.
- On a non-JSON or non-200 response the search stops; no retries.
- Tests never touch the network; they use files in `tests/fixtures/`.
- Folder is not a git repo and the user has not asked for one: no commit steps.

## Review Focus

1. Showtime near midnight: `startTime` is UTC; a 10:40 pm show on Dec 23 Central is `2026-12-24T04:40Z`. Must display and link as Dec 23 22:40 local. (Task 2)
2. Same showtime returned under two requested dates, or theater pages overlapping: must not appear twice. (Task 2)
3. Feed fields missing or null (`seatsAvailable`, `totalSeats` of 0, no `showtimesByPrintType`): showtime skipped, no crash, no divide-by-zero. (Task 2)
4. User input out of range: non-5-digit ZIP, radius ≤ 0, end date before start, group size < 1, range wider than the cap: clear message, no Cinemark request made. (Task 4)
5. Cinemark returns a Cloudflare HTML page with status 200: treated as a block, search stops with a message. (Task 3)

---

## File Structure

```
seatfinder/
  __init__.py
  core.py        pure logic: units, dates, filtering, labels, links, grouping
  cinemark.py    paced + cached feed client
  search.py      orchestration: validate → fetch → core → progress events
  server.py      HTTP server, static files, /api/search stream
  static/
    index.html   page, styles, client script
    runs.js      pure adjacent-run finder (shared by tests and bookmarklet)
    bookmarklet.js  seat-map reader + highlighter, uses runs.js
tests/
  fixtures/theaters_p1.json, showtimes_231.json
  test_core.py, test_cinemark.py, test_search.py, runs.test.js
run.py           entry point: starts server, prints URL
README.md
```

---

### Task 1: Fixtures and core pure logic

**Files:**
- Create: `seatfinder/__init__.py`, `seatfinder/core.py`, `tests/test_core.py`
- Create: `tests/fixtures/theaters_p1.json`, `tests/fixtures/showtimes_231.json`

**Interfaces — Produces:**
```python
KM_PER_MILE = 1.609344
LIKELY_SHARE, LIKELY_MULT = 0.30, 3     # free/total >= 0.30 and free >= 3*n
TIGHT_SHARE, TIGHT_MULT = 0.10, 2       # free/total < 0.10 or free < 2*n
def km_to_miles(km: float) -> float
def miles_to_km(mi: float) -> float
def date_range(start: date, end: date) -> List[date]          # inclusive
def theaters_in_radius(theaters: List[dict], radius_km: float) -> List[dict]  # sorted by distance
def label(free: int, total: int, n: int) -> str               # "likely" | "maybe" | "tight"
def seat_map_url(theater_id: int, movie_id: int, showtime_id: int, linked_id: int, local_start: datetime) -> str
```

- [ ] **Step 1: Build fixtures.** Trim the two probe responses saved in the session scratchpad (`th.json`, `st.json`) to 4 theaters (keep `theaterId`, `theaterName`, `address1`, `city`, `state`, `zipcode`, `latitude`, `longitude`, `distanceInMiles`, `timeZone` and the paging keys) and 2 movies with all their showtimes. If the scratchpad files are gone, re-fetch each feed once, 10 s apart.

- [ ] **Step 2: Write failing tests** in `tests/test_core.py`:

```python
def test_km_miles(self):
    self.assertAlmostEqual(km_to_miles(10), 6.2137, places=3)
def test_date_range_inclusive(self):
    self.assertEqual(len(date_range(date(2026,12,23), date(2026,12,25))), 3)
    self.assertEqual(date_range(date(2026,12,23), date(2026,12,23)), [date(2026,12,23)])
def test_radius_filter_sorted(self):
    ts=[{"theaterId":1,"distanceInMiles":9.0},{"theaterId":2,"distanceInMiles":2.3},{"theaterId":3,"distanceInMiles":6.3}]
    self.assertEqual([t["theaterId"] for t in theaters_in_radius(ts, 10)], [2])       # 10 km = 6.21 mi
    self.assertEqual([t["theaterId"] for t in theaters_in_radius(ts, 11)], [2, 3])
def test_labels(self):
    self.assertEqual(label(128, 273, 4), "likely")
    self.assertEqual(label(31, 273, 4), "maybe")
    self.assertEqual(label(7, 180, 4), "tight")     # < 2*4
    self.assertEqual(label(15, 273, 4), "tight")    # share < 10%
    self.assertEqual(label(10, 20, 4), "maybe")     # share fine, < 3*4
def test_seat_map_url(self):
    u = seat_map_url(231, 110907, 871214, 871210, datetime(2026,12,22,22,40))
    self.assertEqual(u, "https://www.cinemark.com/TicketSeatMap/?cinemarkMovieId=110907&linkedShowtimeId=871210&showtime=2026-12-22T22%3A40%3A00&showtimeId=871214&theaterId=231")
```

- [ ] **Step 3:** Run `python3 -m unittest tests.test_core -v` → FAIL (import error).
- [ ] **Step 4:** Implement the functions in `seatfinder/core.py`.
- [ ] **Step 5:** Run again → all PASS.

### Task 2: Showtime extraction and grouping

**Files:** Modify `seatfinder/core.py`, `tests/test_core.py`

**Interfaces — Produces:**
```python
def extract_showtimes(theater: dict, movies: List[dict], n: int, now: datetime,
                      start: date, end: date) -> List[dict]
```
`now` is timezone-aware UTC. Each returned dict:
`{"showtimeId", "movieId", "movieTitle", "rating", "runtimeMin", "poster", "theaterId", "format" (printTypeName), "localStart" (naive ISO string in theater timeZone), "free", "total", "label", "url"}`.
Keeps a showtime only if: `seatsAvailable` and `totalSeats` are ints, `totalSeats > 0`, `free >= n`, start > `now`, local start date within `[start, end]`, `isPrivateWatchParty` is not true, `status == 0`.

```python
def group_results(showtimes: List[dict], theaters: List[dict]) -> List[dict]
```
Dedupes by `showtimeId`. Returns movies sorted by title: `{"movieId","movieTitle","rating","runtimeMin","poster","theaters":[{"theaterId","name","distanceKm" (1 decimal),"showtimes":[...sorted by localStart]}]}` with theaters nearest first.

- [ ] **Step 1: Write failing tests:**

```python
THEATER = {"theaterId":231,"theaterName":"West Plano","distanceInMiles":2.3,"timeZone":"America/Chicago"}
def mk(id, start, free, total, **kw):
    s={"id":id,"linkedShowtimeId":0,"startTime":start,"seatsAvailable":free,"totalSeats":total,"status":0,"isPrivateWatchParty":False}; s.update(kw); return s
def movie(shows): return [{"cinemarkMovieId":110907,"movieTitle":"M","movieRating":"PG-13","movieRuntimeMinutes":161,"moviePosterUrl":"p","showtimesByPrintType":[{"printTypeName":"XD","showtimes":shows}]}]
NOW = datetime(2026,12,23,12,0,tzinfo=timezone.utc); D=date(2026,12,23)

def test_utc_to_local_across_midnight(self):
    r = extract_showtimes(THEATER, movie([mk(1,"2026-12-24T04:40:00.000Z",128,273)]), 4, NOW, D, D)
    self.assertEqual(r[0]["localStart"], "2026-12-23T22:40:00")
    self.assertIn("showtime=2026-12-23T22%3A40%3A00", r[0]["url"])
def test_filters(self):
    shows=[mk(1,"2026-12-24T01:00:00.000Z",3,273),            # fewer than n
           mk(2,"2026-12-23T11:00:00.000Z",100,273),          # past
           mk(3,"2026-12-24T01:00:00.000Z",100,273,status=1), # not on sale
           mk(4,"2026-12-24T01:00:00.000Z",100,273,isPrivateWatchParty=True),
           mk(5,"2026-12-24T01:00:00.000Z",None,273),
           mk(6,"2026-12-24T01:00:00.000Z",100,0),
           mk(7,"2026-12-25T01:00:00.000Z",100,273),          # local Dec 24, outside range
           mk(8,"2026-12-24T01:00:00.000Z",4,273)]            # exactly n: kept
    self.assertEqual([s["showtimeId"] for s in extract_showtimes(THEATER, movie(shows), 4, NOW, D, D)], [8])
def test_missing_print_types(self):
    self.assertEqual(extract_showtimes(THEATER, [{"movieTitle":"M"}], 4, NOW, D, D), [])
def test_group_dedupes_and_orders(self):
    a = extract_showtimes(THEATER, movie([mk(1,"2026-12-24T01:00:00.000Z",100,273)]), 4, NOW, D, D)
    g = group_results(a + a, [THEATER])
    self.assertEqual(len(g), 1); self.assertEqual(len(g[0]["theaters"][0]["showtimes"]), 1)
    self.assertEqual(g[0]["theaters"][0]["distanceKm"], 3.7)
def test_fixture_parses(self):   # real feed shape
    movies = json.load(open("tests/fixtures/showtimes_231.json"))
    r = extract_showtimes(THEATER, movies, 1, datetime(2026,12,1,tzinfo=timezone.utc), date(2026,12,1), date(2027,1,31))
    self.assertTrue(len(r) > 0); self.assertTrue(all(s["free"] >= 1 and s["total"] > 0 for s in r))
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement both functions. Use `zoneinfo.ZoneInfo(theater["timeZone"])`; parse `startTime` by replacing trailing `Z` with `+00:00` after dropping milliseconds.
- [ ] **Step 4:** Run `python3 -m unittest tests.test_core -v` → all PASS.

### Task 3: Paced, cached Cinemark client

**Files:** Create `seatfinder/cinemark.py`, `tests/test_cinemark.py`

**Interfaces — Produces:**
```python
class CinemarkBlocked(Exception): ...     # non-200, non-JSON, or network error; message is user-facing
class Client:
    def __init__(self, cache_dir: str = ".cache", min_interval: float = 2.0,
                 fetch: Callable[[str], Tuple[int, str, bytes]] = None,   # url -> (status, content_type, body)
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 wall: Callable[[], float] = time.time)
    def theaters_page(self, zipcode: str, page: int) -> dict     # {"data": [...], "hasNextPage": bool}
    def showtimes(self, theater_id: int, day: date, tz: str) -> List[dict]
```
URLs: `https://www.cinemark.com/papi/theaters?pageNumber={page}&pageSize=50&radius=50&zipcode={zip}` and `https://www.cinemark.com/papi/theaters/{id}/showtimes?date={YYYY-MM-DD}&timeZone={urlencoded tz}`. Default `fetch` uses `urllib.request` with a desktop Chrome `User-Agent`, `Accept: application/json`, 20 s timeout. Cache key = SHA-1 of URL, file `{cache_dir}/{key}.json` storing `{"at": wall_time, "body": parsed}`; TTL 86400 s for theater URLs, 600 s for showtimes. Cache hits do not sleep or count toward pacing. A lock serializes requests.

Verify during implementation that the paging parameter is really `pageNumber` (one live request for page 2, compare first `theaterId` with page 1); if not, use the name the site's own page sends.

- [ ] **Step 1: Write failing tests** with a fake `fetch` recording calls and fake `clock`/`sleep`/`wall`, `cache_dir` in a `tempfile.TemporaryDirectory`:

```python
def test_paces_requests(self):      # two different URLs → sleep called with ~2.0 before the second
def test_cache_hit_skips_fetch(self):   # same showtimes call twice → fetch called once, no sleep on second
def test_showtime_cache_expires(self):  # advance wall by 601 → fetch called twice
def test_theater_cache_lasts_a_day(self):  # advance wall by 3600 → fetch called once
def test_html_200_is_blocked(self):     # fetch returns (200,"text/html",b"<html>Just a moment") → CinemarkBlocked
def test_403_is_blocked(self):          # (403, "text/html", b"") → CinemarkBlocked
def test_only_papi_paths(self):         # every recorded URL startswith "https://www.cinemark.com/papi/theaters"
def test_blocked_not_cached(self):      # blocked call then good call → second fetch happens, returns data
```

- [ ] **Step 2:** Run `python3 -m unittest tests.test_cinemark -v` → FAIL.
- [ ] **Step 3:** Implement `Client`.
- [ ] **Step 4:** Run → all PASS.

### Task 4: Search orchestration

**Files:** Create `seatfinder/search.py`, `tests/test_search.py`

**Interfaces:**
- Consumes: `core.*`, `Client`, `CinemarkBlocked`.
- Produces:
```python
MAX_FETCHES = 60
class BadInput(ValueError): ...     # message is user-facing
def parse_params(q: Dict[str, str], today: date) -> dict   # {"zip","radius_km","start","end","n"}
def run_search(params: dict, client, now: datetime) -> Iterator[dict]
```
`parse_params` rules: `zip` exactly 5 digits; `radius` float in (0, 80]; `start`/`end` ISO dates, `start >= today`, `end >= start`, span ≤ 14 days; `n` int in [1, 20].

`run_search` events, in order:
`{"type":"theaters","count":k,"names":[...]}` → per fetch `{"type":"progress","done":i,"total":k*days,"theater":name,"date":iso}` → `{"type":"result","movies":[...],"theaterCount":k,"dayCount":d,"showtimeCount":m}`.
Or a single terminal `{"type":"error","message":...}` for: no theaters in radius ("No Cinemark theaters within X km of ZIP"), `k*days > MAX_FETCHES` ("Search too wide: K theaters × D days = N lookups, limit 60. Shrink radius or dates."), `CinemarkBlocked` (its message; stop immediately, no partial result).
Theater paging: fetch pages until a page's last theater is beyond the radius or `hasNextPage` is false; cap at 7 pages.

- [ ] **Step 1: Write failing tests** with a fake client returning fixture data:

```python
def test_parse_ok(self):
    p = parse_params({"zip":"75024","radius":"10","start":"2026-12-23","end":"2026-12-24","n":"4"}, date(2026,12,22))
    self.assertEqual((p["zip"], p["radius_km"], p["n"]), ("75024", 10.0, 4))
def test_parse_rejects(self):   # each raises BadInput
    for bad in [{"zip":"7502"},{"zip":"abcde"},{"radius":"0"},{"radius":"-5"},{"radius":"500"},
                {"start":"2026-12-25","end":"2026-12-24"},{"start":"2026-12-01"},{"n":"0"},{"n":"x"},
                {"end":"2027-02-01"}]: ...
def test_happy_path_events(self):    # theaters → progress×(k*days) → result; result showtimeCount > 0
def test_no_theaters(self):          # radius 0.1 km → single error event, zero showtimes() calls
def test_too_wide(self):             # 10 theaters × 7 days → error event, zero showtimes() calls
def test_blocked_stops(self):        # showtimes raises CinemarkBlocked on 2nd call → error event, no 3rd call, no result
def test_stops_paging_past_radius(self):  # page 1 last theater beyond radius → theaters_page called once
```

- [ ] **Step 2:** Run `python3 -m unittest tests.test_search -v` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → all PASS.

### Task 5: Server and page

**Files:** Create `seatfinder/server.py`, `run.py`, `seatfinder/static/index.html`

**Interfaces:**
- Consumes: `parse_params`, `run_search`, `BadInput`, `Client`.
- Produces: `GET /` → index.html; `GET /static/<name>` → file from `seatfinder/static` (reject names containing `/` or `..`); `GET /api/search?zip=&radius=&start=&end=&n=` → `application/x-ndjson`, one event per line, flushed per event; `BadInput` → one `error` event. `run.py` binds `127.0.0.1:8765` (`--port` to change), prints the URL, uses `ThreadingHTTPServer` and one shared `Client`.

Page (matches the approved mockup): form with ZIP, radius km (default 10), from/to dates (default today), seats together (default 4), Search button; progress line; results grouped movie → theater (name · km) → rows `time | format | "F of T free" | label pill | Seat map link (target=_blank, rel=noopener)`; labels shown as Likely / Maybe / Tight with green / amber / red pills; a "Find N together" bookmarklet link under results, N from the form. Reads the stream with `fetch` + `ReadableStream`, splitting on newlines. All feed text inserted with `textContent`, never `innerHTML`. Light and dark via `prefers-color-scheme`. Empty result: "No showtimes with N+ seats free."

- [ ] **Step 1:** Implement server, `run.py`, and page.
- [ ] **Step 2:** Add `tests/test_server.py`: start server on port 0 with a fake client in a thread; assert `GET /` is 200 HTML; `GET /static/../run.py` is 404; `GET /api/search?zip=bad` returns one line with `"type": "error"`; a valid query returns lines ending in a `result` event.
- [ ] **Step 3:** Run `python3 -m unittest discover -s tests -v` → all PASS.

### Task 6: Row checker bookmarklet

**Files:** Create `seatfinder/static/runs.js`, `seatfinder/static/bookmarklet.js`, `tests/runs.test.js`; modify `server.py`, `index.html`

**Interfaces — Produces:**
```js
// runs.js — works as a plain script (defines globalThis.findRuns) and under node (module.exports)
// seats: [{row: string, pos: number, free: boolean}]  → [{row, start, end, length}] for every maximal
// run of free seats with consecutive pos in one row whose length >= n. A gap in pos breaks a run.
function findRuns(seats, n)
```
`GET /bookmarklet.js?n=4` → `runs.js` + `bookmarklet.js` concatenated with `N` substituted (n validated as int 1–20). The page builds the `javascript:` link by fetching that text and URI-encoding it.

- [ ] **Step 1: Write failing tests** in `tests/runs.test.js` (`node:test`, `node:assert`):

```js
const S=(row,str)=>[...str].map((c,i)=>({row,pos:i+1,free:c==='o'}));
test('finds run of exactly n', ()=> assert.deepEqual(findRuns(S('C','xxooooxx'),4), [{row:'C',start:3,end:6,length:4}]));
test('longer run reported whole', ()=> assert.equal(findRuns(S('E','xoooooox'),4)[0].length, 6));
test('short runs ignored', ()=> assert.deepEqual(findRuns(S('B','xoooxooox'),4), []));
test('runs do not cross rows', ()=> assert.deepEqual(findRuns([...S('A','xxoo'),...S('B','ooxx')],4), []));
test('aisle gap breaks run', ()=> assert.deepEqual(findRuns([{row:'A',pos:1,free:true},{row:'A',pos:2,free:true},{row:'A',pos:4,free:true},{row:'A',pos:5,free:true}],4), []));
test('unsorted input', ()=> assert.equal(findRuns(S('A','oooo').reverse(),4).length, 1));
test('n=1', ()=> assert.equal(findRuns(S('A','oxo'),1).length, 2));
```

- [ ] **Step 2:** Run `node --test tests/` → FAIL.
- [ ] **Step 3:** Implement `runs.js`. Run → PASS.
- [ ] **Step 4: Read the seat map markup.** Open ONE seat map link from a real search result in the browser pane (a normal page view, as a user would). Note how a seat element exposes row, seat number/position, and state (available / taken / wheelchair / companion), and whether seats are DOM elements, SVG, or canvas. Record the selectors in a comment at the top of `bookmarklet.js`.
- [ ] **Step 5:** Implement `bookmarklet.js`: collect seats from the DOM into `{row,pos,free}` (wheelchair and companion seats count as not free), call `findRuns`, outline matching seats (`outline: 3px solid #1D9E75`), and show a fixed banner at top: "K rows fit N together: row C (seats 3–6), …" or "No row has N seats together." Running it again clears previous outlines first. No network requests. If no seats are found: banner "Open a Cinemark seat map first."
  If the seat map is canvas-drawn with no per-seat DOM and no data already present on the page: stop and report to the user; do not add any request to the seat-map path.
- [ ] **Step 6:** Add the `/bookmarklet.js` route and the drag link on the page; add a server test that `n=4` response contains `findRuns` and that `n=abc` is 400.
- [ ] **Step 7:** Run `python3 -m unittest discover -s tests -v && node --test tests/` → all PASS.

### Task 7: README and live check

**Files:** Create `README.md`

- [ ] **Step 1:** README: what it does, `python3 run.py`, how to install and use the bookmarklet, what the labels mean, the limits (US only, 60 lookups per search, seat counts up to 10 min old, app never reads seat maps itself), how to run tests.
- [ ] **Step 2:** Start `python3 run.py`, open `http://127.0.0.1:8765`, run one narrow real search (one ZIP, 10 km, one day, 4 seats). Confirm: progress updates, results render, local times match Cinemark's theater page for one showtime, a Seat map link opens the right showtime, bookmarklet highlights rows there. Check the page in light and dark.
- [ ] **Step 3:** Confirm from the server log / cache directory that the run made only `/papi/theaters` requests.

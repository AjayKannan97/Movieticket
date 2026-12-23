# Cinemark Seat Finder

Finds Cinemark showtimes near you that still have room for your group to sit
together. Runs on your own machine. Read-only: it never buys or holds tickets.

## Run

```bash
python3 run.py
```

Open http://127.0.0.1:8765. Needs Python 3.9+, nothing to install.
Use `--port 9000` for another port.

## Use

1. Enter a US ZIP code, a radius in km, a date range, and how many seats you
   want together. Optionally set an earliest and/or latest start time (theater
   local time) to keep only, say, evening shows; a window like 21:00 to 01:00
   wraps past midnight. Press Search.
2. Results are grouped by movie and ordered by **best availability**: within a
   movie, the showtime with the largest share of free seats comes first (ties:
   more free seats, then nearer theater, then earlier start), and the movie
   with the emptiest showtime comes first. Switch to **Theater and time** to
   see them by theater (nearest first) and start time instead. "Best" is
   judged from seat counts only; which exact seats are free is on the seat map.
   Each showtime shows seats free and a label:
   - **Likely** — at least 30% of seats free and at least 3× your group size
   - **Tight** — under 10% free, or fewer than 2× your group size
   - **Maybe** — anything in between
   Showtimes with fewer free seats than your group are not listed.
3. Click **Seat map** to open Cinemark's own page for that showtime.

### Row checker

After a search, drag the **Find N together** button to your bookmarks bar.
On any Cinemark seat map page, click the bookmark: every run of N or more
adjacent free seats in one row gets an orange outline, and a banner lists the
rows. Wheelchair and companion spaces are not counted as free seats. An aisle
breaks a run. Drag the button again if you change the group size.

## Limits

- US cinemark.com only.
- A search may cover at most 60 theater-days (theaters × days), 14 days, 80 km.
- Requests to Cinemark go one at a time, 2 seconds apart. Seat counts are
  cached for 10 minutes, the theater list for 24 hours (in `.cache/`).
- The app reads only Cinemark's theater and showtime feeds. It never fetches
  seat maps itself: Cinemark's robots.txt closes those pages to automated
  clients, so exact seats are read only in your browser, on a page you opened.
- If Cinemark answers with a block page, the search stops with a message.
  Wait and try again later.
- Cinemark can change its feeds or seat map page at any time. If results stop
  appearing or the row checker says "Open a Cinemark seat map first" on a seat
  map, the code in `seatfinder/cinemark.py` or `seatfinder/static/bookmarklet.js`
  needs updating.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

```bash
node --test tests/
```

Tests use saved samples in `tests/fixtures/` and never contact Cinemark.

## Layout

- `seatfinder/core.py` — filtering, labels, links, grouping (pure logic)
- `seatfinder/cinemark.py` — paced, cached feed reader
- `seatfinder/search.py` — input checks and search steps
- `seatfinder/server.py` — local web server
- `seatfinder/static/` — the page, the run finder, the bookmarklet
- `docs/superpowers/` — design and build plan

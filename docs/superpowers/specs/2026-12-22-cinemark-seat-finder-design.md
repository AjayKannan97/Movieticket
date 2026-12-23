# Cinemark Seat Finder — design

Date: 2026-12-22

## Intent

Find, in one search, which Cinemark showtimes near a place still have room for a
group to sit together (3, 4, or any number of adjacent seats in one row), across
all theaters within a chosen radius and across a chosen date or date range.
Today that means opening every theater, every date and every showtime by hand.

## Goals

- Input: US ZIP code, radius in km, start date, end date, group size.
- Output: movies now playing at Cinemark theaters inside the radius, with every
  showtime that still has at least *group size* seats free, ranked so the
  showtimes most likely to have the group together come first.
- One click from any result to Cinemark's own seat map for that showtime.
- On the seat map, a helper that highlights every row with *group size*
  adjacent free seats.

## Non-goals

- Buying or holding tickets. The tool is read-only and ends at Cinemark's page.
- Alerts, watching, scheduled re-checks. One-shot search only (user's choice).
- Countries other than the US (cinemark.com). Other Cinemark sites are separate.
- Accounts, hosting, multi-user. Runs on the user's own machine.

## Anti-goals

- Automated fetching of seat maps. Cinemark's robots.txt disallows
  `/TicketSeatMap` and `/tickets/` for automated clients. The app never
  requests those paths. Only the user's own browser does, when they click.
- Hammering the site. Requests are paced and cached.

## Approaches considered

- **A. Search app + seat-count ranking + in-browser row checker — picked.**
  The showtime feed already reports `seatsAvailable` and `totalSeats`, which
  answers the question for most showtimes. A bookmarklet confirms exact rows on
  the seat map page the user opens themselves.
- **B. Search app + seat-count ranking only.** Simpler, but nearly-full
  showtimes need eyeballing.
- **C. Fully automated seat-map reading.** Exact answers with no clicks, but
  goes against Cinemark's stated bot rules, risks an IP block, and is brittle
  against the bot wall. Dropped.

User picked A.

## What the probe found (2026-12-22)

- `GET /papi/theaters?zipcode=&radius=&pageSize=` → JSON, paged
  (`data`, `hasNextPage`). Each theater has `theaterId`, `theaterName`,
  address, `latitude`, `longitude`, `distanceInMiles`, `timeZone`. The `radius`
  parameter did not appear to limit results (336 theaters came back for
  radius 50), so the app filters by `distanceInMiles` itself and stops paging
  once a page goes past the radius.
- `GET /papi/theaters/{id}/showtimes?date=YYYY-MM-DD&timeZone=` → JSON list of
  movies, each with `movieTitle`, `movieRating`, `movieRuntimeMinutes`,
  `moviePosterUrl`, `cinemarkMovieId`, and `showtimesByPrintType[]` holding
  `printTypeName` and `showtimes[]` with `id`, `linkedShowtimeId`, `startTime`
  (UTC), `seatsAvailable`, `totalSeats`, `status`.
- `GET /papi/theaters/{id}/showtime-dates?timeZone=` → dates with showtimes.
- Seat map link shape:
  `/TicketSeatMap/?cinemarkMovieId=&linkedShowtimeId=&showtime=<local ISO>&showtimeId=&theaterId=`
- Both feeds answer a plain server-side request with a browser user agent.
- robots.txt: `Crawl-delay: 10`.

## Design

Builder's calls unless marked otherwise.

**Shape.** Local web app. Python standard library only (machine has Python
3.9.6; no installs): a small HTTP server serving one HTML page and one JSON
search endpoint. A server is needed because a browser page cannot call
Cinemark's feeds cross-site.

**Search flow.**
1. Convert km to miles. Fetch theater pages for the ZIP until distance exceeds
   the radius. Keep theaters with `distanceInMiles` ≤ radius.
2. For each theater and each date in range, fetch showtimes.
3. Drop showtimes that are in the past, not on sale, or have
   `seatsAvailable` < group size.
4. Label each remaining showtime by how likely the group sits together:
   - **Likely** — plenty free (free share ≥ 30% and free ≥ 3 × group size)
   - **Maybe** — in between
   - **Tight** — few left (free < 2 × group size or free share < 10%)
   Thresholds are starting guesses; one constant each, easy to tune.
5. Group results by movie, then theater (nearest first), then time. Show
   "128 of 273 free", the label, format (XD, 3D…), local start time, and a
   "Seat map" link.

**Pacing and cache.** One request at a time to Cinemark, spaced (default 2 s;
the feeds are what the site's own pages call on every visit, but stay gentle).
Responses cached on disk: theaters 24 h, showtimes 10 min. The search endpoint
streams progress so the page can show "theater 3 of 8, date 2 of 5". Hard cap
on theater × date requests per search (default 60) with a clear message when a
search is too wide.

**Row checker.** A bookmarklet the page offers as a drag-to-bookmarks link,
with the group size baked in. Run on a Cinemark seat map the user has opened,
it reads the seats already on that page, finds runs of N adjacent free seats in
one row, and outlines them. It makes no network requests. Its selectors depend
on the seat map's markup, to be read from one seat map page during the build.

**Errors.** Bad ZIP, no theaters in radius, Cinemark returning non-JSON or a
block page: each gets a plain message on the page. On a block the app stops the
search rather than retrying.

**Tests.** Unit tests for the pure parts: km→miles and radius filter, showtime
filtering and labelling, seat-map link building, date-range expansion, and the
adjacent-run finder used by the bookmarklet — run against saved sample feed
responses, not the live site.

## Left to the builder

- File layout, page styling, exact progress format.
- Bookmarklet selectors (needs one look at a live seat map page).
- Whether wheelchair/companion seats count as free for the row checker
  (default: no).

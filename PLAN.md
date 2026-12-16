# awful — Build Plan (CLI first pass)

Implements `SPEC.md` R1–R15. Each milestone ends with passing tests and a local commit.

## Stack

| Concern  | Choice                                   |
|----------|------------------------------------------|
| CLI      | `typer` (argument parsing, help)         |
| Output   | `rich` (tables, colour, spinners)        |
| HTTP     | `httpx`                                  |
| Storage  | stdlib `sqlite3`                         |
| Dev      | `pytest`, `ruff`                         |

## Layout

```
src/awful/
  cli.py          typer app: awful, update, round, engines        (R14)
  config.py       version, DB path + override, User-Agent         (R12, R13)
  db.py           connection, schema, migrations (PRAGMA user_version)
  squiggle.py     Squiggle API client: teams, games by year       (R12)
  sync.py         initial load + incremental update, offline      (R1, R2, R11)
  ladder.py       ladder at any (year, round)                     (R8)
  queries.py      ladder positions, head-to-head, ground, streak  (R3)
  rounds.py       current round / off-season resolution           (R5, R10)
  engines/
    base.py       Engine protocol, Prediction, registry           (R4)
    ladder.py     ladder engine                                   (R7)
  evaluation.py   replay engines over past seasons                (R9)
  render.py       rich views for rounds, predictions, engines     (R5, R6)
tests/
  fixtures/squiggle/   saved API responses                        (R15)
```

## Data model

- `teams(id, name, abbrev)` — Squiggle team IDs.
- `games(id, year, round, roundname, is_final, start_unix, venue, hteam_id, ateam_id, hscore, ascore, complete, winner_id, updated)` — Squiggle game ID as primary key; upserted on every sync.
- `meta(key, value)` — e.g. last successful sync time.

Sync strategy: on first run, fetch the last 10 completed seasons plus the current season. On update, fetch any missing completed seasons, then re-fetch the whole current season (about 200 games) and upsert. That picks up results, fixture changes and newly scheduled games without relying on change tracking.

## Milestones

1. **Scaffold.** Add dependencies, `awful --help` working, pytest + ruff configured.
2. **Squiggle client + fixtures.** Client with User-Agent; capture real responses into `tests/fixtures/` (needs one live fetch, with your approval).
3. **Database + sync.** Schema, initial load, incremental update, offline fallback with stale notice, DB path override.
4. **Ladder + queries.** Ladder at any round (4/2 points, percentage); R3 queries.
5. **Current round.** Earliest unplayed home-and-away round in Melbourne time; off-season fallback to next season's Opening Round/Round 1, else engine history.
6. **Engine framework + ladder engine.** Common API, registry, ladder engine incl. Round 0/1 and new-team rules.
7. **Evaluation.** Replay engines over stored seasons; draws count as correct.
8. **CLI polish.** rich views for all commands, plus empty, loading and error states. Visual check via rich SVG exports at narrow (60 col) and wide (120 col) widths.

All eight milestones are done. The web app is planned below.


---

# awful 0.2 — Build Plan (web app)

Implements `SPEC.md` R30–R35: a limited, read-only web front end alongside the CLI. Same rules as before: each milestone ends with passing tests, a visual check and a local commit.

## Stack

| Concern    | Choice | Why |
|------------|--------|-----|
| Server     | `starlette` + `uvicorn` | Small, well-tested, async Python; serves the JSON API and static files. Flask or FastAPI would also do; FastAPI adds weight we don't need. |
| Front end  | Plain HTML, CSS and JavaScript modules | Matches the tech constraints; no build step, no Node toolchain. |
| Fonts      | One open-licensed display font and one text font, bundled (e.g. "Fredoka" for headings, "Inter" for text) | Fun but readable; bundled so the page makes no outside requests. |
| Tests      | `pytest` with Starlette's test client (uses our existing `httpx`) | API tests run like the rest of the suite, never touching the network. |
| Visual QA  | headless Chrome screenshots, extending `scripts/screenshots.py` | Desktop (1280 px) and mobile (390 px), light and dark. |

New runtime dependencies: `starlette`, `uvicorn`. Both go in the venv via `uv add`.

## Layout

```
src/awful/
  cli.py            + `awful serve [--host] [--port] [--open]`
  roundinfo.py      shared round data for the CLI and web: titles, local times,
                    consensus, engine tips, results, tally (moved out of render.py)
  teams.py          club colours for badges (vertical stripes, left to right)
  web/
    app.py          Starlette app: routes, error handling
    api.py          JSON for seasons and rounds (built on roundinfo.py)
    static/
      index.html    single page
      app.css       design tokens, layout, animation
      app.js        fetch, render cards, drop-downs, URL handling
      fonts/        bundled fonts + their licences
tests/
  test_web.py       API and page tests
```

Splitting `roundinfo.py` out of `render.py` keeps one source of truth: the CLI and the web show identical tips, margins, ticks and tallies.

## API

Read-only JSON, all from the local database:

- `GET /api/seasons` → stored years, each year's rounds (`number`, `name`, `played`/`total` games), and the round to open on (R5).
- `GET /api/rounds/{year}/{round}` → the round title details; each game (start time and zone label, teams with names and abbreviations, ground, scores, `status`: upcoming / live / played); the consensus (winner, margin, share, correct); each engine's tip (name, weight, winner, margin, correct, or abstained), heaviest first; and the round tally (R35: the consensus's correct and tipped games, which drives the round score).
- Unknown year or round → `404` with a friendly message the page can show.

## The page

```
┌──────────────────────────────────────────────────────────────┐
│  awful  ·  footy tips from ten engines and one hunch         │
│  [ 2026 ▾ ]  [ Round 6 ▾ ]        ‹ prev   next ›            │
│  ╭──────────────────────────────────────────────────╮        │
│  │ Consensus this season  38 of 54 · 70%  ▓▓▓▓▓▓▓░░ │        │
│  ╰──────────────────────────────────────────────────╯        │
│  9 games · Fri 17 – Sun 19 Apr · all played                  │
├──────────────────────────────────────────────────────────────┤
│  FRI 17 APR                                                  │
│  ┌────────────────────────────────────────────────────────┐  │
│  │ 7:40pm AEST · M.C.G.                                   │  │
│  │  (COL) Collingwood   92  –  71   Carlton (CAR)         │  │
│  │  Consensus  COL by 14 · 72%                   ✓        │  │
│  │  ▸ Why did we predict this? (past games)  (8 of 10 got it right)      │  │
│  └────────────────────────────────────────────────────────┘  │
│  ...                                                         │
│  Tips this round:  Consensus 7/9 · Elo 6/9 · ...             │
└──────────────────────────────────────────────────────────────┘
```

- **Ladder (R36):** a masthead button (ladder picture and the word "Ladder") opens a dialog with the premiership table after the selected round, from `GET /api/ladder/{year}/{round}`. Phones drop the scores and abbreviate team names, as the CLI does on narrow terminals.
- **Round score (R35):** a banner under the drop-downs reading "awful got 7 of 9 right! 77%", with a progress bar. A round in play reads "Round so far"; before any result it says so.
- **Choosing a round:** the year and round drop-downs, previous/next buttons and the `←`/`→` keys. The choice lives in the URL (`/2026/6`), so bookmarks, sharing and the back button work. The page opens on the round plain `awful` would show.
- **Game cards:** grouped by day; start time in the ground's local time; team badges as a circle of vertical stripes in each club's colours, e.g. black and white for Collingwood, brown and gold for Hawthorn (no club logos, which are trademarks); the consensus tip as a pill with its margin and share of weight.
- **Upcoming games:** no score, just the tip. A share-of-weight meter shows how split the engines are.
- **Played games:** the score with the winner emphasised, the result, and a ✓ or ✗ stamp on the consensus. A live game shows its score with a gentle pulse.
- **"Why do we predict this?" (or "Why did we predict this?" for played games):** a native `<details>` section (keyboard and screen-reader friendly), closed by default. Inside, one row per engine, heaviest weight first: name, then the tip and margin with its weighting in brackets, plus ✓/✗ for played games and "–" when it abstains. Only one section is open at a time. Hovering or focusing an engine name opens a popover with its `awful engines explain` text (from the round payload's `explanations`), following the row as the page scrolls.
- **Round tally:** a footer strip of correct tips for the consensus and each engine, with the best highlighted, as in the CLI.

## Look and feel: modern, fun, a little whimsical

- **Palette:** warm cream background (deep navy in dark mode), Sherrin red as the accent, grass green for ✓, a soft coral for ✗, ink-dark text. Design tokens as CSS custom properties, so light and dark modes are just two sets of values.
- **Type:** a rounded, friendly display face for headings and scores; a clean text face for everything else; tabular numbers so scores line up.
- **Shape:** generous rounded cards with soft shadows and a faint mown-grass stripe at the top of the page.
- **Whimsy, in small doses:**
  - ticks and crosses land with a quick rubber-stamp animation;
  - the loading state is a footy tumbling end over end, with rotating lines like "Consulting the engines…" or "Checking the wind at Kardinia Park…";
  - a unanimous tip gets a tiny "all ten agree" ribbon; a perfect round for the consensus gets a burst of confetti (once);
  - empty states with personality, e.g. "No footy this round. Go kick the footy in the park."
- **Restraint:** animations are short, never block reading, and switch off when the system asks for reduced motion.

## States

- **Loading:** skeleton cards in the shape of the real ones, plus the tumbling footy.
- **Empty:** a season with no fixture yet, or a round with no games, gets a friendly message and a way back to the current round.
- **Error:** server unreachable or round not found, with a "try again" button; the drop-downs stay usable.
- **Stale data:** if the database hasn't been updated recently, a small note suggests running `awful update` (the web app never downloads data itself).

## Milestones

- **W1 — Version and skeleton (done).** Version 0.2.0. Add `starlette` and `uvicorn`; `awful serve` serves a placeholder page and `/api/health`; it binds to `127.0.0.1:8000` and gives a friendly message if the port is busy.
- **W2 — Shared round data (done).** Move round titles, local times, consensus, engine tips, results and tallies into `roundinfo.py`; the CLI renders from it with identical output, which the existing tests check.
- **W3 — JSON API (done).** `/api/seasons` and `/api/rounds/{year}/{round}`, with tests for upcoming, played, live and missing rounds and for draws in the round tally.
- **W4 — Round page (done).** Drop-downs, prev/next, URL routing, the round score banner, day groups, game cards with team badges and the consensus, upcoming and played states, round tally.
- **W5 — Engine details (done).** The expandable "Why do we predict this?" section with ✓/✗ and abstentions; keyboard and screen-reader checks.
- **W6 — Whimsy and polish (done).** The palette, type, stamps, tumbling-footy loader, ribbons and confetti; light and dark; reduced motion; loading, empty and error states; screenshots at desktop and mobile sizes.
- **W7 — Docs (done).** README section for `awful serve` with screenshots in `docs/screenshots/`; SPEC and PLAN status updated.

## Decisions

1. **Framework:** Starlette + uvicorn.
2. **Data:** the web app is strictly offline; it reads the local database and never syncs (run `awful update` for fresh data).
3. **Team badges:** vertical stripes in each club's own colours.
4. **Scope:** rounds only for 0.2, plus the round score (R35). The premiership table, engine scores and weights stay in the CLI.

## Notes

- **Round score cost:** none beyond the round's own tally, which is already computed for the round.


---

# awful — Build Plan (static site)

Implements `SPEC.md` R38: `awful static` builds a copy of the web app that any static host (GitHub Pages first) can serve, with every round of every stored season and the consensus for each. Same rules as before: each milestone ends with passing tests and a visual check. Nothing is committed until reviewed.

## Approach

The web page already gets everything from three read-only JSON endpoints (`/api/seasons`, `/api/rounds/{year}/{round}`, `/api/ladder/{year}/{round}`). `awful static` calls the same `web/api.py` functions ahead of time, saves each answer as a `.json` file, and copies the page (HTML, CSS, JS) alongside. The page gets one switch, "read from the server" or "read the saved files"; everything else is shared. So the CLI, `awful serve` and the static site all show identical tips, margins, ticks and tallies, and there is no second renderer to keep in step.

No new dependencies.

## Output

```
site/
  .awful-static            marker: this folder was built by awful static (safe to replace)
  index.html               opens on the round plain `awful` would show at build time
  2026/6/index.html        one page per round, so /2026/6/ links and bookmarks work
  404.html                 friendly "not found", linking back to the current round
  static/app.css, app.js
  data/build.json          build time and awful version
  data/seasons.json        = /api/seasons
  data/rounds/2026/6.json  = /api/rounds/2026/6, minus the engine explanations
  data/ladder/2026/6.json  = /api/ladder/2026/6
  data/engines.json        engine explanations, stored once instead of in every round
```

Every round page is the same small HTML shell, so the per-round pages cost almost nothing. JSON is written with sorted keys and fixed formatting, so an unchanged database gives unchanged files (only `build.json` changes).

## Layout

```
src/awful/
  cli.py            + `awful static [DIR] [--base-url PATH]`
  static.py         the exporter: walk seasons and rounds, write JSON and pages,
                    build in a temp folder and swap it in
  web/
    api.py          round explanations split out so they can be stored once
    static/
      index.html    asset links relative to a <base href>, filled in by serve and static
      app.js        data source switch; routes relative to the base path;
                    build-time note; static-only wording
tests/
  test_static.py    layout, JSON equal to the live API, base URL, marker/safety, errors
```

## The page, in static mode

- **Data source:** `index.html` carries `<meta name="awful-data" content="static">` (or `"api"` from `awful serve`). In static mode `api()` maps `/api/rounds/2026/6` to `data/rounds/2026/6.json`, and so on. Explanations come from `data/engines.json`.
- **Base path:** each page gets `<base href="/awful/">` (or `/`). Assets and data load relative to it, and URL routing (`/2026/6`) strips it first. `awful serve` uses `/`, so it behaves exactly as now.
- **Opening round:** the site opens on the round from `seasons.json`'s `default`, i.e. the current round at build time.
- **Build note:** a small, quiet line ("Tips as of Wed 16 Dec, 1:54pm") so visitors know it's a snapshot.
- **Wording:** messages that tell the reader to run `awful update` are replaced by ones that make sense to a visitor ("This round isn't in the site yet").

## Milestones

- **S1 — Spec and plan (done).** R38 in SPEC.md (and `awful static` in R14), F8 updated, this plan.
- **S2 — Page data source and base path (done).** The `awful-data` switch and `<base href>` in `index.html` and `app.js`; relative asset links; routes relative to the base. `awful serve` unchanged, which the existing web tests check.
- **S3 — Exporter and command (done).** `static.py` and `awful static`: every stored season's rounds and ladders, `engines.json`, `build.json`, the page shells, `404.html`. Engines load once for the whole build. Temp-folder build and swap; replaces only an empty folder or a previous build (marker file). Friendly errors for a missing or old database or an unsafe target folder. Tests: file layout, each JSON equal to the live API's answer, base URL in pages, repeatable output, safety refusals.
- **S4 — Static-only polish (done).** The build note; visitor-friendly wording; the styled 404 page; games in progress at build time shown with their score at that moment.
- **S5 — Visual and link check (done).** Serve `site/` locally under a sub-path (as GitHub Pages would) with Python's `http.server`; follow every round link; screenshots at desktop (1280 px) and mobile (390 px), light and dark, extending `scripts/screenshots.py`. Run with `uv run python scripts/screenshots.py site DIR`; it checks 774 addresses.
- **S6 — Docs (done).** README section for `awful static`; SPEC and PLAN status updated; `site/` added to `.gitignore`.
- **S7 — GitHub Pages via GitHub Action.** A scheduled workflow (weekly during the season, plus a manual run button) that runs `awful update` and `awful static site --base-url /awful/`, then deploys `site/` to GitHub Pages at https://mrda.github.io/awful/ (no custom domain, so no `CNAME`; `site/` is never committed). Nothing is pushed or enabled on GitHub without your approval.
  - **Written** as `.github/workflows/pages.yml`: Sundays 23:00 UTC (Monday 9am AEST, 10am AEDT), March to September, plus a manual run button.
  - **Database:** starts from the committed `data/awful.db`; `awful update` re-downloads only unfinished seasons. The updated database isn't committed back, so the committed one stays as it is.
  - **Squiggle:** `AWFUL_CONTACT` is set to the maintainer's email address.
  - **To switch on:** push, then in the repository's Settings → Pages set the source to "GitHub Actions", and run the workflow once by hand.

## Decisions (proposed, for review)

1. **Reuse the web page with saved JSON**, rather than generating plain HTML per round. One renderer, identical output to `awful serve`; the cost is that the site needs JavaScript (as `awful serve` already does).
2. **Consensus weights:** every round uses the weights in the database at build time, as `awful round 2021 6` does. Engines only use games before each match, but weights tuned by `awful retune` have seen every stored season, so past rounds' consensus is slightly flattered. Recording the weights in force each week would fix this from now on, but there's no history to recover; left as future work.
3. **Ladder included:** the ladder pop-up (R36) comes along, so the site matches the app.
4. **Seasons:** every stored season, plus the current season's upcoming rounds.
5. **Output folder:** `site/` by default (any folder can be given). With the GitHub Action (S7) the folder name doesn't matter to Pages.
6. **Address:** https://mrda.github.io/awful/, built with `--base-url /awful/`. The Action deploys the build directly, so `site/` stays out of git and needs no `CNAME` file.

## Notes

- **Size:** 11 seasons, 256 rounds: 256 round files and 256 ladder files, 8.8 MB in all; small for GitHub Pages.
- **Build time:** about 3 seconds for 256 rounds, loading the engines once.

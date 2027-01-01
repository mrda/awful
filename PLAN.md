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
  data/build.json          build time, awful version and the database's hash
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
- **S7 — GitHub Pages via GitHub Action.** A scheduled workflow (weekly during the season, plus a manual run button) that runs `awful static site` on the committed database, then deploys `site/` to GitHub Pages at https://awful.michaeldavies.org/ (the custom domain is set in the Pages settings, so no `CNAME` file; `site/` is never committed). Nothing is pushed or enabled on GitHub without your approval.
  - **Written** as `.github/workflows/pages.yml`: Sundays 23:00 UTC (Monday 9am AEST, 10am AEDT), March to September, plus a manual run button.
  - **Database:** the committed `data/awful.db`, as it is: the Action doesn't run `awful update`, so new results are published by updating and committing the database.
  - **Squiggle:** never contacted by the Action.
  - **To switch on:** push, then in the repository's Settings → Pages set the source to "GitHub Actions", and run the workflow once by hand.

## Decisions (proposed, for review)

1. **Reuse the web page with saved JSON**, rather than generating plain HTML per round. One renderer, identical output to `awful serve`; the cost is that the site needs JavaScript (as `awful serve` already does).
2. **Consensus weights:** every round uses the weights in the database at build time, as `awful round 2021 6` does. Engines only use games before each match, but weights tuned by `awful retune` have seen every stored season, so past rounds' consensus is slightly flattered. Recording the weights in force each week would fix this from now on, but there's no history to recover; left as future work.
3. **Ladder included:** the ladder pop-up (R36) comes along, so the site matches the app.
4. **Seasons:** every stored season, plus the current season's upcoming rounds.
5. **Output folder:** `site/` by default (any folder can be given). With the GitHub Action (S7) the folder name doesn't matter to Pages.
6. **Address:** https://awful.michaeldavies.org/, served from the root, so built with `--base-url /` (originally https://mrda.github.io/awful/, which redirects there). The Action deploys the build directly, so `site/` stays out of git and needs no `CNAME` file.

## Notes

- **Size:** 11 seasons, 256 rounds: 256 round files and 256 ladder files, 8.8 MB in all; small for GitHub Pages.
- **Build time:** about 3 seconds for 256 rounds, loading the engines once.


---

# awful — Build Plan (honest evaluation and ground advantage)

Implements `SPEC.md` F7 (held-out evaluation) and F4 (ground-specific home advantage), in that order: F7 first, so F4 can be judged on games it was never tuned on. Same rules as before: each milestone ends with passing tests and a local commit; nothing is pushed without approval.

## Why

- **Accuracy is flattered today.** `awful engines` (R9) scores the consensus with today's weights, which `awful retune` fitted to every stored game, including the ones being scored. The engines' own constants (Elo's K and home bonus, Margin Rating's 6 points, the consensus margin's scale) were also fitted to 2017–2026. `awful retune` already has a held-out check, but it's leave-one-season-out: to score 2019 it trains on 2020–2026 as well, which a tipster in 2019 could never have done.
- **Home advantage is one number for everyone.** Home Ground, Elo and Margin Rating each give a flat bonus for playing at your home ground. In 2017–2026 the measured lift ranged from about +22 percentage points (Geelong, GWS, Essendon) to −7 (Collingwood); see `data/home_advantage.csv`. In an even matchup the bonus decides the tip, so a better bonus changes tips, not just margins.

## F7 — Walk-forward evaluation

**Idea:** score each season only with what was known before it started. For season Y, the consensus weights are tuned (the same search as `awful retune`) on seasons before Y only, then used to tip every game in Y. Engines already see only games before each kickoff, so the whole tip is then something awful could really have made at the time.

- **First season scored:** the third stored season (2019 now): two seasons to tune on, and Elo and Margin Rating need a season to warm up. Earlier seasons are training data only.
- **Engine constants:** fixed constants stay fixed for now (re-fitting every engine every season is a much bigger job), but the report says so. Constants that F4 adds are learned walk-forward from the start, so they need no such caveat.
- **Where it shows:**
  - `awful engines` gains a "walk-forward" line for the consensus next to the current one, overall and per season, with a one-line note on what it means ("weights tuned only on earlier seasons").
  - `awful retune` gains the walk-forward check alongside its leave-one-season-out one, and says plainly whether retuning beat the current weights on seasons that came after its training data.
  - A shared `awful.walkforward` module does the work, so F4 and later engines (F3, F5, F6) are judged the same way.
- **Cost:** reuses `retune.Cache` (every engine's tip on every game, computed once); one weight search per scored season, about 8 searches. Shown with the usual spinner; a few seconds.
- **Record the weights in force (proposed):** a `weight_history(effective_unix, engine, weight)` table, written whenever `awful consensus set` or `awful retune --apply` changes the weights. From then on, past rounds in `awful round`, the web app and the static site use the weights in force at each round's kickoff, not today's. Rounds before the first record keep using the oldest weights, with nothing to recover.

## F4 — Ground advantage, learned from the data

**Idea:** replace the flat home bonus with an advantage for each club at each ground, **re-estimated from the stored results every time it's needed**, never a fixed table. As new seasons are downloaded the estimates move with them. If Collingwood's MCG edge comes back, or a club moves grounds, awful follows automatically. `data/home_advantage.csv` and `scripts/home_advantage.py` stay as a one-off check and are never read by awful.

### The model (`awful.grounds`)

For a game at time T, fit a ridge regression to completed games (finals included) in the seasons before T's season, plus T's season up to T:

```
margin = strength(home, season) − strength(away, season)
       + league home edge                    (one number: average home-ground advantage)
       + club–ground edge(home, venue)       (pulled towards 0, i.e. the league average)
       − club–ground edge(away, venue)       (if the away team is also at home there)
       + travel edge × (who travelled)       (kept separate, so it isn't counted twice)
```

- **Team strength per season** soaks up how good each club was, so a strong club isn't credited with a "home advantage" that's really just being strong. This is what the raw lift in the CSV can't separate.
- **Shrinkage:** each club–ground edge is penalised towards 0 by the equivalent of K games (to be tuned walk-forward; around 20 to 40). With few games, a club's edge stays near the league average; with many, its own record dominates. Hawthorn at York Park (38 games) earns its own figure; a one-off game in Darwin doesn't move anything.
- **Which grounds count:** any ground where a club has been the listed home team in at least N games in the window (proposed N = 5), measured, not listed by hand. Secondary grounds (York Park, Marrara, Manuka, Bellerive) get their own measured edge instead of being ignored. `HOME_GROUNDS` in `venues.py` stays for the Travel engine and as the fallback before there's enough data.
- **Window:** the last W seasons with older seasons counting less (weight halves every H seasons); W and H tuned walk-forward, starting from W = 6, H = 3. Recent seasons matter most, but one odd season can't swing it.
- **Only the past:** like every engine, it uses only games before the kickoff it's asked about, so replaying 2019 never sees 2020.
- **Cost:** about 1,300 games and roughly 150 unknowns per fit. Fitted once per round (the answer can't change until a game is played) and cached, so a full replay is ~250 fits; well under a second each with numpy, which is already a dependency.

### Using it

- **Margin Rating:** `HOME_GROUND_POINTS × ground` becomes the learned edge in points. It's the natural home: same units, same regression shape.
- **Elo:** `HOME_GROUND_BONUS` becomes the learned edge converted to rating points (÷ `POINTS_PER_RATING`, 0.17).
- **Home Ground engine:** tips the side with the larger learned edge, by the difference. It **abstains when the edge is under a threshold** (proposed 2 points), so a ground with no real advantage casts no vote in the consensus. Shared and neutral grounds fall out of the same rule: equal edges mean abstain, not "tip the listed home team".
- **Explanations:** `awful engines explain` and the web popovers show the current edges, e.g. "Geelong at Kardinia Park: +19 points; Collingwood at the MCG: +1".
- **New command `awful grounds [<team>]`:** each club's current edge at each of its grounds, the games behind it and the league average. That's the dynamic version of the table from `scripts/home_advantage.py`.

### Judged by F7

The change is kept only if the walk-forward consensus tips at least as well as before and the margin error doesn't get worse, on 2019 onwards. The engine-level walk-forward scores of Home Ground, Elo and Margin Rating are reported before and after. If an engine gets worse, it keeps the flat bonus.

## Layout

```
src/awful/
  walkforward.py    per-season weight tuning on earlier seasons only; scoring (F7)
  grounds.py        ground-edge model: fit, cache per round, edge(team, venue, when) (F4)
  db.py             + weight_history table (migration)
  engines/
    home_ground.py  learned edges, abstain threshold
    elo.py          learned edge -> rating points
    margin_rating.py learned edge in points
  cli.py            walk-forward in `engines` and `retune`; new `grounds` command
tests/
  test_walkforward.py   never trains on the season it scores; matches retune on a toy set
  test_grounds.py       recovers a planted edge from synthetic games; shrinks small samples;
                        uses only earlier games; responds when later seasons change
```

## Milestones

- **H1 — Spec (done).** R39 (walk-forward evaluation), R40 (weight history), R41 (learned ground advantage), R42 (`awful grounds`) in `SPEC.md`; F4 and F7 marked as specified.
- **H2 — Walk-forward module (done).** `walkforward.py` on top of `retune.Cache`; tests.
- **H3 — Walk-forward in the CLI (done).** `awful engines` and `awful retune` show it; checked at 60, 80 and 120 columns. Baseline: 1,102 of 1,575 (70.0%), margin error 26.0 points, 2019–2026.
- **H4 — Weight history (done).** Table, migration, writes from `consensus set` and `retune --apply`; round views, the web app and the static site use the weights in force at each round.
- **H5 — Ground model (done).** `grounds.py` and `awful grounds`; tests with synthetic data, including a planted edge that changes between seasons and is followed.
- **H6 — Engines use it (done: kept off).** Margin Rating, Elo, Home Ground; tune K, N, W, H and the abstain threshold walk-forward; compare with the H3 baseline; keep only what helps. Update explanations, README and screenshots.

## Decisions (proposed, for review)

1. **Walk-forward, not leave-one-season-out**, as the headline "honest" score; keep the existing leave-one-season-out check in `retune` too.
2. **Engine constants stay fixed** in F7; only consensus weights and F4's new constants are learned walk-forward.
3. **Weight history (H4) is in scope.** It's the same honesty problem, seen on the site: past rounds currently show today's weights. Could be split out if you'd rather.
4. **Home grounds are discovered from the fixture** (N ≥ 5 home games in the window), not listed by hand; secondary grounds get their own measured edge.
5. **Home Ground abstains** below a 2-point edge, rather than always tipping someone.
6. **Recency:** decaying weights over a 6-season window rather than all of history equally.

## Results (H6)

Walk-forward, 2019–2026, 1,575 games. Correct tips:

| | Fixed bonuses | Learned (6 seasons, half-life 3, K = 30, N = 5) |
|---|---|---|
| Walk-forward consensus | **1,102** | 1,081 (all three engines learned) |
| Margin Rating | **1,112** | 1,095 |
| Elo | **1,105** | 1,096 |
| Consensus, learned Home Ground only | **1,102** | 1,096 (abstains below 2 points) |

- **Variants tried:** a league-only edge (no per-club edges), listed home grounds instead of discovered ones, a 3- or 10-season window with no decay, K from 10 to 100, N = 15, scaling the edges up, the fixed 6-point travel bonus with learned ground edges, and Home Ground abstaining below 0, 2 or 4 points. The closest was Margin Rating with a 10-season window (1,107). None beat the fixed bonuses.
- **Significance:** on games where the two versions tipped differently, the fixed bonuses were right 64 to 47 times for Margin Rating (p = 0.13) and 70 to 61 for Elo (p = 0.49). Consistent, but not conclusive.
- **Caveat:** the fixed bonuses were chosen by grid search over the same seasons, so this comparison slightly favours them.
- **Outcome:** each engine has a `LEARNED_GROUND` switch, off. `awful grounds` reports the learned edges, which follow the data. Re-run the comparison as seasons are added (switch an engine on, then compare the Walk-forward line in `awful engines`).

---

# awful — Build Plan (tipping accuracy)

Ideas for tipping more games right, best first. Nothing here is specified yet: each idea becomes a SPEC.md requirement only once it has earned its place.

## How each idea is judged

Every idea is judged by the walk-forward score (R39), against the H3 baseline: **1,102 of 1,575 (70.0%), margin error 26.0 points, 2019–2026**. An idea stays in only if it beats that, with a sign test on the games where the two versions tip differently, as in the H6 results. An idea that doesn't help is recorded here with its numbers and left off, like `LEARNED_GROUND`.

## Ideas, best first

1. **Rate teams on scoring shots, not just points.** Squiggle also gives each team's goals and behinds. Accuracy in front of goal is largely luck from week to week, so ratings built on scoring shots (or a blend, such as shots plus 0.3 × points) usually forecast better than ratings built on the final score. This needs a schema migration (goals and behinds for each team) and one re-fetch of the stored history from Squiggle, which needs approval first. Margin Rating, Elo and Form each get a "shots" variant to compare.
2. **Combine margins, not votes. (Tried: failed, see Results below.)** The consensus winner (R18) comes from a weighted vote, so an engine that barely leans counts as much as one that is sure. Two alternatives: tip the sign of the weighted margin, or fit a logistic model on the engines' predicted margins, refitted walk-forward each season. Either uses how strongly each engine leans, not just which way.
3. **Tune engine constants walk-forward. (Done, see Results below.)** The honest-evaluation plan kept engine constants fixed (Decision 2) and chose them using every stored season. Tuning them on earlier seasons only gives a truer score and may lift Elo and Margin Rating: Elo's K and season carry-over, the home and travel bonuses, and the Form window.
4. **Early-season handling.** In the first few rounds the ratings rest on only a few games. Pull each team towards its previous season's rating by a share that shrinks round by round, rather than a fixed carry-over.
5. **Weights that change through the season.** Ladder and Percentage mean little in the first few rounds of the season and a lot by July. Retune separate weight sets for early, middle and late season (each found walk-forward) and use the one for the game's round.
6. **Big wins count for less. (Tried in Margin Rating: failed, see Results below.)** Cap or squash large margins in Elo and Margin Rating, so a 100-point thrashing of a weak side doesn't move a rating five times as much as a 20-point win.
7. **A benchmark, not an input.** Squiggle's public leaderboard of computer models is the yardstick for how well awful tips. Feeding those models' tips into the consensus would mean awful no longer tips on its own, so they're used only for comparison.

## Considered and left out

- **Betting odds:** the strongest single predictor, but there's no source whose terms allow awful to use them (see ALT-DATASOURCES.md).
- **Team selections, injuries and weather:** no reliable, free source with terms that allow their use.

## Milestones (proposed)

- **T1 — Scoring shots (done: engine kept at 0%).** Schema 5 stores goals and behinds; the next sync re-fetches completed seasons stored without them, once (done for `data/awful.db`, with approval). The Scoring Shots engine (R50), and scores shown as goals.behinds (points) in the CLI and on the web (R49).
- **T2 — Experiments.** Try ideas 1–6 one at a time, walk-forward, recording each result in a Results table here.
- **T3 — Keep what wins.** Turn on only what beats the baseline; update SPEC.md, the engine explanations, README, screenshots and the changelog.

## Results (T1)

Scoring Shots is Margin Rating learning from a blend of the real margin and the scoring-shot margin (goals + behinds, at 3.6 points a shot, the 2017–2026 average).

- **Grid search, 2018–2026, 1,773 games** (the engine on its own, as Margin Rating's constants were chosen): shots share 0, ½ or 1; prior 6, 9, 12 or 18 games; carry-over 0.4, 0.6 or 0.8; then a finer grid around the best. Best: **½ shots, prior 6, carry-over 0.8: 1,248 correct, margin error 25.9** against Margin Rating's 1,249 and 26.2. Nearby settings scored 1,244–1,249, so the result is a plateau, not a lucky point. Pure shots did worse (1,238 at best), as did shots with Margin Rating's own constants (1,230).
- **Walk-forward consensus, 2019–2026, 1,575 games:** baseline 1,102 (70.0%); with Scoring Shots added 1,103; with Scoring Shots instead of Margin Rating 1,092.
- **Outcome:** shots help margins slightly but not tips, and Scoring Shots mostly agrees with Margin Rating, so it adds little to the vote. It's registered with a 0% default weight, shown and scored like Ground Advantage. Re-check as seasons are added, and try shots in Elo and Form under T2.

## Results (T2: shots in Elo and Form)

Each engine learns from a blend of the real margin and the scoring-shot margin (3.6 points a shot), as Scoring Shots does.

- **Each engine alone, 2018–2026, 1,773 games:** Elo gains nothing (1,239 with or without shots at its own K and margin scale, and no better with K 40–80 or scale 40–80; margin error 26.2 against 26.3). Form at its 8-game window gains 8 (1,173 with ¼ or ½ shots against 1,165; margin error 27.4 against 27.6).
- **Walk-forward consensus, 2019–2026, 1,575 games:** baseline 1,102; Form with ½ shots 1,105; Form with ¼ shots 1,101; Elo with ½ shots 1,104; both with ½ shots 1,101. Margin error improves slightly in every case (26.0 to 25.9).
- **Outcome:** no change. Differences of −1 to +3 games in 1,575 are noise, so Elo and Form keep learning from points. Shots help margins a little, not tips.

## Results (T2: combining margins, not votes) — failed experiment

Kept on the unmerged branch `combination-margins-engines`, with the full numbers in its PLAN.md. Walk-forward over 2019–2026 (1,575 games), nothing beat the weighted vote's 1,099 correct tips: the sign of the weighted margin got 1,094, regressions on the engines' margins 1,082–1,092, margins scaled to each engine's typical size 1,089, and a soft vote 1,095–1,099. Engines that predict big margins drown out the rest, and margin size carries more noise than the vote does. The consensus keeps its weighted vote.

## Results (T2: engine constants tuned walk-forward) — done

Each engine's constants that change its tips were searched on a grid: Elo (K, margin scale, home and travel bonuses, season regression; 135 sets), Margin Rating (ground points, prior games, carry-over; 60), Scoring Shots (shots share, prior games, carry-over; 18), Form (window of 4–20 games), Percentage (prior games) and Head to Head (half-life). Each season from 2019 used the set that tipped best on earlier seasons only: either all of them (expanding) or the last three (to follow change over time). 2019–2026, 1,575 games.

- **Each engine alone (fixed / all earlier seasons / last 3):** Margin Rating 1,112 / 1,105 / 1,098; Scoring Shots 1,111 / 1,102 / 1,106; Elo 1,105 / 1,086 / 1,088; Percentage 1,043 / 1,042 / 1,040; Head to Head 935 / 932 / 935; **Form 1,031 / 1,049 / 1,062**.
- **Walk-forward consensus:** fixed constants 1,103; every engine tuned on all earlier seasons 1,082; on the last 3 seasons 1,089; only Form tuned on all earlier seasons (it chose 12 games every season) 1,108; only Form tuned on the last 3 seasons 1,106.
- **Fixed constants are flattered:** they were chosen with every season's results, so tuned honestly the consensus would have tipped about 14–21 fewer games right (about 1%). The last three seasons follow change slightly better than all earlier seasons, but neither beats the fixed constants overall.
- **Form is the exception:** a longer window tips better than its 8 games. On the games where the two differ, last-3 tuning beat 8 games 119 to 94 (p = 0.10), and 12 games beat 8 games 115 to 97 (p = 0.24): consistent but not conclusive. Last-3 tuning chose 8, 12, 12, 12, 10, 20, 20 and 20 games for 2019–2026.
- **Outcome:** Form now uses 12 games, with its margin factor refitted to 0.74. Every other engine keeps its fixed constants.

## Results (T2: away-ground effect, and capping big wins) — failed experiments

Prompted by an [ABC article on tipping models](https://www.abc.net.au/news/2025-08-31/computers-algorithms-afl-tipping-random-outcomes/105716120), in which Tony Corke (Matter of Stats) allows for some teams playing worse at particular grounds when away. Its other ideas (home ground, percentage, scoring shots, weights tuned on past seasons) are already in awful.

- **Away-ground effect:** Margin Rating's margin, adjusted by the visitors' average past result at that ground against what Margin Rating expected, pulled towards 0 by K games. "Both" adjusts for the home team's record there too.
- **Capping big wins (idea 6):** Margin Rating learning from margins capped at 40 or 60 points. Not tried in Elo.

2019–2026, 1,575 games. Each engine alone, then the walk-forward consensus with it added, over three search seeds (0, 1000, 2000):

| | Correct alone | Margin error | Sign test against Margin Rating | Consensus with it added |
|---|---|---|---|---|
| Margin Rating (baseline) | **1,112** | **26.07** | | 1,105 / 1,108 / 1,111 |
| Away-ground, K = 20 | 1,094 | 26.11 | p = 0.06 | 1,112 / 1,117 / 1,108 |
| Away-ground, K = 10 | 1,081 | 26.27 | p < 0.01 | 1,100 / 1,105 / 1,107 |
| Away-ground, K = 5 | 1,071 | 26.57 | p < 0.01 | 1,092 / 1,102 / 1,103 |
| Both, K = 10 | 1,070 | 26.75 | p < 0.01 | 1,108 / 1,105 / 1,101 |
| Scoring Shots with away-ground, K = 10 | 1,082 | 26.05 | p = 0.01 | 1,104 / 1,102 / 1,097 |
| Margins capped at 60 | 1,091 | 26.44 | p < 0.01 | 1,102 / 1,109 / 1,107 |
| Margins capped at 40 | 1,070 | 27.03 | p < 0.01 | 1,103 / 1,111 / 1,111 |

- **Caveat:** Margin Rating's constants were chosen on these same seasons and weren't re-tuned for the variants, which slightly favours the baseline.
- **Outcome:** no change. Every variant tips fewer games right on its own, and the consensus differences are within the noise between seeds. Of the article's ideas, only team selection would bring new information, and Corke puts a star's absence at three or four points, six at most; it still needs a source whose terms allow its use.

## Investigation: a harder weight search

Would `awful retune` find better consensus weights with more random starting points? Run with 0.99.10's engines and weights (Form at 12 games), 2017–2026 for the fit and 2019–2026 walk-forward:

- **0 random starts:** best fit 1,385 of 1,971; walk-forward 1,106 of 1,575 (under a second).
- **20 (today):** 1,387; walk-forward **1,111** (4 seconds).
- **40:** 1,389; walk-forward 1,105 (8 seconds).
- **80:** 1,389; walk-forward 1,103 (17 seconds).
- **Outcome:** keep 20. A harder search fits past games slightly better, but the honest walk-forward score only wobbles (1,103–1,111), lowest with the most search. Weights near the top all tip within a few games of each other, so more search picks between them on noise and makes the chosen weights less stable, not better. Gains will come from better engines and more seasons, not more search.

## Investigation: tipping odds (branch `investigate-tipping-odds`)

- **Sources:** AusSportsBetting's AFL spreadsheet for history (opening and closing head-to-head and line from 2013; personal use only, so kept local), and The Odds API's free plan for upcoming games (500 credits a month; its terms allow storing and modelling). Betfair's free CSVs (2021 on, restrictive terms) and Footywire (stopped collecting, bans robots) were ruled out.
- **Built:** `awful update-odds`, two odds databases (`odds-historical.db` for AusSportsBetting, `odds.db` for The Odds API), and the Tipping Odds engine (R52, R53), which reads both, at 0% weight.
- **Coverage:** all 2,063 completed games in 2017–2026 matched, none missed.
- **On its own,** home-and-away 2019–2026 (1,575 games): 1,104 right with closing odds (70.1%), 1,099 with opening odds (69.8%). Its margins are the best of any engine (25.9 points off on average with closing odds).
- **In the consensus:** current weights get 1,123. Giving Tipping Odds 10–100% of the weight gets 1,102–1,114, and walk-forward retuning with it gets 1,101, so it doesn't help. Walk-forward tuning gave it only 3–18%.
- **Reading:** awful's consensus already tips about as well as the bookmakers. Closing odds know late team changes, so the real-time engine would sit between the opening and closing figures.
- **Outcome:** kept on the branch as an experiment. Not merged.

## Analysis: awful's consensus against the bookmakers (2017–2026)

All 2,063 played games, finals included, using each game's closing odds (AusSportsBetting) and the current consensus weights. Those weights were set after these games were played, so awful's figures are a little flattered.

- **By the favourite's price:**
  - $1.30 or shorter: 692 games. The bookmakers' favourite won 583 (84.2%); the consensus got 582 (84.1%).
  - Longer than $1.30: 1,371 games. The favourite won 850 (62.0%); the consensus got 861 (62.8%).
  - From $1.61 on, the favourite wins only about 55%, barely better than a coin toss.
- **Short-priced disagreements:** in only 8 of the 692 games at $1.30 or shorter did the consensus back the outsider. Counting a draw as right for both, the bookmakers got 5 and awful 4. In 6 of the 8, awful tipped the home team by just 1 point.
- **What the bookmakers' wins had in common:** Home Ground (a flat 8 points), Travel and Margin Rating (home by only 1–2 points) outvoted strong away-team signals from Form, Percentage and Ladder (often 20–30 points). The vote counts a slight lean the same as a strong one. The bookmakers also know the final teams and late injuries.
- **Across all disagreements it evens out:** the consensus and the favourite disagreed in 294 games. awful was right in 155 and the bookmakers in 143. awful backed the home team in 237 of the 294, so its home lean wins more than it loses.
- **Tweaks tested** (all games 2017–26 / home-and-away 2019–26; today's consensus gets 1,443 / 1,123):
  - Engines abstain when they lean by under 2–8 points: 1,404–1,423 / 1,091–1,104. Clearly worse; small leans carry information.
  - Follow the bookmakers when the favourite is $1.40 or shorter: 1,447 / 1,127. At most 4 more games: within chance, and flattered by hindsight weights and closing odds.
- **Decision:** no engine change for now.

## Analysis: awful's margin error (MAE) against Squiggle's models (2017–2026)

MAE (mean absolute error) is the average gap between predicted and actual margins; lower is better. Consensus margins, replayed with the weights in force each round, against the year-end [Squiggle leaderboards](https://squiggle.com.au/leaderboard/) (read 2026-12-30). Finals are included, as Squiggle does. Ranks count awful, and leave out models that missed games or have no MAE, and Squiggle's combined entries (Punters, Aggregate, s10).

| Season | Games | awful | Best model | Median model | awful's rank | awful, home-and-away only |
|---|---|---|---|---|---|---|
| 2026 | 218 | 24.88 | 24.62 | 25.51 | 3rd of 22 | 25.03 |
| 2025 | 216 | 27.15 | 25.84 | 26.57 | 17th of 21 | 26.76 |
| 2024 | 216 | 26.90 | 26.36 | 27.13 | 9th of 21 | 26.88 |
| 2023 | 216 | 26.00 | 24.91 | 26.02 | 12th of 25 | 26.50 |
| 2022 | 207 | 24.34 | 24.13 | 25.25 | 5th of 24 | 24.21 |
| 2021 | 207 | 27.57 | 26.83 | 27.43 | 12th of 16 | 26.81 |
| 2020 | 162 | 23.75 | 22.35 | 23.89 | 7th of 15 | 23.72 |
| 2019 | 207 | 26.88 | 26.39 | 27.30 | 3rd of 16 | 26.83 |
| 2018 | 207 | 26.90 | 26.55 | 27.23 | 4th of 12 | 26.73 |
| 2017 | 207 | 29.89 | 29.18 | 29.48 | 5th of 7 | 29.59 |
| All | 2,063 | 26.48 | | | | 26.36 |

- **Reading:** awful beats the median model in 7 of 10 seasons and never the best one. 2017 has no earlier season to learn from, and 2020's games were shorter, so its margins were smaller.
- **Caveat:** awful's constants, weights and margin scaling were chosen on these same seasons, while Squiggle's models tipped live, so awful's ranks are flattering. 2027 is the first fair comparison.

## Investigation: using MAE to adjust tips or margins — no change

Can past margin errors improve future tips or margins? Home-and-away games 2019–2026 (1,575), each adjustment fitted on earlier seasons only, against today's consensus and weights. "Margin decides" tips whichever team the adjusted margin favours; otherwise the vote still picks the winner. Gain is the MAE improvement per game, with its 95% interval.

| | Correct | MAE | Gain | Correct if margin decides |
|---|---|---|---|---|
| Today's consensus | **1,123** | 25.91 | | |
| Margin scale and home adjustment refitted yearly | 1,123 | 25.93 | −0.02 ± 0.17 | 1,099 |
| Blend of engine margins fitted to minimise MAE | 1,123 | **25.88** | +0.03 ± 0.23 | 1,103 |
| Votes weighted towards engines with low MAE | 1,110 | 25.92 | −0.01 ± 0.17 | |
| Corrected for each team's last 8 misses, shrunk by 15 games | 1,123 | 26.09 | −0.18 ± 0.25 | 1,081 |
| Corrected for each team's last 8 misses, shrunk by 5 games | 1,123 | 26.72 | −0.81 ± 0.42 | 1,058 |

- **Tips:** letting margins or MAE influence the winner costs 13 to 65 correct tips, in line with the failed experiment on combining margins above.
- **Margins:** nothing gains more than noise. A team's recent misses are mostly luck, so correcting for them makes margins worse.
- **Caveat:** today's weights were chosen on these same seasons, which slightly favours the baseline and could hide a small gain.
- **Outcome:** no change. MAE stays a yardstick: it's steadier than counting tips, so check new engines against it as well as correct tips.

## Results: a looser Streak price limit early in the season (not adopted)

The idea: let Streak (SPEC R54) take favourites up to $1.35 in rounds up to 10, then $1.20 for the rest of the season, to win more streak tips. Replayed over 2017–2026 (home-and-away, closing odds, the weights in force at the time), free hits included:

| Limit | Right | Wrong | Accuracy | Average best streak |
|---|---|---|---|---|
| $1.20 all year (current) | 262 | 44 | 86% | 16.2 |
| $1.35 to round 10, then $1.20 | 334 | 68 | 83% | 15.8 |
| $1.20 to round 10, then $1.35 | 344 | 71 | 83% | 17.7 |
| $1.30 all year | 380 | 80 | 83% | 17.7 |
| $1.35 all year | 416 | 95 | 81% | 17.3 |

- **More right tips, but no longer streaks.** The best streak was longer in 2 seasons, shorter in 3 and the same in 5.
- **Early rounds aren't safer.** Of the games awful was at least 90% sure of, favourites at $1.21–$1.35 won 77% of the time up to round 10 and 76% after it, against 91% and 90% at $1.20 or shorter. Each extra tip has about a 1 in 4 chance of ending the streak.
- **Other versions did no better.** Switching after round 3, 5, 8, 12 or 15, or starting at $1.25 or $1.30, gave average best streaks of 15.5 to 16.6. The differences between all these limits are small enough, over ten seasons, to be luck.

**Decision:** keep $1.20 all year. A looser limit only makes sense if the aim is the most right tips in total, whatever the resets.

## Investigation: Squiggle's power rankings — not adopted

Would the [power rankings](https://api.squiggle.com.au/#section_power) in Squiggle's API help, as an engine or alongside one? Up to 22 models rate every team each week, and Squiggle averages them into an "Aggregate". They go back only to Round 8, 2022. The ranking labelled round *r* already includes round *r*'s results, so each round was tipped from the one before. Tested on 2023–2026 (828 home-and-away games), with home advantage and scaling fitted on earlier seasons only.

| | Correct | Accuracy | MAE |
|---|---|---|---|
| awful's consensus (weights in force then) | 588 | 71.0% | 26.29 |
| Scoring Shots | 588 | 71.0% | 26.21 |
| **Power rankings (Aggregate)** | 582 | 70.3% | 26.18 |
| Elo | 581 | 70.2% | 26.42 |

- **Mostly a repeat:** it backs the same team as Scoring Shots in 92% of games and Elo in 90%. In the 80 decided games where it differed from the consensus, it was right in 37.
- **In the consensus:** at a 5% share, the total changed by one tip at most; at 20% it lost 6 (weights in force then) or 8 (current weights).
- **With weights retuned walk-forward (2024–2026):** 439 correct with it, 444 without.
- **In place of an engine:** the best swap, for Travel, gained 3 tips, which is within luck; replacing Streak lost 10.
- **For margins:** a walk-forward blend with the consensus cut MAE by 0.06 ± 0.38, and tipping from the blend lost 15 tips.
- **Early season:** its preseason ratings didn't help. In rounds 0–5 it got 123 of 180, against the consensus's 131.
- **Single models:** all 17 with enough games got fewer correct than the consensus over the same games.

**Decision:** leave them out. They add nothing measurable, awful would depend on other models being updated each week, and idea 7 above keeps Squiggle's models as a benchmark, not an input.

## Investigation: strength of draw and close games — not adopted

Does a run of tough opponents make a team less likely to win a close game, or an easy run more likely? Tested on 1,697 home-and-away games from 2017–2026 in which both teams had already played at least three that season; 461 were close (12 points or less). "Expected" is the close-game win rate implied by the consensus margin, and draws count as half a win.

| Last three opponents | Close games won | Expected |
|---|---|---|
| None in the top 6 | 47.9% of 261 | 49.9% |
| Two in the top 6 | 46.6% of 208 | 49.6% |
| None in the bottom 6 | 55.9% of 230 | 51.5% |
| Two in the bottom 6 | 48.8% of 202 | 49.5% |

- **Close games:** every gap is within luck (about ±6 to 7 points), though a small effect could be hidden. Close-game records don't carry over to the next season (correlation 0.04). The consensus favourite won 266 of the 444 that weren't drawn (60%).
- **Whole season:** for equally strong teams, the hardest draw costs roughly 6 percentage points of win rate compared with the easiest, or a bit over one win.
- **Metrics tried:** ten, from opponents' Elo (last 3, last 5, season), opponents' ladder positions, top-6 and bottom-6 counts, expected margins, how close recent games were, and close-game record. None had a clear effect on close games. The strongest signal over all games (t = 2.3) ran the other way, with teams doing slightly better than expected after facing top-6 sides; with ten tried, that could easily be chance.
- **Tipping (walk-forward, 2020–2026):** none reduced MAE. The best got 842 of 1,184 correct, against the consensus's 856.
- **Pressure data (not tested):** [Wheelo Ratings](https://www.wheeloratings.com/afl_match_stats.html) lists pressure acts per player per match, with a CSV download. Its match pages go back to 2012, but pressure was only checked for the 2026 Grand Final. No reuse terms were seen, so ask the owner first. The official pressure rating is Champion Data's, which is commercial.

**Decision:** no draw-strength engine or adjustment. awful's engines already seem to cover it.

## Future investigation: follow short-priced favourites (once 2027 is well under way)

- **Idea:** when the bookmakers' favourite is at or under a short price (try $1.25–$1.40), tip the favourite whatever the consensus says, perhaps only when the consensus vote is split.
- **Why wait:** the 2017–2026 test used closing odds, which know the final teams, and weights chosen with hindsight. The honest test needs the odds awful actually had at the time it tipped.
- **When:** after about half the 2027 season (roughly round 12), with `awful update-odds` run each round so `odds.db` holds the mid-week snapshots.
- **How to judge it:** score the rule on 2027's live snapshots, against the consensus alone, at a few price cut-offs. Adopt it only if it gains clearly more than a handful of games and holds at more than one cut-off.

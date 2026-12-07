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

The web app is future work (SPEC F1) and not part of this plan.

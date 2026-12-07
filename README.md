# awful

A small app for predicting Australian Football League (AFL) game results.

awful downloads men's AFL fixtures and results from the [Squiggle API](https://api.squiggle.com.au/), keeps them in a local SQLite database, and shows you the round that matters right now, in the terminal. Pluggable prediction engines tip the winner and margin of every game, and awful combines them into a consensus tip. Two engines are built in: **Ladder** and **Home Ground**.

> **Status:** early development. Data, ladder, round views and the first prediction engine work today; engine scoring is next. A web app is planned for later. See [What's coming](#whats-coming).

## Contents

- [Requirements](#requirements)
- [Install](#install)
- [Usage](#usage)
  - [See the current round](#see-the-current-round)
  - [Look up any round](#look-up-any-round)
  - [Weight the consensus](#weight-the-consensus)
  - [Update the data](#update-the-data)
  - [Use a different database](#use-a-different-database)
  - [Identify yourself to Squiggle](#identify-yourself-to-squiggle)
- [How it works](#how-it-works)
- [What's coming](#whats-coming)
- [Development](#development)
- [Documentation](#documentation)
- [Credits](#credits)
- [License](#license)

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- A network connection for the first run (afterwards awful works offline)

## Install

```sh
git clone https://github.com/mrda/awful.git
cd awful
uv sync
```

`uv sync` creates a virtualenv in `.venv` and installs awful and its dependencies there. Nothing is installed system-wide.

Run awful through uv:

```sh
uv run awful
```

Or activate the virtualenv to use plain `awful`:

```sh
source .venv/bin/activate
awful
```

The examples below use plain `awful`.

## Usage

```
$ awful --help

 Usage: awful [OPTIONS] COMMAND [ARGS]...

 Predict Australian Football League (AFL) game results.

╭─ Options ────────────────────────────────────────────────────────────────────╮
│ --db             <file>  Database file to use.                               │
│                          [default: (~/.local/share/awful/awful.db)]          │
│ --version        <bool>  Show the version and exit.                          │
│ --help           <bool>  Show this message and exit.                         │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Commands ───────────────────────────────────────────────────────────────────╮
│ update     Fetch new fixture and results data.                               │
│ round      Show a round and its predictions.                                 │
│ engines    Show each prediction engine's historical results.                 │
│ consensus  Show or change how much each engine counts towards the consensus. │
╰──────────────────────────────────────────────────────────────────────────────╯
```

### See the current round

Run `awful` with no arguments to see the round that matters right now:

- **During the season:** the current round, i.e. the earliest home-and-away round with games still to play.
- **In the off-season:** next season's first round (the Opening Round if there is one), once the fixture is published.

```
$ awful
2027 · Round 1  next season

                                                           Consensus
Wed 17 Mar
7:30pm AEDT             Sydney     v     Geelong           SYD by 5     100%  S.C.G.
  Ladder                                                     SYD by 3
  Home Ground                                                SYD by 8

Thu 18 Mar
5:10pm AWST          Fremantle     v     Western Bulldogs  FRE by 7     100%  Perth Stadium
  Ladder                                                     FRE by 7
  Home Ground                                                FRE by 8

Fri 19 Mar
7:50pm AEDT           Hawthorn     v     Brisbane Lions    BRI by 1      60%  M.C.G.
  Ladder                                                     BRI by 1
  Home Ground                                                HAW by 8

Sat 20 Mar
12:35pm AEDT          Richmond     v     Carlton           CAR by 7      60%  M.C.G.
  Ladder                                                     CAR by 7
  Home Ground                                                RIC by 8

3:45pm ACDT           Adelaide     v     GWS Giants        ADE by 7     100%  Adelaide Oval
  Ladder                                                     ADE by 6
  Home Ground                                                ADE by 8

7:40pm AEDT           St Kilda     v     Collingwood       COL by 4     100%  M.C.G.
  Ladder                                                     COL by 2
  Home Ground                                                COL by 8

Sun 21 Mar
1:10pm AEDT    North Melbourne     v     Port Adelaide     NOR by 4     100%  Docklands
  Ladder                                                     NOR by 1
  Home Ground                                                NOR by 8

3:15pm AEDT          Melbourne     v     Essendon          MEL by 10    100%  M.C.G.
  Ladder                                                     MEL by 11
  Home Ground                                                MEL by 8

3:10pm AWST         West Coast     v     Gold Coast        GCS by 3      60%  Perth Stadium
  Ladder                                                     GCS by 3
  Home Ground                                                WCE by 8
```

Each game's line shows the **consensus**: the team backed by the greater share of engine weight, with the weighted average margin of the engines backing it, and (when there's more than one engine) the share of weight behind it, such as `60%`. Beneath each game, one indented line per engine shows that engine's own tip and margin. See [Weight the consensus](#weight-the-consensus) to change how much each engine counts.

Start times are shown in the local time at each ground, so a Perth game reads AWST and an Adelaide game ACDT. Games are listed in the order they actually start.

On the very first run, awful downloads about 11 seasons of data, which takes around 10 seconds. After that, plain `awful` checks Squiggle for new data at most once an hour.

### Look up any round

`awful round [YEAR] ROUND` shows a single round. Round 0 is the Opening Round.

```sh
awful round 6          # round 6 of the season awful is currently showing
awful round 2021 6     # round 6 of 2021
awful round 2026 0     # the 2026 Opening Round
```

Played games show the final score, the winner in bold, the result, and whether the consensus and each engine's tip were right (✓) or wrong (✗). A draw counts as a correct tip for everyone, as in standard tipping competitions:

```
$ awful round 2021 6
2021 · Round 6

                                                                    Consensus
Fri 23 Apr
7:50pm AEST       GWS Giants  65–104   Western Bulldogs  WBD by 39  WBD by 22 ✓     60%  Manuka Oval
  Ladder                                                              WBD by 22 ✓
  Home Ground                                                         GWS by 1 ✗

Sat 24 Apr
1:45pm AEST          Geelong  136–39   West Coast        GEE by 97  WCE by 4 ✗      60%  Kardinia Park
  Ladder                                                              WCE by 4 ✗
  Home Ground                                                         GEE by 8 ✓

1:45pm AEST       Gold Coast  100–60   Sydney            GCS by 40  SYD by 24 ✗     60%  Carrara
  Ladder                                                              SYD by 24 ✗
  Home Ground                                                         GCS by 8 ✓

4:35pm AEST          Carlton  85–103   Brisbane Lions    BRI by 18  BRI by 2 ✓      60%  Docklands
  Ladder                                                              BRI by 2 ✓
  Home Ground                                                         CAR by 8 ✗

7:25pm AEST        Melbourne   82–48   Richmond          MEL by 34  MEL by 5 ✓     100%  M.C.G.
  Ladder                                                              MEL by 6 ✓
  Home Ground                                                         MEL by 4 ✓

6:15pm AWST        Fremantle   99–48   North Melbourne   FRE by 51  FRE by 14 ✓    100%  Perth Stadium
  Ladder                                                              FRE by 18 ✓
  Home Ground                                                         FRE by 8 ✓

Sun 25 Apr
12:30pm AEST        Hawthorn  102–99   Adelaide          HAW by 3   ADE by 20 ✗     60%  York Park
  Ladder                                                              ADE by 20 ✗
  Home Ground                                                         HAW by 1 ✓

3:20pm AEST      Collingwood  85–109   Essendon          ESS by 24  ESS by 4 ✓      60%  M.C.G.
  Ladder                                                              ESS by 4 ✓
  Home Ground                                                         COL by 8 ✗

6:10pm ACST    Port Adelaide   93–39   St Kilda          POR by 54  POR by 14 ✓    100%  Adelaide Oval
  Ladder                                                              POR by 18 ✓
  Home Ground                                                         POR by 8 ✓
```

Drawn games show `Draw` in the result column.

The layout adapts to your terminal. On narrower terminals the venue is dropped, then team names are abbreviated, then the result column goes (the score and ✓/✗ still tell the story), so tips are never cut off:

```
$ awful round 2021 6        # in a 60-column terminal
2021 · Round 6

                                  Consensus
Fri 23 Apr
7:50pm AEST    GWS  65–104   WBD  WBD by 22 ✓     60%
  Ladder                            WBD by 22 ✓
  Home Ground                       GWS by 1 ✗

Sat 24 Apr
1:45pm AEST    GEE  136–39   WCE  WCE by 4 ✗      60%
  Ladder                            WCE by 4 ✗
  Home Ground                       GEE by 8 ✓
...
```

awful keeps the last 10 completed seasons. Asking for anything older says so:

```
$ awful round 1990 1
✗ No 1990 round 1 in the local data.
  awful keeps the last 10 completed seasons; stored: 2017–2027.
```

### Weight the consensus

Each engine has a **consensus weight**: the percentage of the decision it accounts for. The defaults are Ladder 60% and Home Ground 40%. `awful consensus` shows the current weights:

```
$ awful consensus
Consensus weights

Engine       Weight
Ladder          60%  ━━━━━━━━━━━━────────  default
Home Ground     40%  ━━━━━━━━────────────  default

Change with  awful consensus set "Ladder=60" "Home Ground=40"
Reset with   awful consensus reset
```

Change them with `awful consensus set ENGINE=PERCENT...`. Engine names aren't case-sensitive; quote names with spaces. Your weights are saved in the database and used for every consensus from then on:

```sh
awful consensus set "Ladder=70" "Home Ground=30"
```

Engines you leave out are scaled so the total stays 100%:

```
$ awful consensus set Ladder=75
✓ Consensus weights saved
  Adjusted Home Ground to 25% so the total is 100%.
```

Setting every engine explicitly to something other than 100% in total is rejected. `awful consensus reset` restores the defaults.

### Update the data

`awful update` always checks Squiggle for new results and fixture changes, regardless of when it last checked:

```
$ awful update
✓ Up to date · 2027 · 218 games
```

The message lists the seasons that were refreshed. Completed seasons are never downloaded again, so a routine update only fetches the current and next season.

If Squiggle can't be reached, awful keeps working from its local data and tells you how fresh that data is:

```
$ awful update
⚠ Stale data — couldn't reach Squiggle; last updated 8 Dec 2026, 8:43am.
```

If there's no local data yet, for example on a first run without a connection, awful says so and exits:

```
$ awful
✗ Couldn't download AFL data.
  Could not reach Squiggle: <reason>
  Check your connection, then run awful update.
```

### Use a different database

By default the database lives at `~/.local/share/awful/awful.db` (or under `$XDG_DATA_HOME` if you set it). Use `--db` to choose another file. It goes before the command:

```sh
awful --db ~/footy/awful.db
awful --db ~/footy/awful.db round 2024 10
awful --db /tmp/scratch.db update
```

### Identify yourself to Squiggle

awful identifies itself to Squiggle with the User-Agent `awful/<version>`. Squiggle asks API users to include contact details so they can get in touch if something goes wrong. To add yours, set `AWFUL_CONTACT`:

```sh
export AWFUL_CONTACT="you@example.com"
awful update    # sends "awful/0.1.0 (you@example.com)"
```

awful never sends contact details unless you set this variable.

## How it works

- **Data:** fixtures and results for the last 10 completed seasons, plus the current season and next season's fixture, are stored in SQLite. Each season is saved as soon as it downloads, so an interrupted first run resumes where it stopped.
- **Grounds:** Squiggle has used several names for some grounds over the years (Marvel Stadium and Docklands, for example). awful merges them so records at a ground aren't split.
- **Ladder:** computed from stored results for any season and round (4 points for a win, 2 for a draw, ties broken by percentage). It is tested against Squiggle's official standings.
- **Queries:** ladder positions, head-to-head records, records at a ground and current streaks are available to the prediction engines.
- **Prediction engines:** each engine is a named plugin that answers one question: for these two teams at this ground, who wins? Engines only see results from before the game they're tipping, so past rounds show honest tips.
- **Ladder engine:** tips the team higher on the ladder going into the round. For the Opening Round and Round 1 it uses last season's final ladder; a team with no previous ladder position (such as a new club) ranks last, and ties go to the home team. Its predicted margin is 2 points per ladder position between the teams (1 point per position in the first two rounds, when last season's ladder is a weaker guide), fitted to 2018–2026 results.
- **Home Ground engine:** tips the team playing at its home ground, by 8 points, which is the average home-ground advantage in 2017–2026. The MCG is home to Collingwood, Richmond, Melbourne and Hawthorn; Docklands to St Kilda, the Western Bulldogs, North Melbourne, Essendon and Carlton; other clubs have their own grounds (the SCG for Sydney, for example). Secondary grounds such as Marrara, Manuka, Traeger Park, Bellerive, Eureka and York Park don't count. If the ground is home to both teams (Collingwood v Richmond at the MCG), it tips the listed home team by half that. If it's home to neither (Adelaide v Melbourne in Darwin), it tips the listed home team by 1 point.

## What's coming

The CLI is being built in milestones (see [PLAN.md](PLAN.md)):

| Milestone | Status |
|---|---|
| 1. Project scaffold | Done |
| 2. Squiggle client | Done |
| 3. Local database and sync | Done |
| 4. Ladder and tipping queries | Done |
| 5. Current round and round view | Done |
| 6. Prediction framework and Ladder engine | Done |
| 7. Engine evaluation (`awful engines`) | Next |
| 8. CLI polish | Planned |

Until milestone 7, `awful engines` prints a placeholder. Later ideas, including the web app, are listed under Future Work in [SPEC.md](SPEC.md).

## Development

All development happens in the project virtualenv:

```sh
uv sync                    # install awful plus dev tools (pytest, ruff)
uv run pytest              # run the test suite
uv run ruff check          # lint
uv run ruff format         # format
```

The tests never use the network. They run against saved Squiggle responses in `tests/fixtures/squiggle/`. To refresh those (this makes live requests to Squiggle):

```sh
uv run python scripts/capture_fixtures.py 2026 2027
```

Project layout:

```
src/awful/
  cli.py        commands: awful, update, round, engines
  squiggle.py   Squiggle API client
  db.py         SQLite schema, migrations and storage
  sync.py       initial load and incremental updates
  ladder.py     ladder at any round
  queries.py    head-to-head, ground records, streaks, ladder positions
  rounds.py     which round to show
  engines/      prediction framework (base.py) and engines (ladder.py, home_ground.py)
  venues.py     canonical ground names, time zones and clubs' home grounds
  render.py     terminal views
```

## Documentation

- [SPEC.md](SPEC.md): what awful does (requirements, scope and future work).
- [PLAN.md](PLAN.md): how the CLI is being built.
- [CLAUDE.md](CLAUDE.md): project guidelines.
- [PROMPTS.md](PROMPTS.md): the prompts used to develop the project.

## Credits

Fixture and results data comes from [Squiggle](https://squiggle.com.au/), which generously provides a free API for AFL data.

## License

Copyright (C) 2026 Michael Davies

awful is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 2 of the License, or (at your option) any later version. See [LICENSE](LICENSE) for the full text.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

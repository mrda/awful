# awful

A small app for predicting Australian Football League (AFL) game results.

awful downloads men's AFL fixtures and results from the [Squiggle API](https://api.squiggle.com.au/), keeps them in a local SQLite database, and shows you the round that matters right now, in the terminal. Pluggable prediction engines tip the winner and margin of every game, and awful combines them into a consensus tip. Ten engines are built in: **Margin Rating**, **Elo**, **Percentage**, **Form**, **Ladder**, **Home Ground**, **Travel**, **Streak**, **Head to Head** and **Break**. Replayed over 2017–2026, the consensus tips 70.1% of games correctly, better than any single engine. Two more, **Ground Advantage** (each team's winning percentage at the ground) and **Scoring Shots** (Margin Rating learning from shots at goal as well as points), are shown and scored but carry no weight in the consensus yet.

> **Status:** the CLI is complete: data, round views, the premiership table, ten prediction engines, a weighted consensus and engine scoring all work today. There's also a local web page (`awful serve`) and a static copy of it for hosting (`awful static`), live at https://awful.michaeldavies.org/. Further tipping ideas and a PyPI release are planned. See [What's coming](#whats-coming).

> **Contributing:** bug reports, ideas and pull requests are welcome. Report issues on [GitHub](https://github.com/mrda/awful/issues), and read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## News

**December 2026 — version 0.99.0:** we're so close to a 1.0.0 release! Everything _seems_ to be working correctly, but the one thing we can't foresee is how awful will behave during the season. So while we'll still make small changes, the remaining major milestone is to make sure it behaves as expected once games are being played. Once the 2027 season is under way and there are no major problems, we'll cut a 1.0.0 release and publish to PyPI too.

## Contents

- [News](#news)
- [Requirements](#requirements)
- [Install](#install)
- [Usage](#usage)
  - [See the current round](#see-the-current-round)
  - [Look up any round](#look-up-any-round)
  - [Open the web page](#open-the-web-page)
  - [Build a static site](#build-a-static-site)
  - [See the premiership table](#see-the-premiership-table)
  - [Pick your streak games](#pick-your-streak-games)
  - [Run the Gauntlet](#run-the-gauntlet)
  - [Follow one team's season](#follow-one-teams-season)
  - [Put tipping reminders in your calendar](#put-tipping-reminders-in-your-calendar)
  - [Share tips on social media](#share-tips-on-social-media)
  - [See awful's tipping record](#see-awfuls-tipping-record)
  - [See how the engines have done](#see-how-the-engines-have-done)
  - [Find out how an engine works](#find-out-how-an-engine-works)
  - [Weight the consensus](#weight-the-consensus)
  - [Retune the consensus](#retune-the-consensus)
  - [See what home grounds are worth](#see-what-home-grounds-are-worth)
  - [Update the data](#update-the-data)
  - [Add betting odds to your own copy](#add-betting-odds-to-your-own-copy)
  - [Use a different database](#use-a-different-database)
  - [Give awful your email address](#give-awful-your-email-address)
- [How it works](#how-it-works)
- [What's coming](#whats-coming)
- [Development](#development)
- [Contributing](#contributing)
- [Documentation](#documentation)
- [Credits](#credits)
- [License](#license)

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- A network connection for `awful update` (everything else works offline)

## Install

```sh
git clone https://github.com/mrda/awful.git
cd awful
uv sync
```

`uv sync` creates a virtualenv in `.venv` and installs awful and its dependencies there. Nothing is installed system-wide.

Install the bundled database so awful has data straight away, without downloading ten seasons from Squiggle:

```sh
./setup.sh
```

This copies `data/awful.db` to `~/.local/share/awful/awful.db` (or under `$XDG_DATA_HOME`). If you already have a database with games or saved consensus weights in it, it's left alone; `./setup.sh --force` replaces it, along with any consensus weights you've saved. Run `awful update` to bring it up to date.

Run awful through uv:

```sh
uv run awful
```

Or activate the virtualenv to use plain `awful`:

```sh
source .venv/bin/activate
awful
```

The examples below use plain `awful`. Every command takes `-h` (or `--help`) to show its options, for example `awful ladder -h`.

## Usage

```
$ awful --help
                                                                                
 Usage: awful [OPTIONS] COMMAND [ARGS]...                                       
                                                                                
 Predict Australian Football League (AFL) game results.                         
                                                                                
╭─ Options ────────────────────────────────────────────────────────────────────╮
│ --db               FILE  Database file to use (default:                      │
│                          ~/.local/share/awful/awful.db).                     │
│ --version  -v            Show the version and exit.                          │
│ --help     -h            Show this message and exit.                         │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Commands ───────────────────────────────────────────────────────────────────╮
│ update       Fetch new fixture and results data.                             │
│ update-odds  Fetch betting odds for the Tipping Odds engine.                 │
│ round        Show a round and its predictions.                               │
│ streak       Show a round's safest games, for streak tipping.                │
│ gauntlet     Show the team to pick in a round of a Gauntlet, and the plan    │
│              ahead.                                                          │
│ ladder       Show the premiership ladder for a season.                       │
│ results      Show how often awful tipped the winner, season by season.       │
│ retune       Search for the consensus weights that tip the most games right. │
│ team         Show one team's season, round by round.                         │
│ calendar     Make a calendar file of tipping reminders, to import into       │
│              Google Calendar.                                                │
│ grounds      Show what each club's home grounds are worth, as awful measures │
│              them now.                                                       │
│ serve        Serve the web front end on this machine (read-only; never       │
│              downloads data).                                                │
│ static       Build a static copy of the web app for hosting (read-only;      │
│              never downloads data).                                          │
│ engines      Show how each prediction engine would have tipped past seasons. │
│ consensus    Show or change how much each engine counts towards the          │
│              consensus.                                                      │
│ social       Share awful's tips on social media.                             │
╰──────────────────────────────────────────────────────────────────────────────╯
```

### See the current round

Run `awful` with no arguments to see the round that matters right now:

- **During the season:** the current round, i.e. the earliest home-and-away round with games still to play.
- **In the off-season:** next season's first round (the Opening Round if there is one), once the fixture is published; until then, how the engines have done (see [`awful engines`](#see-how-the-engines-have-done)).

```
$ awful
2027 · Round 1   9 games · Wed 17 – Sun 21 Mar · next season

                                                             Consensus        
Wed 17 Mar                                                                    
7:30pm AEDT               Sydney     v     Geelong           SYD by 10     89%
  Margin Rating                                                SYD by 13      
  Elo                                                          SYD by 10      
  Home Ground                                                  SYD by 8       
  Streak                                                       SYD by 1       
  Head to Head                                                 GEE by 13      
  Travel                                                       SYD by 11      
  Break                                                        –              
  Percentage                                                   SYD by 10      
  Form                                                         SYD by 4       
  Ladder                                                       SYD by 3       
                                                                              
Thu 18 Mar                                                                    
5:10pm AWST            Fremantle     v     Western Bulldogs  FRE by 22     93%
  Margin Rating                                                FRE by 20      
  Elo                                                          FRE by 25      
  Home Ground                                                  FRE by 8       
  Streak                                                       FRE by 1       
  Head to Head                                                 FRE by 6       
  Travel                                                       FRE by 10      
  Break                                                        –              
  Percentage                                                   FRE by 31      
  Form                                                         WBD by 1       
  Ladder                                                       FRE by 6       
                                                                              
Fri 19 Mar                                                                    
7:50pm AEDT             Hawthorn     v     Brisbane Lions    HAW by 7      78%
  Margin Rating                                                HAW by 11      
  Elo                                                          HAW by 8       
  Home Ground                                                  HAW by 8       
  Streak                                                       HAW by 1       
  Head to Head                                                 BRI by 13      
  Travel                                                       HAW by 8       
  Break                                                        –              
  Percentage                                                   BRI by 1       
  Form                                                         HAW by 7       
  Ladder                                                       BRI by 1       
                                                                              
Sat 20 Mar                                                                    
12:35pm AEDT            Richmond     v     Carlton           CAR by 21     76%
  Margin Rating                                                CAR by 14      
  Elo                                                          CAR by 27      
  Home Ground                                                  RIC by 8       
  Streak                                                       RIC by 1       
  Head to Head                                                 CAR by 3       
  Travel                                                       –              
  Break                                                        –              
  Percentage                                                   CAR by 29      
  Form                                                         CAR by 34      
  Ladder                                                       CAR by 6       
                                                                              
3:45pm ACDT             Adelaide     v     GWS Giants        ADE by 20    100%
  Margin Rating                                                ADE by 17      
  Elo                                                          ADE by 21      
  Home Ground                                                  ADE by 8       
  Streak                                                       ADE by 1       
  Head to Head                                                 ADE by 15      
  Travel                                                       ADE by 8       
  Break                                                        –              
  Percentage                                                   ADE by 14      
  Form                                                         ADE by 6       
  Ladder                                                       ADE by 5       
                                                                              
7:40pm AEDT             St Kilda     v     Collingwood       COL by 10     72%
  Margin Rating                                                COL by 8       
  Elo                                                          COL by 13      
  Home Ground                                                  COL by 8       
  Streak                                                       STK by 1       
  Head to Head                                                 COL by 7       
  Travel                                                       –              
  Break                                                        –              
  Percentage                                                   STK by 1       
  Form                                                         STK by 5       
  Ladder                                                       COL by 2       
                                                                              
Sun 21 Mar                                                                    
1:10pm AEDT      North Melbourne     v     Port Adelaide     NOR by 12     89%
  Margin Rating                                                NOR by 11      
  Elo                                                          NOR by 17      
  Home Ground                                                  NOR by 8       
  Streak                                                       NOR by 1       
  Head to Head                                                 POR by 3       
  Travel                                                       NOR by 8       
  Break                                                        –              
  Percentage                                                   NOR by 1       
  Form                                                         NOR by 10      
  Ladder                                                       NOR by 1       
                                                                              
3:15pm AEDT            Melbourne     v     Essendon          MEL by 29     88%
  Margin Rating                                                MEL by 24      
  Elo                                                          MEL by 36      
  Home Ground                                                  MEL by 8       
  Streak                                                       MEL by 1       
  Head to Head                                                 ESS by 1       
  Travel                                                       –              
  Break                                                        –              
  Percentage                                                   MEL by 33      
  Form                                                         MEL by 43      
  Ladder                                                       MEL by 10      
                                                                              
3:10pm AWST           West Coast     v     Gold Coast        GCS by 11     68%
  Margin Rating                                                GCS by 5       
  Elo                                                          GCS by 9       
  Home Ground                                                  WCE by 8       
  Streak                                                       WCE by 1       
  Head to Head                                                 GCS by 25      
  Travel                                                       WCE by 8       
  Break                                                        –              
  Percentage                                                   GCS by 19      
  Form                                                         GCS by 12      
  Ladder                                                       GCS by 3       

Data last updated 2 days ago (20 Dec 2026) · run awful update to refresh.
```

Each game's line shows the **consensus**: the team backed by the greater share of engine weight, its predicted margin, and (when there's more than one engine) the share of weight behind it, such as `70%`. The margin blends every engine's margin by weight, scaled to match past results; it never changes who is tipped, and if the engines' margins lean the other way it shows the tip by 1 point. Beneath each game, one indented line per engine, heaviest consensus weight first, shows that engine's own tip and margin, or `–` if the engine has no view on that game. See [Weight the consensus](#weight-the-consensus) to change how much each engine counts.

Start times are shown in the local time at each ground, so a Perth game reads AWST and an Adelaide game ACDT. Games are listed in the order they actually start.

Plain `awful` never contacts Squiggle: it shows what's stored, and its last line says when the data was last updated (or, if the first download was interrupted, that some seasons are missing). Run `awful update` to fetch new results and fixture changes; without `./setup.sh`, the first `awful update` downloads about 11 seasons, which takes around 10 seconds.

### Look up any round

`awful round [YEAR] ROUND` shows a single round. Round 0 is the Opening Round.

```sh
awful round 6          # round 6 of the season awful is currently showing
awful round 2021 6     # round 6 of 2021
awful round 2026 0     # the 2026 Opening Round
```

Played games show the final score the standard way, goals.behinds (points), e.g. `9.11 (65)`, with the winner in bold, the result, and whether the consensus and each engine's tip were right (✓) or wrong (✗). A draw counts as a correct tip for everyone, as in standard tipping competitions:

```
$ awful round 2021 6        # in a 120-column terminal
2021 · Round 6   9 games · Fri 23 – Sun 25 Apr · all played

                                                                                             Consensus          
Fri 23 Apr                                                                                                      
7:50pm AEST            GWS Giants    9.11 (65)  –  15.14 (104)  Western Bulldogs  WBD by 39  WBD by 23 ✓     82%
  Margin Rating                                                                                WBD by 13 ✓      
  Home Ground                                                                                  GWS by 1 ✗       
  Form                                                                                         WBD by 30 ✓      
  Elo                                                                                          WBD by 14 ✓      
  Break                                                                                        –                
  Head to Head                                                                                 WBD by 1 ✓       
  Streak                                                                                       WBD by 8 ✓       
  Ground Advantage                                                                             WBD by 3 ✓       
  Scoring Shots                                                                                WBD by 19 ✓      
  Percentage                                                                                   WBD by 30 ✓      
  Ladder                                                                                       WBD by 28 ✓      
  Travel                                                                                       –                
                                                                                                                
Sat 24 Apr                                                                                                      
1:45pm AEST               Geelong  21.10 (136)  –  5.9 (39)     West Coast        GEE by 97  GEE by 13 ✓     83%
  Margin Rating                                                                                GEE by 13 ✓      
  Home Ground                                                                                  GEE by 8 ✓       
  Form                                                                                         GEE by 1 ✓       
  Elo                                                                                          GEE by 16 ✓      
  Break                                                                                        WCE by 1 ✗       
  Head to Head                                                                                 WCE by 1 ✗       
  Streak                                                                                       GEE by 1 ✓       
  Ground Advantage                                                                             GEE by 23 ✓      
  Scoring Shots                                                                                GEE by 14 ✓      
  Percentage                                                                                   GEE by 2 ✓       
  Ladder                                                                                       WCE by 5 ✗       
  Travel                                                                                       GEE by 11 ✓      
                                                                                                                
1:45pm AEST            Gold Coast  15.10 (100)  –  9.6 (60)     Sydney            GCS by 40  SYD by 6 ✗      67%
  Margin Rating                                                                                SYD by 1 ✗       
  Home Ground                                                                                  GCS by 8 ✓       
  Form                                                                                         SYD by 14 ✗      
  Elo                                                                                          SYD by 5 ✗       
  Break                                                                                        –                
  Head to Head                                                                                 GCS by 3 ✓       
  Streak                                                                                       SYD by 6 ✗       
  Ground Advantage                                                                             GCS by 4 ✓       
  Scoring Shots                                                                                SYD by 2 ✗       
  Percentage                                                                                   SYD by 10 ✗      
  Ladder                                                                                       SYD by 30 ✗      
  Travel                                                                                       GCS by 8 ✓       
                                                                                                                
4:35pm AEST               Carlton   12.13 (85)  –  15.13 (103)  Brisbane Lions    BRI by 18  CAR by 1 ✗      61%
  Margin Rating                                                                                CAR by 7 ✗       
  Home Ground                                                                                  CAR by 8 ✗       
  Form                                                                                         BRI by 8 ✓       
  Elo                                                                                          CAR by 6 ✗       
  Break                                                                                        –                
  Head to Head                                                                                 BRI by 8 ✓       
  Streak                                                                                       BRI by 6 ✓       
  Ground Advantage                                                                             BRI by 11 ✓      
  Scoring Shots                                                                                CAR by 7 ✗       
  Percentage                                                                                   BRI by 14 ✓      
  Ladder                                                                                       BRI by 2 ✓       
  Travel                                                                                       CAR by 15 ✗      
                                                                                                                
7:25pm AEST             Melbourne   12.10 (82)  –  6.12 (48)    Richmond          MEL by 34  RIC by 6 ✗      70%
  Margin Rating                                                                                RIC by 3 ✗       
  Home Ground                                                                                  MEL by 4 ✓       
  Form                                                                                         RIC by 5 ✗       
  Elo                                                                                          RIC by 9 ✗       
  Break                                                                                        RIC by 1 ✗       
  Head to Head                                                                                 RIC by 16 ✗      
  Streak                                                                                       MEL by 11 ✓      
  Ground Advantage                                                                             RIC by 18 ✗      
  Scoring Shots                                                                                MEL by 1 ✓       
  Percentage                                                                                   RIC by 3 ✗       
  Ladder                                                                                       MEL by 8 ✓       
  Travel                                                                                       –                
                                                                                                                
6:15pm AWST             Fremantle   14.15 (99)  –  6.12 (48)    North Melbourne   FRE by 51  FRE by 42 ✓    100%
  Margin Rating                                                                                FRE by 32 ✓      
  Home Ground                                                                                  FRE by 8 ✓       
  Form                                                                                         FRE by 36 ✓      
  Elo                                                                                          FRE by 35 ✓      
  Break                                                                                        –                
  Head to Head                                                                                 FRE by 25 ✓      
  Streak                                                                                       FRE by 20 ✓      
  Ground Advantage                                                                             FRE by 8 ✓       
  Scoring Shots                                                                                FRE by 43 ✓      
  Percentage                                                                                   FRE by 28 ✓      
  Ladder                                                                                       FRE by 22 ✓      
  Travel                                                                                       FRE by 8 ✓       
                                                                                                                
Sun 25 Apr                                                                                                      
12:30pm AEST             Hawthorn  15.12 (102)  –  16.3 (99)    Adelaide          HAW by 3   HAW by 1 ✓      65%
  Margin Rating                                                                                HAW by 4 ✓       
  Home Ground                                                                                  HAW by 1 ✓       
  Form                                                                                         ADE by 7 ✗       
  Elo                                                                                          HAW by 5 ✓       
  Break                                                                                        –                
  Head to Head                                                                                 ADE by 3 ✗       
  Streak                                                                                       ADE by 8 ✗       
  Ground Advantage                                                                             HAW by 5 ✓       
  Scoring Shots                                                                                HAW by 3 ✓       
  Percentage                                                                                   ADE by 1 ✗       
  Ladder                                                                                       ADE by 25 ✗      
  Travel                                                                                       –                
                                                                                                                
3:20pm AEST           Collingwood    13.7 (85)  –  16.13 (109)  Essendon          ESS by 24  COL by 10 ✗     92%
  Margin Rating                                                                                COL by 8 ✗       
  Home Ground                                                                                  COL by 8 ✗       
  Form                                                                                         COL by 9 ✗       
  Elo                                                                                          COL by 8 ✗       
  Break                                                                                        COL by 1 ✗       
  Head to Head                                                                                 COL by 1 ✗       
  Streak                                                                                       ESS by 3 ✓       
  Ground Advantage                                                                             COL by 4 ✗       
  Scoring Shots                                                                                COL by 12 ✗      
  Percentage                                                                                   COL by 10 ✗      
  Ladder                                                                                       ESS by 5 ✓       
  Travel                                                                                       –                
                                                                                                                
6:10pm ACST         Port Adelaide    14.9 (93)  –  5.9 (39)     St Kilda          POR by 54  POR by 32 ✓     86%
  Margin Rating                                                                                POR by 29 ✓      
  Home Ground                                                                                  POR by 8 ✓       
  Form                                                                                         POR by 23 ✓      
  Elo                                                                                          POR by 30 ✓      
  Break                                                                                        STK by 1 ✗       
  Head to Head                                                                                 STK by 1 ✗       
  Streak                                                                                       POR by 8 ✓       
  Ground Advantage                                                                             POR by 11 ✓      
  Scoring Shots                                                                                POR by 32 ✓      
  Percentage                                                                                   POR by 29 ✓      
  Ladder                                                                                       POR by 22 ✓      
  Travel                                                                                       POR by 8 ✓       

Tips this round   Consensus 5/9   Margin Rating 5/9   Home Ground 6/9   Form 5/9   Elo 5/9   Break 0/4
Head to Head 4/9   Streak 7/9   Ground Advantage 7/9   Scoring Shots 6/9   Percentage 5/9   Ladder 6/9   Travel 4/5
```

The header sums up the round: how many games, when they're played and how many are done. Once games are played, the last line tallies how many each engine, and the consensus, tipped correctly, with the best highlighted. A game in progress shows its live score and `live` in place of a result.

Drawn games show `Draw` in the result column.

The layout adapts to your terminal. On narrower terminals the venue is dropped, then team names are abbreviated, then scores drop their goals and behinds (`65–104`), then the result column goes (the score and ✓/✗ still tell the story), so tips are never cut off:

```
$ awful round 2021 6        # in a 60-column terminal
2021 · Round 6   9 games · Fri 23 – Sun 25 Apr · all played

                                       Consensus          
Fri 23 Apr                                                
7:50pm AEST         GWS  65–104   WBD  WBD by 23 ✓     82%
  Margin Rating                          WBD by 13 ✓      
  Home Ground                            GWS by 1 ✗       
  Form                                   WBD by 30 ✓      
  Elo                                    WBD by 14 ✓      
  Break                                  –                
  Head to Head                           WBD by 1 ✓       
  Streak                                 WBD by 8 ✓       
  Ground Advantage                       WBD by 3 ✓       
  Scoring Shots                          WBD by 19 ✓      
  Percentage                             WBD by 30 ✓      
  Ladder                                 WBD by 28 ✓      
  Travel                                 –                
                                                          
Sat 24 Apr                                                
1:45pm AEST         GEE  136–39   WCE  GEE by 13 ✓     83%
  Margin Rating                          GEE by 13 ✓      
  Home Ground                            GEE by 8 ✓       
  Form                                   GEE by 1 ✓       
  Elo                                    GEE by 16 ✓      
  Break                                  WCE by 1 ✗       
  Head to Head                           WCE by 1 ✗       
  Streak                                 GEE by 1 ✓       
  Ground Advantage                       GEE by 23 ✓      
  Scoring Shots                          GEE by 14 ✓      
  Percentage                             GEE by 2 ✓       
  Ladder                                 WCE by 5 ✗       
  Travel                                 GEE by 11 ✓      
                                                          
1:45pm AEST         GCS  100–60   SYD  SYD by 6 ✗      67%
  Margin Rating                          SYD by 1 ✗       
  Home Ground                            GCS by 8 ✓       
  Form                                   SYD by 14 ✗      
  Elo                                    SYD by 5 ✗       
  Break                                  –                
  Head to Head                           GCS by 3 ✓       
  Streak                                 SYD by 6 ✗       
  Ground Advantage                       GCS by 4 ✓       
  Scoring Shots                          SYD by 2 ✗       
  Percentage                             SYD by 10 ✗      
  Ladder                                 SYD by 30 ✗      
  Travel                                 GCS by 8 ✓       
                                                          
4:35pm AEST         CAR  85–103   BRI  CAR by 1 ✗      61%
  Margin Rating                          CAR by 7 ✗       
  Home Ground                            CAR by 8 ✗       
  Form                                   BRI by 8 ✓       
  Elo                                    CAR by 6 ✗       
  Break                                  –                
  Head to Head                           BRI by 8 ✓       
  Streak                                 BRI by 6 ✓       
  Ground Advantage                       BRI by 11 ✓      
  Scoring Shots                          CAR by 7 ✗       
  Percentage                             BRI by 14 ✓      
  Ladder                                 BRI by 2 ✓       
  Travel                                 CAR by 15 ✗      
                                                          
7:25pm AEST         MEL   82–48   RIC  RIC by 6 ✗      70%
  Margin Rating                          RIC by 3 ✗       
  Home Ground                            MEL by 4 ✓       
  Form                                   RIC by 5 ✗       
  Elo                                    RIC by 9 ✗       
  Break                                  RIC by 1 ✗       
  Head to Head                           RIC by 16 ✗      
  Streak                                 MEL by 11 ✓      
  Ground Advantage                       RIC by 18 ✗      
  Scoring Shots                          MEL by 1 ✓       
  Percentage                             RIC by 3 ✗       
  Ladder                                 MEL by 8 ✓       
  Travel                                 –                
                                                          
6:15pm AWST         FRE   99–48   NOR  FRE by 42 ✓    100%
  Margin Rating                          FRE by 32 ✓      
  Home Ground                            FRE by 8 ✓       
  Form                                   FRE by 36 ✓      
  Elo                                    FRE by 35 ✓      
  Break                                  –                
  Head to Head                           FRE by 25 ✓      
  Streak                                 FRE by 20 ✓      
  Ground Advantage                       FRE by 8 ✓       
  Scoring Shots                          FRE by 43 ✓      
  Percentage                             FRE by 28 ✓      
  Ladder                                 FRE by 22 ✓      
  Travel                                 FRE by 8 ✓       
                                                          
Sun 25 Apr                                                
12:30pm AEST        HAW  102–99   ADE  HAW by 1 ✓      65%
  Margin Rating                          HAW by 4 ✓       
  Home Ground                            HAW by 1 ✓       
  Form                                   ADE by 7 ✗       
  Elo                                    HAW by 5 ✓       
  Break                                  –                
  Head to Head                           ADE by 3 ✗       
  Streak                                 ADE by 8 ✗       
  Ground Advantage                       HAW by 5 ✓       
  Scoring Shots                          HAW by 3 ✓       
  Percentage                             ADE by 1 ✗       
  Ladder                                 ADE by 25 ✗      
  Travel                                 –                
                                                          
3:20pm AEST         COL  85–109   ESS  COL by 10 ✗     92%
  Margin Rating                          COL by 8 ✗       
  Home Ground                            COL by 8 ✗       
  Form                                   COL by 9 ✗       
  Elo                                    COL by 8 ✗       
  Break                                  COL by 1 ✗       
  Head to Head                           COL by 1 ✗       
  Streak                                 ESS by 3 ✓       
  Ground Advantage                       COL by 4 ✗       
  Scoring Shots                          COL by 12 ✗      
  Percentage                             COL by 10 ✗      
  Ladder                                 ESS by 5 ✓       
  Travel                                 –                
                                                          
6:10pm ACST         POR   93–39   STK  POR by 32 ✓     86%
  Margin Rating                          POR by 29 ✓      
  Home Ground                            POR by 8 ✓       
  Form                                   POR by 23 ✓      
  Elo                                    POR by 30 ✓      
  Break                                  STK by 1 ✗       
  Head to Head                           STK by 1 ✗       
  Streak                                 POR by 8 ✓       
  Ground Advantage                       POR by 11 ✓      
  Scoring Shots                          POR by 32 ✓      
  Percentage                             POR by 29 ✓      
  Ladder                                 POR by 22 ✓      
  Travel                                 POR by 8 ✓       

Tips this round   Consensus 5/9   Margin Rating 5/9
Home Ground 6/9   Form 5/9   Elo 5/9   Break 0/4
Head to Head 4/9   Streak 7/9   Ground Advantage 7/9
Scoring Shots 6/9   Percentage 5/9   Ladder 6/9   Travel 4/5
```

awful keeps the last 10 completed seasons. Asking for anything older says so:

```
$ awful round 1990 1
✗ No 1990 round 1 in the local data.
  awful keeps the last 10 completed seasons; stored: 2017–2027.
```

### Open the web page

`awful serve` starts a web page with the same rounds, tips and results as the CLI. It only reads your local data, so it works offline, and it listens on `127.0.0.1` by default:

```
$ awful serve
✓ awful is serving at http://127.0.0.1:8000
  Press Ctrl-C to stop.
```

Open that address in a browser. Pick a season and round, step through rounds with the arrows or the `←` and `→` keys, or bookmark a round such as `/2026/6`.

For each round you'll see:

- **Round score:** how many tips the consensus got right, e.g. "awful got 6 of 9 right!" A round still in play says "so far". Underneath, a running tally for the season up to that round, e.g. "40 of 45 tips right this season so far", for past seasons as well as this one. It's drawn as a scoreboard in the style of the Adelaide Oval's, with number tiles, a lamp for each game (gold for a right tip, dark red for a wrong one) and a clock set to the start of the round's next game.
- **Game cards:** the teams in their club colours (as stripes, with no logos), the score written the standard way, goals.behinds (points), e.g. `9.11 (65)`, and the consensus tip with its margin and how sure it is. Once the game is played, the tip is marked by hand: a tick or cross, with the tipped margin crossed out and the real one written beside it.
- **Why did we predict this?:** an expandable section on each card, listing every engine's tip, its weighting in the consensus, and whether it was right.
- **Menu:** the menu button at the top right (☰) holds Ladder, Team Results, Tipping Results and Consensus; the theme switch sits beside it.
- **Streak:** a Streak button beside the round's title lists the round's safest games, with awful's tip in bold. Without betting odds, these are the games awful is 100% sure of. With odds in your own copy (see [Add betting odds to your own copy](#add-betting-odds-to-your-own-copy)), they're the games awful is at least 90% sure of where the bookmakers' favourite is $1.20 or shorter, shown with the odds. At the top is the season's running total of right tips in a row, and any free hit is marked. The ‹ and › buttons there (or the arrow keys) step through the rounds.
- **Gauntlet:** a Gauntlet button beside Streak shows the team to pick this round when you can use each team only once, the teams used, and the plan for the rounds ahead. See [Run the Gauntlet](#run-the-gauntlet).
- **Team Results:** Team Results in the menu shows one team's season round by round: each game and its score, awful's tip (ticked or crossed once played), the result and the team's ladder position after the round (in italics while predicted), plus how often awful tipped the team's games correctly. Choose the team and season from the drop-downs.
- **Team pop-up:** click a team's name on a card to see its form going into the game: its place on the ladder before the round, its record against the opponent and at the ground, its last three results (in the first rounds of a season, only this season's), and its last three games against the opponent. Records count every stored game since the first stored season, finals included.
- **Consensus:** Consensus in the menu lets you set how much each engine counts, and hovering over an engine's name there shows how it works. Lower a slider to free up points into the Unassigned pool, then give them to another engine; the rest stay put, and the total never passes 100%. Cards, the round and season tallies, the predicted Ladder and Tipping Results all follow your weights, for every round, and a "Your weights" chip shows they're in use. Your weights are kept in your browser only: `awful consensus` and the CLI aren't affected. "Randomise!" picks random weights for fun (still 100% in all, with no more than a third of the engines at 0%), and "Reset to default weights" puts things back.
- **Round tally:** how many tips each engine got right in the round.
- **Ladder:** Ladder in the menu shows the premiership ladder after the round. For a round still to be played, it predicts the ladder instead: every game up to that round that hasn't been played counts as a win for the team awful tips. A "Predicted" banner marks it, and it has no points for, against or percentage, since awful doesn't predict scores.

![A played round on the web page](docs/screenshots/desktop-played.png)

The page follows your system's light or dark setting and respects reduced motion. On a phone it stacks each game so team names fit:

![An upcoming round on a phone](docs/screenshots/mobile-upcoming.png)

Use `--host` and `--port` to change the address, and `--open` to open the page in your browser once it's running. Set `--host 0.0.0.0` only if you want other devices on your network to see the page; it has no login. The page never downloads data: run `awful update` to refresh it.

```
$ awful serve --port 8080 --open
```

### Build a static site

`awful static` builds the web page as plain files (HTML, CSS, JavaScript and JSON) that any static web host can serve, such as GitHub Pages. Every stored round of every season is included, with the same tips, results, round score, tally and ladder as `awful serve`:

```
$ awful static
✓ Built the site in site: 11 seasons, 256 rounds, 8.8 MB in 2.9s.
  Preview it with python3 -m http.server -d site.
```

The site opens on the round plain `awful` would show, and each round has its own address, such as `/2026/6/`. The tips are a snapshot: the consensus uses the weights in your database when you build. A game in play at that moment shows its score at that time rather than a live score. An unknown address gets a friendly "not found" page with a way back to this week's round.

If the site won't be served from the root of its host, give its path with `--base-url`. For a GitHub Pages project site at `https://<user>.github.io/awful/`:

```
$ awful static --base-url /awful/
```

To count page views with [GoatCounter](https://www.goatcounter.com/), give your GoatCounter site's address with `--goatcounter`. Each round is counted under its own address, including when a visitor steps between rounds. Without it the site has no analytics and loads nothing from elsewhere; `awful serve` never has any. GoatCounter ignores views on localhost, so previews aren't counted. To leave out your own visits, open the live site once with `#toggle-goatcounter` on the end of its address.

```
$ awful static --goatcounter https://example.goatcounter.com/
```

Give a folder to build somewhere other than `./site`. To keep a rebuild safe, awful builds in a temporary folder and only swaps it in once it's complete, and it only ever replaces an empty folder or one an earlier `awful static` made. Like `awful serve`, it never downloads data or changes your database: run `awful update` first to bring the tips up to date. The same data always gives the same files (apart from the build time), so rebuilds change only what's new.

This repository publishes its own copy at https://awful.michaeldavies.org/ with a GitHub Action ([`.github/workflows/pages.yml`](.github/workflows/pages.yml)). Whenever a push to `main` brings a database other than the one the live site was built from (its hash is in the site's `data/build.json`) or a new version of awful (one that differs from the version in the live site's footer), and whenever it's run by hand, it runs `awful static` on the committed database (`data/awful.db`) and deploys the site to GitHub Pages. Page views are counted at https://awful.goatcounter.com/ (forks aren't counted). It doesn't run `awful update`, so it never contacts Squiggle: to publish new results, run `awful update` against that database, then commit and push it. Code changes alone don't publish the site: bump the version in `pyproject.toml` to release them. To publish your own fork, set the source in your repository's Settings → Pages to "GitHub Actions"; the workflow builds for whatever path Pages serves it from, such as `/awful/`, or `/` with a custom domain.

### See the premiership table

`awful ladder [YEAR [ROUND]]` shows the premiership ladder as it stood after a round, or at the end of the home-and-away season if you leave the round out. Leave out the year too for this year's table. For a season still in progress, it shows the table after the latest round with a result. For a round with games still to play, the table is *predicted*, the same as the web page's Ladder pop-up: games without a result count as wins for the team awful's consensus tips. Before a season starts, it shows the previous season's final table, so `awful ladder 2027` shows how 2026 finished. Finals don't change the table.

```sh
awful ladder           # this year's ladder
awful ladder 2021      # the 2021 ladder at the end of the home-and-away season
awful ladder 2021 6    # the 2021 ladder after round 6
awful ladder 2026 0    # after the 2026 Opening Round
awful ladder 2027 24   # how awful predicts the 2027 season will finish
```

```
$ awful ladder 2021 6
2021 · Premiership table   after Round 6

    Team              P  W  L  D  For  Agst      %  Pts
 1  Western Bulldogs  6  6  0  0  631   360  175.3   24
 2  Melbourne         6  6  0  0  544   361  150.7   24
 3  Port Adelaide     6  5  1  0  575   422  136.3   20
 4  Geelong           6  4  2  0  514   418  123.0   16
 5  Sydney            6  4  2  0  575   505  113.9   16
 6  Fremantle         6  4  2  0  488   446  109.4   16
 7  Richmond          6  3  3  0  514   455  113.0   12
 8  Brisbane Lions    6  3  3  0  506   481  105.2   12
 9  Adelaide          6  3  3  0  566   551  102.7   12
10  West Coast        6  3  3  0  508   543   93.6   12
11  Gold Coast        6  2  4  0  456   465   98.1    8
12  Essendon          6  2  4  0  533   549   97.1    8
13  Carlton           6  2  4  0  497   533   93.2    8
14  GWS Giants        6  2  4  0  428   508   84.3    8
15  Hawthorn          6  2  4  0  442   537   82.3    8
16  St Kilda          6  2  4  0  416   621   67.0    8
17  Collingwood       6  1  5  0  452   529   85.4    4
18  North Melbourne   6  0  6  0  306   667   45.9    0
```

Teams are ranked on premiership points (4 for a win, 2 for a draw), then percentage: points for as a percentage of points against. On narrower terminals the For and Against columns are dropped, then team names are abbreviated.

A predicted table says how many games awful tipped to get there. Tipped games have no scores, so it leaves out For, Against and percentage; teams level on points are ordered by their percentage from played games, then by awful's predicted margins:

```
$ awful ladder 2027 6
2027 · Predicted table   after Round 6 · 54 games tipped by awful
Predicted: games still to play count as awful tips them.

    Team              P  W  L  D  Pts
 1  Fremantle         6  5  1  0   20
 2  Sydney            6  5  1  0   20
 3  Geelong           6  4  2  0   16
 4  Melbourne         6  4  2  0   16
...
```

### Pick your streak games

`awful streak [YEAR] ROUND` lists a round's safest games, for streak tipping, the same way as the web page's Streak button. Like `awful round`, it takes a round number, with an optional season before it.

```
$ awful streak 2026 5
2026 · Round 5 · Streak   1 game
Streak after Round 5: 3

Game                   Sure
GWS Giants v Richmond  100%  ✓

Games awful is 100% sure of: every engine with a say backs the same team.
awful's tip is in bold. A wrong tip resets the streak to zero, and the first
game to start after its final siren is a free hit, tipped however unsure awful
is.
```

- **Without betting odds:** only the games awful is 100% sure of: every engine with a say backs the same team.
- **With odds** (see [Add betting odds to your own copy](#add-betting-odds-to-your-own-copy)): the games awful is at least 90% sure of where the bookmakers' favourite is $1.20 or shorter, with the odds. Odds come only from your own copy, so they're never shown here.
- awful's tip is in bold, and played games get a ✓ or ✗.
- **Running total:** at the top is how many Streak tips awful has got right in a row this season, as of the round's latest game (or right now, if the round hasn't started). Every season starts at zero, and a wrong tip sends it back there.
- **Free hits:** with the total at zero there's nothing to lose, so awful tips the next game however unsure it is, and marks it as a free hit. That's the first game to start after the final siren of the one it got wrong, so games already under way don't count. If the free hit is right the streak is under way; if it's wrong, there's another.
- If you collect odds and they're more than a day old (or missing a game) for a round that's under way or starts within a week, Streak tells you to run `awful update-odds`. The web page's Streak pop-up says the same.
- If you collect odds but have none for any of a round's games, Streak says so rather than listing nothing: within a week of the round it tells you to run `awful update-odds`; further off, it says bookmakers usually post odds in the week before.

### Run the Gauntlet

In a Gauntlet you pick one team to win each round, and you can use each team only once. A loss or a draw knocks you out. `awful gauntlet [YEAR] ROUND` shows the team to pick, and the plan for every round after it, the same way as the web page's Gauntlet button. Give just a year, as in `awful gauntlet 2027`, for the round that season is up to (its Gauntlet's first round if that hasn't come yet, or the last once it's over).

```
$ awful gauntlet 2026 14
2026 · Round 14 · Gauntlet
Survived: 8 rounds

  Rd  Pick                    Chance
   7  St Kilda v WCE             89%  ✓
   8  Geelong v NOR              82%  ✓
   9  Melbourne v WCE            87%  ✓
  10  Adelaide v NOR             80%  ✓
  11  Collingwood v WCE          92%  ✓
  12  Sydney v RIC               96%  ✓
  13  Fremantle v NOR            83%  ✓
▸ 14  Brisbane Lions v RIC       92%  ✓
  15  North Melbourne v RIC      68%
  16  Carlton v WCE              88%
  17  Port Adelaide v NOR        73%
  18  Western Bulldogs v WCE     90%
  19  Gold Coast v WBD           66%
  20  Hawthorn v ESS             90%
  21  Richmond v WCE             54%
  22  West Coast v COL           27%
  23  GWS Giants v WCE           89%
  24  Essendon v POR             46%

Teams left after this round: CAR, ESS, GCS, GWS, HAW, NOR, POR, RIC, WCE, WBD

One team to win each round, each team once only; a draw or a loss knocks you
out. Chances come from awful's Scoring Shots ratings and the ground. Dimmed
picks are planned, and may change as results come in.
```

- **When it runs:** the last rounds of the home-and-away season, one for each team. In 2027 that's Rounds 7 to 24.
- **How awful picks:** it plans every round left at once, to survive as many as it can, so it won't use up a strong team it will need later. It plans afresh each round, and a pick doesn't change once its round has started (importing past odds is the one exception, below).
- **Chances** come from the Scoring Shots engine's ratings and the ground. With betting odds (see [Add betting odds to your own copy](#add-betting-odds-to-your-own-copy)), the round being picked uses those instead. Importing past seasons' odds picks the rounds already played again, using closing prices, so earlier picks can change. Your consensus weights make no difference.
- **After a wrong pick**, awful shows the round it went out in, but keeps picking in case you're still in.

Competitions differ, so check yours for when it starts and what a draw does.

### Follow one team's season

`awful team TEAM [YEAR]` shows one team's home-and-away season round by round: each game and its score, awful's tip (ticked or crossed once played), the result, and the team's ladder position after the round, with ▲ or ▼ when it moved, and how often awful tipped the team's games correctly. Leave out the year for this season. Name the team by its name, the start of it, or its abbreviation. Positions for rounds with games still to play are predicted, as `awful ladder` predicts them, and shown in italics. The web page's Team Results pop-up shows the same.

```
awful team adelaide        # Adelaide's season this year
awful team GEE 2021        # Geelong's 2021
```

```
$ awful team adelaide 2021
2021 · Adelaide   7–15
awful tipped Adelaide correctly 64% of the time   14 of 22 games

Rd  Home              Away                   Score                  Tip          Result      Ladder
 1  Adelaide          Geelong          15.13 (103)  –  13.13 (91)   GEE by 22 ✗  Won by 12      7th
 2  Sydney            Adelaide         18.13 (121)  –  11.22 (88)   SYD by 20 ✓  Lost by 33    12th  ▼
 3  Adelaide          Gold Coast        14.11 (95)  –  12.13 (85)   ADE by 6 ✓   Won by 10      8th  ▲
 4  North Melbourne   Adelaide           10.8 (68)  –  16.13 (109)  NOR by 1 ✗   Won by 41      5th  ▲
 5  Adelaide          Fremantle          11.6 (72)  –  12.12 (84)   ADE by 6 ✗   Lost by 12     7th  ▼
 6  Hawthorn          Adelaide         15.12 (102)  –  16.3 (99)    HAW by 1 ✓   Lost by 3      9th  ▼
 7  Adelaide          GWS Giants         4.15 (39)  –  15.16 (106)  ADE by 7 ✗   Lost by 67    13th  ▼
…
```

### Put tipping reminders in your calendar

`awful calendar [YEAR]` makes a calendar file with a reminder to get your tips in for each round still to come: 8am on the last workday (Monday to Friday) before the day of the round's first game, so Wednesday for a Thursday night game. Leave out the year for the coming season. It works for any season once the AFL has released its fixture and `awful update` has fetched it, which it can do from the year before. Times are in your computer's time zone, and public holidays count as workdays.

```
$ awful calendar 2027
2027 tipping reminders

Round     Reminder         First game
Round 1   Tue 16 Mar, 8am  Wed 17 Mar, 7pm
Round 2   Wed 24 Mar, 8am  Thu 25 Mar, 7:20pm
...
Round 16  Wed 30 Jun, 8am  Thu 1 Jul, 7pm

✓ Wrote 16 entries to awful-2027.ics.
! No dates yet, so left out: Rounds 17–24, Wildcard Finals, Finals Week 1,
Semi-Finals, Preliminary Finals, Grand Final.
```

To add them to Google Calendar, open it on a computer:

1. Beside **Other calendars**, choose **+**, then **Create new calendar**, and call it something like "AFL tips".
2. Go to **Settings**, then **Import & export**, and choose `awful-2027.ics`.
3. Under **Add to calendar**, pick the new calendar, then **Import**.

Rounds are left out until the AFL sets their dates. Once it does, run `awful update` and `awful calendar 2027` again, in the same folder. awful sees `awful-2027.ics` and writes `awful-2027-2.ics` (then `-3`, and so on) with only the rounds added since, so you can import it without doubling up. It never overwrites a file. If a round in an earlier file has moved, awful tells you its new day and time so you can change that entry yourself.

To start afresh, delete the calendar in Google Calendar and the `.ics` files, then run `awful calendar 2027` again. Git ignores `.ics` files, so they can't be committed by accident.

`--output FILE` (or `-o`) writes the file somewhere else. Apple Calendar and Outlook can import it too.

### Share tips on social media

`awful social predict [YEAR] ROUND` shows a post of awful's tips for a round and saves its picture, `awful-2027-round-1.png`, in the current folder for you to check. Nothing is sent:

```
$ awful social predict 2027 1
╭───────────────────────────────────────────────────────────╮
│                                                           │
│  🏉 Footy Tip Predictions for Round 1, 2027               │
│                                                           │
│  Brought to you by Awful awful.michaeldavies.org          │
│                                                           │
│  ╭─ Picture ───────────────────────────────────────────╮  │
│  │ Awful's footy tip predictions for Round 1, 2027.    │  │
│  │ Sydney to beat Geelong by 11 points.                │  │
│  │ Fremantle to beat Western Bulldogs by 25 points.    │  │
│  │ ...                                                 │  │
│  ╰─────────────────────────────────────────────────────╯  │
│                                                           │
╰───────────────────────────────────────────────────────────╯
✓ Saved the picture as awful-2027-round-1.png.
```

The picture is a card with every game, the predicted winners in bold and each team's colours. The words in the Picture box go with it as its description, for people using a screen reader.

To post it, put your account in a file called `socials.yaml` in the folder you run awful from:

```yaml
bluesky:
  username: awful-footytips.bsky.social
  password: 'your-app-password'
```

Use an app password, not your main one: in Bluesky, go to Settings → Privacy and security → App passwords. You can revoke it there at any time. Git ignores `socials.yaml`; never commit or share it.

Then `awful social predict 2027 1 --post bluesky` posts it **straight away**, publicly, and prints a link to the post. It won't post predictions for a round that has started unless you add `--force`; the post doesn't say it was late. It doesn't remember what it has posted, so running it twice posts twice.

Once games are played, `awful social score [YEAR] ROUND` shows a post of how the tips went. Its picture, `awful-2026-round-12-results.png`, is the same card marked by hand: a tick or cross for each game, the margin awful tipped crossed out and the real one written beside it. A draw says "draw" in place of the tick, and counts as right. Nothing is sent:

```
$ awful social score 2026 12
╭──────────────────────────────────────────────────────╮
│                                                      │
│  🏉 Footy Tip Results for Round 12, 2026             │
│                                                      │
│  awful got 5 of 7 right                              │
│                                                      │
│  Brought to you by Awful awful.michaeldavies.org     │
│                                                      │
│  ╭─ Picture ──────────────────────────────────────╮  │
│  │ ✓  STK v HAW  Hawthorn by 6 → 52               │  │
│  │ ✗  CAR v GEE  Geelong by 25 → Carlton by 4     │  │
│  │ ...                                            │  │
│  ╰────────────────────────────────────────────────╯  │
│                                                      │
╰──────────────────────────────────────────────────────╯
```

In a round still being played, it marks the finished games and says "so far". To post it, run `awful social score 2026 12 --post bluesky`.

The web page marks played games the same way, in the same handwriting, using your own weights if you've set them.

### See awful's tipping record

`awful results` shows how often awful tipped the winner in each season it knows about, and in all. It counts the consensus tip in every played home-and-away game, using the consensus weights in force when each round started, so it's the record awful would have shown at the time. Draws count as correct. Best Tipper is the best tipping percentage we could find for each season, gathered by hand from web searches, so it's approximate. Best Streak is the most [Streak tips](#pick-your-streak-games) awful got right in a row, free hits included; it differs if you have betting odds, as Streak then picks different games.

```
$ awful results
awful's tipping record   home-and-away games

Season                 awful  Best Tipper  Best Streak
2026        150 / 207  72.5%        74.8%           13  ━━━━━━━━━━━━━━──────
2025        155 / 207  74.9%        79.7%           11  ━━━━━━━━━━━━━━━─────
2024        136 / 207  65.7%        77.0%            6  ━━━━━━━━━━━━━───────
2023        147 / 207  71.0%        79.0%           13  ━━━━━━━━━━━━━━──────
2022        151 / 198  76.3%        78.0%           11  ━━━━━━━━━━━━━━━─────
2021        135 / 198  68.2%        79.0%           13  ━━━━━━━━━━━━━━──────
2020        112 / 153  73.2%        79.0%            8  ━━━━━━━━━━━━━━━─────
2019        137 / 198  69.2%        78.0%           10  ━━━━━━━━━━━━━━──────
2018        140 / 198  70.7%        76.8%           17  ━━━━━━━━━━━━━━──────
2017        126 / 198  63.6%        76.0%            8  ━━━━━━━━━━━━━───────

All     1,389 / 1,971  70.5%                        17  ━━━━━━━━━━━━━━──────

Each round counts the consensus tip awful showed at the time, with the weights
in force then. Draws count as correct. Best Tipper is the best tipping record we
could find for the season, so it's approximate. Best Streak is the most Streak
tips awful got right in a row, free hits included.
```

On the web page, **Tipping Results** in the menu shows the same table.

### See how the engines have done

`awful engines` replays every engine, and the consensus, over every stored completed home-and-away game, and shows how often each would have tipped the winner. Engines only see results from before each game, so these are the tips they would have made at the time.

```
$ awful engines
Engine results  ·  1,971 home-and-away games, 2017–2026

Engine         Weight   Tips  Correct  Accuracy  Margin error
Consensus           –  1,971    1,381     70.1%      26.4 pts
Walk-forward        –  1,575    1,102     70.0%      26.0 pts
Ladder             3%  1,971    1,252     63.5%      28.7 pts
Home Ground       10%  1,971    1,146     58.1%      30.6 pts
Streak            10%  1,971    1,163     59.0%      29.9 pts
Head to Head      10%  1,971    1,175     59.6%      29.7 pts
Break              8%  1,351      704     52.1%      30.8 pts
Travel             9%  1,142      675     59.1%      30.8 pts
Elo               12%  1,971    1,366     69.3%      26.6 pts
Margin Rating     25%  1,971    1,376     69.8%      26.6 pts
Form               6%  1,971    1,291     65.5%      27.8 pts
Percentage         7%  1,971    1,302     66.1%      27.5 pts

Accuracy by season (%)

               2026  2025  2024  2023  2022  2021  2020  2019  2018  2017
Consensus      72.9  73.9  66.2  69.6  74.7  68.2  71.9  69.2  69.2  65.2
Walk-forward   72.0  73.9  65.7  68.6  74.2  68.2  70.6  66.7     –     –
Ladder         67.6  66.7  59.4  60.9  68.7  64.6  61.4  57.6  66.2  61.6
Home Ground    60.9  57.0  58.9  58.0  60.1  52.0  56.9  60.1  58.1  59.1
Streak         62.3  64.3  63.3  62.3  59.6  51.5  52.9  55.1  61.6  55.1
Head to Head   65.7  65.2  60.9  58.9  60.6  54.5  54.9  52.5  62.6  58.6
Break          52.6  49.4  52.4  50.4  54.7  52.7  59.6  53.7  46.9  50.4
Travel         62.1  55.4  59.8  60.3  60.5  56.2  63.1  62.2  52.5  60.3
Elo            71.5  74.9  64.7  69.6  74.7  66.2  71.2  68.7  67.7  64.1
Margin Rating  72.5  74.4  66.2  69.1  75.3  67.7  71.9  68.2  69.2  64.1
Form           68.1  68.1  61.8  64.7  67.2  66.7  66.0  61.1  67.7  63.6
Percentage     72.5  69.1  64.7  65.2  67.2  62.6  66.0  62.1  68.2  62.6

Accuracy is the share of tips that were right; draws count as correct. Margin error is the average
gap between the predicted and actual margin.
Engines only see results from before each game. Engines that abstain (Travel, when both teams are
local or both travel) are scored on the games they tipped. The consensus uses the current weights.
Walk-forward is the consensus with each season's weights tuned only on the seasons before it
(2019–2026), so it never learns from the games it scores. The tuning uses awful retune's defaults
(every engine at least 3%, 20 random starts, seed 0). Engine constants were chosen using every
stored season.
```

Accuracy is the share of tips that were right; draws count as correct, as in standard tipping competitions. Margin error is the average gap between predicted and actual margin. The best figure in each season is highlighted. On narrower terminals the per-season table turns on its side, with engines as rows, and the oldest seasons are dropped if it still doesn't fit. Travel shows fewer tips because it abstains when both teams are local or both travel.

**Walk-forward** is the honest line. The current consensus weights were tuned on these same games, so the Consensus row flatters itself a little. Walk-forward instead tips each season from the third stored one (2019 now) with weights tuned only on the seasons before it, so it never learns from the games it scores. Its seasons before then show `–`. Engines with a 0% consensus weight are left out of its tuning, so an engine kept out of the consensus doesn't change it. The tuning uses `awful retune`'s default settings (every engine at least 3%, 20 random starts, seed 0), so it can differ from a retune run with other options. The engines' own constants were still chosen using every stored season, and the note under the table says so. Scoring and tuning take about five seconds.

Outside the season, once next season's first round isn't yet fixtured, plain `awful` shows this view instead of a round.

### Find out how an engine works

`awful engines explain` explains in detail how every engine works, heaviest consensus weight first, and finishes with how the consensus combines them. Name an engine to see just that one (names aren't case-sensitive):

```
$ awful engines explain percentage
Percentage  ·  7% of the consensus
  Idea      Higher-scoring teams have the capacity to win more often.                               
  Tips      The team with the better percentage (points for as a percentage of points               
            against) in this season's home-and-away games so far.                                   
  Start     Each team's scoring from last season counts as 8 games' worth, so one blowout           
            early in the season doesn't decide it.                                                  
  Margin    0.74 points per percentage point of difference.                                         
  Level     Level percentages go to the listed home team by 1.                                      
```

The figures come straight from each engine's settings, so the explanations stay accurate when an engine is retuned.

### Weight the consensus

Each engine has a **consensus weight**: the percentage of the decision it accounts for. The defaults are Margin Rating 25%, Elo 12%, Home Ground 10%, Streak 10%, Head to Head 10%, Travel 9%, Break 8%, Percentage 7%, Form 6% and Ladder 3%. They were chosen by replaying all ten engines over 2017–2026 with every engine at 3% or more: they tipped 70.2% of games correctly, against 69.2% for the previous defaults (70.1% now that Break abstains on level rest). Ground Advantage defaults to 0%: it tips 64.5% of games on its own, but retuning with it didn't improve the walk-forward consensus (1,097 of 1,575 games against 1,102 without it). Scoring Shots also defaults to 0%: it tips about as well as Margin Rating with smaller margin errors, but adding it to the walk-forward consensus changed one tip in 1,575 (1,103 against 1,102), and using it instead of Margin Rating did worse (1,092). No engine can carry a game alone, so the consensus is a genuine vote. Weaker engines such as Break still earn a share because they often see things the ratings engines miss. `awful consensus` shows the current weights:

```
$ awful consensus
Consensus weights

Engine         Weight                               
Ladder             3%  ━───────────────────  default
Home Ground       10%  ━━──────────────────  default
Streak            10%  ━━──────────────────  default
Head to Head      10%  ━━──────────────────  default
Break              8%  ━━──────────────────  default
Travel             9%  ━━──────────────────  default
Elo               12%  ━━──────────────────  default
Margin Rating     25%  ━━━━━───────────────  default
Form               6%  ━───────────────────  default
Percentage         7%  ━───────────────────  default

Change with  awful consensus set "Ladder=60"           
             The other engines rebalance to total 100%.
Reset with   awful consensus reset                     
```

Change them with `awful consensus set ENGINE=PERCENT...`. Engine names aren't case-sensitive; quote names with spaces. Your weights are saved in the database and used for every consensus from then on:

```sh
awful consensus set "Ladder=70" "Home Ground=30"
```

Engines you leave out are scaled so the total stays 100%, keeping their proportions to each other:

```
$ awful consensus set Ladder=20
✓ Consensus weights saved
  Adjusted Home Ground to 8.2%, Streak to 8.2%, Head to Head to 8.2%, Break to 6.6%, Travel to 7.4%,
Elo to 9.9%, Margin Rating to 20.6%, Form to 4.9%, Percentage to 5.8% so the total is 100%.
```

Setting every engine explicitly to something other than 100% in total is rejected. `awful consensus reset` restores the defaults.

### Retune the consensus

`awful retune` looks for the consensus weights that would have tipped the most games right. It replays every engine over every stored season once, then tries thousands of weightings, keeping the one with the most correct tips. If two weightings tip the same number right, the one with the smaller margin error wins, so margin never outweighs a correct tip. Recent seasons count more in the search: each season counts half as much as one three seasons more recent, so the weights follow how the game is played now (walk-forward over 2019–2026, this tipped 1,103 games right against 1,099 with every season counting the same). The tables count every game the same, so the best weights can tip a few fewer games over every season than your current ones.

```
$ awful retune
Retune  ·  1,971 home-and-away games, 2017–2026

Engine           Current    Best    Change
Margin Rating        25%     19%        -6
...
Over every game    Correct    Accuracy    Margin error
Current weights      1,381       70.1%        26.4 pts
Best weights         1,389       70.5%        26.4 pts

Held-out seasons    Correct    Accuracy    Margin error
Retuned               1,370       69.5%        26.4 pts
Current weights       1,381       70.1%        26.4 pts
Equal weights         1,353       68.6%        26.6 pts
...
Walk-forward       Correct    Accuracy    Margin error
Retuned              1,102       70.0%        26.0 pts
Current weights      1,115       70.8%        25.9 pts
Equal weights        1,092       69.3%        26.1 pts
```

The first comparison is flattering by design: weights tuned on every game will always do at least as well on those games. The held-out tables are the honest ones. **Held-out seasons** tunes on every other season and scores the season the weights never saw. **Walk-forward** is stricter: it tunes only on earlier seasons, as you would have had to at the time, and scores 2019 onwards. If retuned weights don't beat your current ones there, the gain is probably chance.

Nothing is saved unless you add `--apply`, which stores the best weights like `awful consensus set` does (undo with `awful consensus reset`). `--min` sets the smallest share any engine may have (default 3%), `--restarts` the number of random starting points (default 20), and `--seed` makes a run repeatable (the seed used is printed at the end, 0 unless you say otherwise). It takes about 15 seconds.

Every change to the weights, whether from `awful consensus set`, `awful consensus reset` or `awful retune --apply`, is recorded with the time it was made. Rounds that started before a change keep the weights they were shown with, in the terminal, on the web page and on the static site. So a past round's consensus is the one awful actually gave at the time.

### See what home grounds are worth

`awful grounds` shows how many points each club gains at each of its home grounds. awful measures this from the stored results every time you ask, so the figures follow the data as new seasons are added:

```
$ awful grounds
Ground advantage  ·  seasons 2021–2026

League edge  +6.6 pts  at one of your home grounds
Travel edge  +1.7 pts  at home in your region against a team that has travelled

Club              Ground              Edge                Games
Adelaide          Adelaide Oval       +5.6  ━━━━━━──────     69
Brisbane Lions    Gabba               +6.1  ━━━━━━━─────     65
Carlton           Docklands           +9.4  ━━━━━━━━━━──     35
                  M.C.G.              +2.8  ━━━─────────     30
Collingwood       M.C.G.              +4.6  ━━━━━───────     54
                  Docklands           +4.5  ━━━━━───────     12
Essendon          Docklands           +6.0  ━━━━━━━─────     39
                  M.C.G.              +4.4  ━━━━━───────     25
Fremantle         Perth Stadium       +4.9  ━━━━━───────     65
Geelong           Kardinia Park      +10.4  ━━━━━━━━━━━─     56
...
```

Name a club to see just that one: `awful grounds geelong`, `awful grounds GEE` or the start of a name all work.

**How it's measured:** the last six seasons of home-and-away results, with each season counting half as much as one three seasons more recent. Each margin is explained by both teams' strength that season, a league-wide edge for playing at one of your home grounds, an extra edge for each club at each ground, and a travel edge. Separating out strength stops a good club from looking like it has a big home advantage when it's simply good. A ground counts as one of a club's home grounds once the club has hosted at least five games there in the window, so secondary grounds such as York Park or Manuka get their own figure. Each club's extra edge is pulled towards zero with the weight of 30 games, so a club with only a few games at a ground stays close to the league average.

> **Note: learned ground advantage is built but switched off.** Home Ground, Elo and Margin Rating can each use these measured edges in place of their fixed home and travel bonuses, but the switch (`LEARNED_GROUND` in each engine) is off because it doesn't improve the consensus's accuracy. Tested walk-forward over 2019–2026, the consensus got 1,081 of 1,575 games right with the measured edges against 1,102 with the fixed bonuses. On their own, Margin Rating got 1,095 against 1,112 and Elo 1,096 against 1,105. None of the differences is statistically significant, but none favours the measured edges either. To check again as seasons are added, switch an engine on and compare the Walk-forward line in `awful engines`. Until then, `awful grounds` is for information only.

### Update the data

`awful update` is the only command that contacts Squiggle. It checks for new results and fixture changes:

```
$ awful update
✓ Up to date · 2027 · 218 games
```

The message lists the seasons that were refreshed. Completed seasons are never downloaded again, so a routine update only fetches the current and next season.

If Squiggle can't be reached, awful keeps working from its local data and tells you how fresh that data is:

```
$ awful update
⚠ Stale data — couldn't update from Squiggle; last updated 8 Dec 2026, 8:43am.
  Could not reach Squiggle: <reason>.
```

If there's no local data yet, plain `awful` says how to get some and exits:

```
$ awful
✗ No AFL data yet.
  Run ./setup.sh to install the bundled data,
  or awful update to download it from Squiggle.
```

If `awful update` can't reach Squiggle and there's no local data yet, it says so and exits:

```
$ awful update
✗ Couldn't download AFL data.
  Could not reach Squiggle: <reason>
  Check your connection, then run awful update.
```

### Add betting odds to your own copy

awful's bundled database and published site have no betting odds, so the Tipping Odds engine stays hidden until you add odds to your own installation:

1. **Optional:** get a free API key from [The Odds API](https://the-odds-api.com/). Without one you only get past seasons' odds.
2. Save the key in a `.the-odds-api-key.txt` file in the folder you run awful from, or set `AWFUL_ODDS_API_KEY`.
3. Run `awful update-odds`. Run it again each round, or more often, to keep the odds current.

Tipping Odds then appears in the round view, on the web page and in the consensus weights, at 0% weight until you give it some.

> [!WARNING]
> **The betting odds are for your own use only. Never publish or share them.** Doing so would break the sources' terms:
>
> - **AusSportsBetting** (past odds) allows personal use only: "This data set is intended for personal use only. Do not make this data available on another website."
> - **The Odds API** (current odds) says: "Do not resell, repackage, or redistribute our data as a standalone data product."
>
> So never commit `odds-historical.db` or `odds.db` (this repository git-ignores both), never share them, and never build a public site (`awful static`) from a database that has them beside it: every page would then carry Tipping Odds' tips and prices. Keep your API key private too.

`awful update-odds` never runs on its own: only when you ask.

```
$ awful update-odds
✓ Past odds · 2017–2026 · 2,063 games
✓ Current odds · 2027 Round 1 · 9 games (3 moved, 1 new favourite) · 496 credits left this month
```

- **Past seasons:** the first run downloads [AusSportsBetting](https://www.aussportsbetting.com/data/)'s AFL spreadsheet once and keeps each game's opening and closing odds. Later runs never download it again.
- **Upcoming games:** every run takes a new snapshot of the odds for games not yet started from [The Odds API](https://the-odds-api.com/), averaged across Australian bookmakers. Running it again later in the round adds another snapshot, which can change the engine's tip and the consensus. Each run uses 2 of the free plan's 500 monthly credits.
- **Where it's kept:** two databases beside the game database, one per source: `odds-historical.db` for AusSportsBetting's past odds and `odds.db` for The Odds API's snapshots (in `~/.local/share/awful/` by default). The Tipping Odds engine reads both. `awful update-odds` only reads the game database and never changes it.
- **Without a key:** `awful update-odds` imports past seasons and tells you where to get one.

### Use a different database

By default the database lives at `~/.local/share/awful/awful.db` (or under `$XDG_DATA_HOME` if you set it). Use `--db` to choose another file. It goes before the command:

```sh
awful --db ~/footy/awful.db
awful --db ~/footy/awful.db round 2024 10
awful --db /tmp/scratch.db update
```

If the file can't be opened, or isn't an awful database, awful says so rather than crashing:

```
$ awful --db notes.txt
✗ Couldn't open the database at notes.txt.
  File is not a database.
  Choose another file with --db FILE.
```

### Give awful your email address

Squiggle asks everyone using its API to include contact details, so they can get in touch if something goes wrong. awful requires your email address before it downloads anything, and sends it in its User-Agent:

```sh
export AWFUL_USER="you@example.com"
awful update    # sends "awful/0.4.0 (you@example.com)"
```

Instead of setting the variable, you can put the address in a `.awful_user` file in the folder you run awful from. awful uses `AWFUL_USER` first, then the file. Both `.awful_user` and `.awful-user` are ignored by Git, so the address isn't committed.

Without an address, `awful update` stops and explains:

```
$ awful update
✗ awful needs your email address to download AFL data.
  It's sent to Squiggle so they can contact you if something goes wrong.
  Set it with export AWFUL_USER="you@example.com", or put it in a .awful_user file in this folder.
```

Plain `awful` still shows the data you already have, with a warning that it isn't checking for new data. Your address is only ever sent to Squiggle.

## How it works

- **Data:** fixtures and results (with each team's goals and behinds) for the last 10 completed seasons, plus the current season and next season's fixture, are stored in SQLite. Each season is saved as soon as it downloads, so an interrupted first run resumes where it stopped. A database from before goals and behinds were kept downloads its completed seasons once more, the next time it updates.
- **Grounds:** Squiggle has used several names for some grounds over the years (Marvel Stadium and Docklands, for example). awful merges them so records at a ground aren't split. What each club's home grounds are worth is measured from the results whenever it's needed (`awful grounds`). The engines can use those measured edges, but this is switched off because it doesn't improve the consensus's accuracy (see [the note](#see-what-home-grounds-are-worth)).
- **Ladder:** computed from stored results for any season and round (4 points for a win, 2 for a draw, ties broken by percentage). It is tested against Squiggle's official standings.
- **Queries:** ladder positions, head-to-head records, records at a ground and current streaks are available to the prediction engines.
- **Prediction engines:** each engine is a named plugin that answers one question: for these two teams at this ground, who wins? Engines only see results from before the game they're tipping, so past rounds show honest tips. `awful engines explain` describes each one in detail.
- **Consensus:** a weighted vote of the engines picks the winner; the margin blends every engine's margin by weight, scaled to match past results. Each round uses the weights in force when it started.
- **Honest scoring:** `awful engines` and `awful retune` also score the consensus walk-forward, with each season's weights tuned only on the seasons before it.
- **Ladder engine:** tips the team higher on the ladder going into the round, counting premiership points only: percentage is ignored, so teams level on points share a position (a team 10th, level on wins with 8th and 9th, counts as 8th). For the Opening Round and Round 1 it uses last season's final ladder; a team with no previous ladder position (such as a new club) ranks last, and ties go to the home team. Its predicted margin per ladder position between the teams grows as the season firms up: 0.9 points in the first two rounds (last season's ladder is a weak guide), 1.3 in Rounds 2–5 and 2.5 from Round 6, fitted to 2018–2026 results.
- **Home Ground engine:** tips the team playing at its home ground, by 8 points, which is the average home-ground advantage in 2017–2026. The MCG is home to Collingwood, Richmond, Melbourne and Hawthorn; Docklands to St Kilda, the Western Bulldogs, North Melbourne, Essendon and Carlton; other clubs have their own grounds (the SCG for Sydney, for example). Secondary grounds such as Marrara, Manuka, Traeger Park, Bellerive, Eureka and York Park don't count. If the ground is home to both teams (Collingwood v Richmond at the MCG), it tips the listed home team by half that. If it's home to neither (Adelaide v Melbourne in Darwin), it tips the listed home team by 1 point.
- **Streak engine:** scores each team by its current run this season going into the round: +1 per consecutive win, −1 per consecutive loss, and 0 after a draw. It tips the higher score by 2.8 points per point of difference. Counting losing runs makes streaks a much better guide to the margin than winning runs alone. Level scores, including the start of the season, go to the listed home team by 1 point.
- **Head to Head engine:** tips the team with the better record against its opponent across all stored meetings, finals included, counting recent meetings more: a meeting's weight halves for every year since it was played. That one-year half-life tipped 2019–2026 games best. The margin is half the weighted average margin of those meetings. With no history, or a perfectly even one, it tips the listed home team by 1 point.
- **Break engine:** tips the team with more days' rest since its last game, by 0.4 points per extra day (never less than 1). A team's first game of the season counts as 10 days' rest, so the first round is level, and a bye counts only as extra days. Equal rest gives no tip: Break stays out of that game and the other engines decide it, as it does while a round's dates are still to be confirmed. Its margins are deliberately tiny: in 2017–2026 rest barely predicted the result (the better-rested team won only 51% of games).
- **Travel engine:** tips the team that doesn't have to travel: each club has a home region (Victoria, South Australia, Western Australia, south-east Queensland or Sydney) and a team travels when the ground is outside it. It tips by 8 points, the 2018–2026 advantage of staying home, plus a bonus when the local team travels often and the visitor rarely does (for example Adelaide hosting Collingwood). When both teams are local or both are travelling, it **abstains**: its line shows `–` and it's left out of that game's consensus.
- **Elo engine:** gives every team a rating that starts at 1500 and moves after each result, finals included: up for a win, down for a loss, by more for a big margin or an upset. Playing at your home ground against a team that isn't is worth 40 rating points, and playing in your home region against a team that has travelled another 40. Between seasons each rating moves a fifth of the way back to 1500. It tips the higher-rated team once the ground is allowed for, by 0.17 points per rating point of difference, and tipped 69.3% of games correctly in 2017–2026.
- **Margin Rating engine:** gives every team a rating in points that best explains all of this season's margins so far at once, so beating a strong team counts for more than beating a weak one. Playing at your home ground against a team that isn't is worth 6 points, and playing in your home region against a team that has travelled another 6. Each team starts the season at 60% of last season's final rating, and that starting point counts for 12 games' worth of results, so early-season ratings don't swing wildly. It tips the higher-rated team once the ground is allowed for, by the difference, and is the most accurate single engine (69.8% in 2017–2026).
- **Form engine:** averages each team's margin over its last 12 games, across seasons and finals included, and tips the team in better form by three-quarters of the difference. With nothing to go on, or level form, it tips the listed home team by 1 point. 12 games is the window that tips best when chosen each season from earlier seasons only (66.4% in 2017–2026, against 65.5% for 8); much longer windows turn it into a season-long rating like Elo.
- **Percentage engine:** tips the team with the better percentage (points for as a percentage of points against) in this season's home-and-away games, on the idea that higher-scoring teams have the capacity to win more often. Each team's scoring from last season counts as 8 games' worth at the start of the season, so one blowout doesn't decide it. The margin is 0.74 points per percentage point of difference (66.1% in 2017–2026).
- **Scoring Shots engine:** rates teams exactly as Margin Rating does, but each game's margin is half the real margin and half what its scoring shots (goals + behinds) were worth at 3.6 points a shot. Kicking accuracy is largely luck, so shots say more about how well a team played: a 14.6 (90) to 10.10 (70) win, with 20 shots each, counts as a 10-point win, not 20. Each team starts the season at 80% of last season's final rating, worth 6 games of results. It tips as well as Margin Rating (70.4% in 2018–2026, one game fewer) with smaller margin errors (25.9 points against 26.2), but doesn't improve the consensus, so it carries no weight yet.
- **Tipping Odds engine:** tips the bookmakers' favourite (the shorter head-to-head price) by the line, using the latest odds `awful update-odds` fetched before the bounce, averaged across bookmakers (from `odds.db`); past seasons use each game's closing odds (from `odds-historical.db`). The odds it used appear beside its name, home price first (e.g. `Tipping Odds  $1.93 v $1.87`), in the CLI and in the web page's "Why did we predict this?" list, with any price of $1.20 or less in bold. Games without odds get no tip from it, and without any odds databases it isn't shown at all. It has no weight in the consensus by default: walk-forward over 2019–2026 it tipped 1,104 of 1,575 right on its own, about as well as the consensus, and giving it weight didn't help.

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
| 7. Engine evaluation (`awful engines`) | Done |
| 8. CLI polish | Done |

All eight CLI milestones are done. Since then awful has gained the premiership ladder (`awful ladder`), four more engines (Elo, Margin Rating, Form and Percentage), retuned consensus weights, a better consensus margin, `awful engines explain`, `awful retune`, the web page (`awful serve`), the static site (`awful static`) published on GitHub Pages at https://awful.michaeldavies.org/, walk-forward scoring, a history of consensus weights and measured ground advantage (`awful grounds`).

Ideas for later are listed under Future Work in [SPEC.md](SPEC.md):

- **F1:** the web page's remaining features: engine scores and changing weights.
- **F9:** publishing awful to PyPI with the 1.0.0 release, so it can be installed with `pip` or `uv tool install`. The name `awful` is already taken there, so it needs another package name.
- **F2, F5:** ways to tip better, such as consensus weights that change through the season. More ideas, and how each will be judged, are in [PLAN.md](PLAN.md).

## Development

All development happens in the project virtualenv:

```sh
uv sync                    # install awful plus dev tools (pytest, ruff)
uv run pytest              # run the test suite
uv run ruff check          # lint
uv run ruff format         # format
uv run pyright             # type-check (the same checks as VS Code's Python extension)
```

The tests never use the network. They run against saved Squiggle responses in `tests/fixtures/squiggle/`. To refresh those (this makes live requests to Squiggle):

```sh
uv run python scripts/capture_fixtures.py 2026 2027
```

To check how the terminal views look, render them to PNG at 60 and 120 columns (uses a copy of your database, never the network, and needs Google Chrome and ImageMagick):

```sh
uv run python scripts/screenshots.py /tmp/awful-shots
```

To check the static site, build it under `/awful/`, serve it locally as GitHub Pages would, check that every round's page and data load, and screenshot it at desktop and phone widths in light and dark (needs Google Chrome; the phone-width shots use macOS's `sips`):

```sh
uv run python scripts/screenshots.py site /tmp/awful-site-shots
```

Project layout:

```
src/awful/
  cli.py        commands: awful, update, round, ladder, calendar, social, engines, consensus, retune, serve, static
  squiggle.py   Squiggle API client
  db.py         SQLite schema, migrations and storage
  sync.py       initial load and incremental updates
  ladder.py     ladder at any round
  queries.py    head-to-head, ground records, streaks, ladder positions
  rounds.py     which round to show
  engines/      prediction framework (base.py) and engines (ladder.py, home_ground.py, streak.py, head_to_head.py, brk.py, travel.py, elo.py, margin_rating.py, form.py, percentage.py)
  venues.py     canonical ground names, time zones, home grounds and travel regions
  evaluation.py replays engines over past games to score them
  render.py     terminal views
  streak_run.py  Streak's running total and free hits, season by season
  gauntlet.py   picks each round's Gauntlet team and plans the rest of the season
  calendar_file.py  tipping reminders as an iCalendar file (awful calendar)
  social/       builds a post of a round's tips, draws its picture (card.py) and sends it (bluesky.py) (awful social)
  roundinfo.py  round data shared by the terminal views and the web page
  web/          the web page (static/) and its read-only JSON API, for awful serve
  static.py     builds the static site (awful static)
```

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first. In short:

- Report bugs and request features in [GitHub issues](https://github.com/mrda/awful/issues).
- Send changes as pull requests, each referencing the issue it resolves (e.g. `Fixes #42`).
- Sign off every commit (`git commit -s`) to certify the [Developer Certificate of Origin](https://developercertificate.org/).
- Contributions are licensed under GPL-2.0-or-later, the same as awful.

## Documentation

- [CONTRIBUTING.md](CONTRIBUTING.md): how to report issues and contribute changes.
- [CHANGELOG.md](CHANGELOG.md): what changed in each version, and why.
- [SPEC.md](SPEC.md): what awful does (requirements, scope and future work).
- [PLAN.md](PLAN.md): how the CLI is being built.
- [CLAUDE.md](CLAUDE.md): project guidelines.
- [PROMPTS.md](PROMPTS.md): the prompts used to develop the project.

## Credits

Fixture and results data comes from [Squiggle](https://squiggle.com.au/), which generously provides a free API for AFL data.

Past betting odds come from [AusSportsBetting](https://www.aussportsbetting.com/data/), for personal use; current odds from [The Odds API](https://the-odds-api.com/).

## License

Copyright (C) 2026 Michael Davies

awful is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 2 of the License, or (at your option) any later version. See [LICENSE](LICENSE) for the full text.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

# awful — Specification

## Purpose

'awful' is a small app for predicting Australian Football League (AFL) game results. There is a CLI and a web app.

## Tech Constraints

- **Engine & CLI:** Python 3 (>= 3.14), managed with uv; all development and dependencies confined to the project virtualenv (`.venv`).
- **Web app:** HTML, CSS and JavaScript.
- **Local storage:** SQLite.
- **Version control:** Git.

## Requirements

_Numbered R1, R2, R3, …_

- **R1 — Initial data load.** If there is no local database, retrieve the last 10 completed seasons of men's AFL game data, plus the current season's played and scheduled games, from a public source (e.g. api.squiggle.com.au) and store it in a local SQLite database.
- **R2 — Incremental update.** If a local database already exists, check the public source for newer data and, if available, add it to the local database. This includes upcoming games, i.e. games scheduled for the current season that have not yet been played. Plain `awful` checks at most once an hour; `awful update` always checks.
- **R3 — Data query APIs.** Provide APIs over the local database to retrieve data useful for tipping predictions. For example:
  - The current premiership table positions of two teams.
  - The head-to-head record between two teams.
  - A team's record at a given ground.
  - A team's win–loss streak up to this point in the season.

  More such queries will be specified later.
- **R4 — Pluggable prediction framework.** Provide a prediction framework with a common API that answers: for these two teams at this ground, who will win? Multiple prediction engines will implement this API (engine functionality to be specified later). Each prediction returns a winner (never a draw), plus an optional confidence and margin. An engine may instead abstain on a game (favour neither team); an abstaining engine is shown as "–" and is left out of that game's consensus.
- **R5 — Current round.** On startup, awful determines the current round (when run during the AFL season) and displays that round's games. When run outside the season:
  - If the next season's fixture is available, display the first round of the next season (the Opening Round, i.e. Round 0, if the fixture has one; otherwise Round 1).
  - Otherwise, display the historical results of the prediction engines.
- **R6 — Round predictions.** For the current round, display the predictions made by each prediction engine:
  - Each game's line shows the consensus prediction (R18).
  - Beneath each game, one indented line per prediction engine shows that engine's name (R17), tip and predicted margin (if any), ordered by consensus weight (R20), heaviest first.
- **R7 — Ladder prediction engine.** The first prediction engine, named **"Ladder"**, tips the team currently higher on the ladder. For the first round of a season (Opening Round, i.e. Round 0, and Round 1), it uses each team's final ladder position from the previous season. A team with no previous-season position (e.g. Tasmania in 2028) ranks last. It also predicts a winning margin per ladder position between the teams, displayed next to the tip. The points per position are derived from historical results for each stage of the season: the first two rounds (last season's ladder), Rounds 2–5, and Round 6 onwards.
- **R8 — Ladder calculation.** Compute the ladder from stored results (4 points for a win, 2 for a draw, ties broken by percentage) so it works offline and for any past round.
- **R9 — Engine evaluation.** Score each engine, and the consensus (using the current weights), by replaying it over every stored completed home-and-away game. Engines only see results from before each game. Report tips, correct tips and accuracy overall and per season, plus the average margin error; a drawn game counts as a correct tip for every engine (standard tipping rules), and an engine that abstains is scored on the games it tipped. These scores are the "historical results" shown in R5 and by `awful engines`.
- **R10 — Current round determination.** The current round is the earliest home-and-away round with unplayed games, using Melbourne time. Once all home-and-away games are played, R5's off-season behaviour applies.
- **R11 — Offline operation.** If the public source is unreachable, use the local data and show a "stale data" notice rather than failing.
- **R12 — Data source etiquette.** Requests to Squiggle send an identifying User-Agent, as Squiggle requests: `awful/<version>`, with contact details appended as `awful/<version> (<contact>)` when the user sets the `AWFUL_CONTACT` environment variable.
- **R13 — Database location.** Store the database in the per-user data folder (`~/.local/share/awful/awful.db`), overridable with a command-line flag.
- **R14 — CLI commands.** Polished terminal output using `rich`. Every command and subcommand accepts `-h` as well as `--help`.
  - `awful` — show the current round and each engine's predictions (R5, R6).
  - `awful update` — fetch new data (R1, R2).
  - `awful round [<year>] <n>` — show a given round (of the current season, or of `<year>`) and its predictions (R16).
  - `awful engines` — show each engine's historical results (R9). `awful engines explain [<engine>]` explains in detail how each engine (or just `<engine>`) works, heaviest consensus weight first, and how the consensus combines them (R18).
  - `awful consensus` — show, set or reset each engine's consensus weight (R20).
  - `awful retune` — search for the consensus weights that tip best (R37).
  - `awful serve` — start the web app (R30).
  - `awful static [<dir>]` — build a static copy of the web app for hosting (R38).
  - `awful ladder [<year> [<round>]]` — show the premiership ladder for `<year>`, by default the current year (R25).
- **R15 — Testing.** pytest, using saved Squiggle responses so tests never hit the network.
- **R16 — Historical rounds.** Display any stored round from history, e.g. `awful round 2021 6` shows Round 6 of 2021, in the same format as a current round. Completed games also show the result (which team won, or a draw, and by how much) and the final scores.
- **R17 — Named engines.** Every prediction engine has a unique, human-readable name (e.g. "Ladder"). The name is used wherever an engine's predictions or results are displayed.
- **R18 — Consensus prediction.** Combine the engines' predictions for a game into a single consensus, using each engine's consensus weight (R20):
  - **Winner:** the team backed by the greater share of engine weight. The game's line shows that share as a percentage (when there's more than one engine).
  - **Margin:** every engine's predicted margin from the home team's point of view (an engine that abstains or predicts no margin counts as 0), averaged by weight over all engines, then scaled and adjusted for the home team by two constants fitted to historical results. If that margin favours the other team, the consensus winner still stands, by 1 point: the margin never changes the tip.
  - **Ties:** if the weight is split evenly, the team whose backers predict the larger average margin wins; failing that, the home team.
- **R19 — Home Ground prediction engine.** An engine named **"Home Ground"** tips the team playing at one of its regular home grounds, by a margin derived from historical home-ground advantage (8 points). Home Grounds: the MCG for Collingwood, Richmond, Melbourne and Hawthorn; Docklands for St Kilda, the Western Bulldogs, North Melbourne, Essendon and Carlton; each other club's main ground. Secondary grounds such as Marrara, Manuka, Traeger Park, Bellerive, Eureka and York Park don't count. Special cases:
  - **Shared ground** (the venue is home to both teams, e.g. Collingwood v Richmond at the MCG): tip the listed home team, at half the usual margin.
  - **Neutral ground** (the venue is home to neither team, e.g. Adelaide v Melbourne in Darwin): tip the listed home team, by 1 point.
- **R20 — Consensus weights.** Each engine has a consensus weight: the percentage of the decision it accounts for. Weights total 100%.
  - **Defaults:** Margin Rating 25%, Elo 12%, Home Ground 10%, Streak 10%, Head to Head 10%, Travel 9%, Break 8%, Percentage 7%, Form 6%, Ladder 3%. These were chosen by replaying all ten engines over 2017–2026 (R9) with every engine at least 3%, averaging the best few combinations found so the weights aren't fitted to noise: they tipped 70.2% correctly, against 69.2% for the previous defaults, and 69.9% when tuned on nine seasons and tested on the tenth.
  - **`awful consensus`** displays each engine's weight, and whether it is the default or the user's own.
  - **`awful consensus set ENGINE=PERCENT...`** changes weights (e.g. `awful consensus set "Ladder=70" "Home Ground=30"`) and persists them in the local database. Engines not mentioned are scaled proportionally so the total stays 100%; an explicit set that doesn't total 100% is rejected.
  - **`awful consensus reset`** restores the defaults.
- **R21 — Streak prediction engine.** An engine named **"Streak"** scores each team by its current run of results this season going into the round: +1 per consecutive win, or −1 per consecutive loss (0 after a draw or before its first game). It tips the team with the higher score. Its predicted margin is a fixed number of points per point of difference, derived from historical results. If the scores are level, it tips the listed home team by 1 point.
- **R22 — Head to Head prediction engine.** An engine named **"Head to Head"** tips the team with the better record against its opponent across all stored meetings (finals included), weighting recent meetings more heavily: a meeting's weight halves for every year since it was played. Its predicted margin is half the weighted average margin of those meetings (at least 1 point). With no meetings, or an exactly even record, it tips the listed home team by 1 point.
- **R23 — Break prediction engine.** An engine named **"Break"** tips the team that has had the longer break since its last game, counted in days. A team's first game of the season counts as 10 days' rest, so in the first round every team is equally rested. The margin grows with the difference in rest by a small number of points per day, derived from historical results (rest barely predicts the margin, so margins are small); a bye counts only as extra days. If both teams have had the same rest, Break gives no tip and is left out of the consensus (shown as "–", as Travel is when both teams are local).
- **R24 — Travel prediction engine.** An engine named **"Travel"** tips the team that doesn't have to travel. Each team has a home region (e.g. Victoria for Collingwood, South Australia for Adelaide) and each ground a region; a team travels when the ground is outside its home region. For example, Adelaide v Collingwood at Adelaide Oval tips Adelaide.
  - **Margin:** 8 points (the historical advantage of not travelling), increased when the local team is used to travelling and the visitor isn't, measured by the share of each team's games in the past year played outside its home region.
  - **Both local** (e.g. North Melbourne v Essendon at Docklands) or **both travelling** (e.g. Sydney v West Coast in Darwin): the engine abstains.
- **R25 — Premiership table.** `awful ladder [<year> [<round>]]` shows the premiership ladder (ladder, R8) for `<year>` (default: the current year, in Melbourne time) as it stood after `<round>`. Without `<round>`, it shows the table at the end of the home-and-away season; if the season is still in progress, the table after the latest results, noting how many games are still to play. If the season hasn't started, it shows the previous season's final table instead (e.g. `awful ladder 2027` before the 2027 season shows the final 2026 table), noting that the season is yet to start. Each team's row shows its position, games played, wins, losses, draws, points for and against, percentage and premiership points. Finals don't affect the table.
- **R26 — Elo prediction engine.** An engine named **"Elo"** rates every team from its stored results (finals included), starting at 1500. After each game both ratings move by K × (result − expected result), where the result is scaled by the margin (a bigger win counts for more) and the expected result comes from the rating difference, so upsets move ratings most. The rating difference is adjusted for the ground: a bonus for playing at your home ground against a team that isn't, and for playing in your home region against a team that has travelled. Between seasons ratings regress part of the way back to 1500. It tips the higher-rated team after the ground adjustment, with a margin proportional to the adjusted difference and a confidence from the expected result; level ratings tip the listed home team by 1 point. Its constants are derived from historical results.
- **R27 — Margin Rating prediction engine.** An engine named **"Margin Rating"** gives every team a rating in points such that, for this season's completed games before the one being tipped (finals included), the home team's rating minus the away team's plus a ground adjustment best explains each margin (least squares). The ground adjustment is a bonus for playing at your home ground against a team that isn't, and for playing in your home region against a team that has travelled. Each rating is also pulled towards a starting value (a share of the team's final rating last season) with the weight of a fixed number of games, so early-season ratings are sensible. It tips the team with the higher rating after the ground adjustment, by the difference; level ratings tip the listed home team by 1 point. Its constants are derived from historical results.
- **R28 — Form prediction engine.** An engine named **"Form"** averages each team's margin over its last 8 completed games before the one being tipped (across seasons, finals included), and tips the team with the better average. Its predicted margin is a share of the difference between the two averages, derived from historical results. With no games to go on, or level form, it tips the listed home team by 1 point.
- **R29 — Percentage prediction engine.** An engine named **"Percentage"** tips the team with the higher percentage (points for as a percentage of points against) from this season's completed home-and-away games before the one being tipped. Last season's scoring is added in, as a fixed number of games' worth at each team's average for and against, so early-season percentages aren't decided by a single result. Its predicted margin is proportional to the difference in percentage, derived from historical results. With nothing to go on, or level percentages, it tips the listed home team by 1 point.
- **R30 — Web app.** `awful serve` starts a local web server, written in Python, that serves a web front end over the same local database as the CLI. The CLI is unchanged. The web app is read-only (it never changes consensus weights or downloads data; `awful update` still does that), listens on `127.0.0.1` by default (`--open` also opens the page in the browser once it's running), and loads nothing from outside the machine: scripts, styles and images are bundled, and text uses the system's own fonts.
- **R31 — Choosing a round.** The page has a year drop-down (stored seasons) and a round drop-down (that year's home-and-away rounds by name, e.g. "Opening Round", "Round 6"), plus previous/next round buttons. It opens on the round plain `awful` would show (R5). The chosen year and round are part of the page's URL, so a round can be bookmarked or shared and the browser's back button works.
- **R32 — Upcoming games.** Each game is a card showing the date and start time in the ground's local time, both teams (each with a circular badge of vertical stripes in the club's colours; no club logos or initials), the ground, and the consensus tip with its margin and share of weight (R18). Each engine's own tip and margin are tucked into a collapsed, expandable section on the card, heaviest consensus weight first, with "–" for an engine that abstains. Hovering over (or focusing) an engine's name shows the same explanation as `awful engines explain <engine>`.
- **R33 — Played games.** Played games use the same cards, adding the final score, the result, and a tick (✓) or cross (✗) for the consensus and for each engine in the expandable section (draws count as correct). A round with played games shows how many tips the consensus and each engine got right, as the CLI does (R16). A game in progress shows its live score and no tick or cross.
- **R34 — Look and feel.** The web app looks modern, fun and a little whimsical, while staying easy to read. It works on desktop and mobile, follows the system's light or dark setting, can be used by keyboard and screen reader, respects "reduce motion", and has careful loading, empty and error states.
- **R35 — Round score.** The top of the page shows how many tips the consensus got right in the selected round, e.g. "awful got 7 of 9 right! 77%". It counts completed games only (draws count as correct). A round still in play is labelled "so far", and a round with no results yet says so rather than showing 0 of 0. Below the last game, a line names the teams with a home-and-away game in the season but none in this round ("Teams that didn't play this round: …"), so a club joining later appears only once it has fixtures. Finals show no such line.
- **R37 — Retune.** `awful retune` searches for the consensus weights (R20) that tip best over every stored completed home-and-away game, using the same engines, vote and margin rules as the consensus (R18). Candidates are whole percentages totalling 100, each at least a minimum (`--min`, default 3, never below 1). The best candidate has the most correct tips (draws count as correct); candidates with the same number of correct tips are ranked by the smaller mean margin error, so margin never outweighs a correct tip. It searches by hill-climbing from the current weights, equal weights and `--restarts` random starts (default 20, from `--seed`, default 0, which is printed with the results so a run can be repeated). It reports the best weights next to the current ones, how each scores over every game, and a held-out check: for each season, weights are tuned on the other seasons and scored on that season, alongside the current and equal weights, with a plain statement of whether retuning beat the current weights on seasons it hadn't seen. Nothing is saved unless `--apply` is given, which stores the best weights exactly as `awful consensus set` does. It never changes the margin constants or the engines' own constants.
- **R36 — Ladder.** A ladder button in the masthead (a ladder picture and the word "Ladder") opens a pop-up with the premiership ladder, the same information as `awful ladder`, as it stood after the selected round. Its heading gives the season and the label "after Round N", with how many games are still to play. It is read-only, offline, and closes with Escape, the close button or a click outside it.
- **R38 — Static site.** `awful static [<dir>]` builds a static copy of the web app (R31–R36) as plain HTML, CSS, JavaScript and JSON files in `<dir>` (default `./site`), for hosting on any static web host such as GitHub Pages. It needs no server-side code and loads nothing from outside the site.
  - **Content:** every home-and-away round of every stored season, including the current season's upcoming rounds, has its own page at `<year>/<round>/`. Each shows the same games, consensus, engine tips and explanations, round score, tally and ladder as `awful serve`, using the consensus weights in the database at build time. The site opens on the round plain `awful` would show at build time (R5) and says when it was built. A game in progress at build time shows its score at that moment. Unknown addresses get a friendly "not found" page with a way back to the current round.
  - **Base URL:** `--base-url` sets the path the site is served under (default `/`; e.g. `/awful/` for a GitHub Pages project site), so links, assets and round addresses work there.
  - **Safety:** like `awful serve`, it never downloads data or changes the database, and a missing or out-of-date database gets the same friendly error. It builds into a temporary folder and replaces `<dir>` only when the build succeeds. It only replaces a folder that is empty or was made by `awful static` (it leaves a marker file), so pointing it at the wrong folder can't delete anything else.
  - **Repeatable:** the same database always produces the same files, apart from the build time, so rebuilds give small, clean diffs.

**Delivery:** The CLI is built first; the web app is future work (F1).

## Out of Scope

_Numbered O1, O2, O3, …_

- **O1** — AFLW.
- **O2** — User accounts.
- **O3** — Tipping competitions.
- **O4** — Betting odds.
- **O5** — Finals.

## Future Work

> Ideas under consideration for later. **Not to be implemented yet.**

_Numbered F1, F2, F3, …_

- **F1 — Web app.** A web front end (HTML, CSS, JavaScript) offering the CLI's functionality. A first, limited version is now specified as R30–R35; the rest (the premiership table, engine scores and explanations, changing weights) stays future work.
- **F2 — Season-stage consensus weights.** Separate consensus weights for the early, middle and late season: engines that carry last season over (Elo, Ladder) know most in the first rounds, while this season's results (Margin Rating, Percentage, Form) should dominate later.
- **F3 — Scoring Shots prediction engine.** Rate teams on scoring shots (goals plus behinds) created and conceded rather than final scores, since kicking accuracy is largely luck. Could also feed Elo and Margin Rating. Needs goals and behinds stored, so a schema migration and a re-download of every season.
- **F4 — Ground-specific home advantage.** Measure each club's advantage at each of its home grounds (e.g. Geelong at Kardinia Park) instead of a flat bonus, for Home Ground, Elo and Margin Rating.
- **F5 — Expected Wins prediction engine.** Estimate how many games each team "should" have won from its points for and against, and tip the team whose ladder position understates its scoring (the unlucky team).
- **F6 — Ground Record prediction engine.** Tip on each team's record at this particular ground. Samples are small, so it needs shrinking towards an overall average.
- **F7 — Held-out evaluation.** Hold out a season (or treat each new season as it's played) when tuning engine constants and consensus weights, so reported accuracy isn't flattered by tuning on the same games it's scored on.
- **F8 — Hosting.** Publish the static site (R38) on GitHub Pages, rebuilt by a scheduled GitHub Action (`awful update`, then `awful static`) weekly during the season. Planned as the last milestone of the static-site plan (S7); to be specified then, including where the Action's database (and so the consensus weights) comes from.

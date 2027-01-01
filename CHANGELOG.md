# Changelog

Each version of awful, newest first, with the reason for the change.

| Version | Date       | Why                                                                                                                 |
| ------- | ---------- | ------------------------------------------------------------------------------------------------------------------- |
| 0.99.34 | 2027-01-01 | Move the public site to https://awful.michaeldavies.org/, and link to it from social posts and their pictures.      |
| 0.99.33 | 2026-12-31 | Count the public site's page views with GoatCounter: awful static --goatcounter, used by the publishing workflow.   |
| 0.99.32 | 2026-12-30 | awful gauntlet takes a year alone, showing the round it's up to; other commands given only a year ask for a round.  |
| 0.99.31 | 2026-12-30 | Gauntlet: a team to win each round, each used once, with a plan for the season; awful gauntlet and a web pop-up.    |
| 0.99.30 | 2026-12-30 | Stop the page scrolling sideways on phones; awful social predict can post a started round with --force.             |
| 0.99.29 | 2026-12-30 | Streak: a running total, free hits after a wrong tip, round buttons and a $1.20 limit; best streak each season.     |
| 0.99.28 | 2026-12-30 | Mark played tips by hand, on the web and in awful social score; post with --post, replacing awful social post.      |
| 0.99.27 | 2026-12-30 | awful social: preview a round's tips as a post with a picture card, and post it to Bluesky.                         |
| 0.99.26 | 2026-12-30 | awful calendar: a calendar file of tipping reminders, 8am on the workday before each round, for Google Calendar.    |
| 0.99.25 | 2026-12-30 | Show the best tipper each season beside awful's record, on the web and in awful results; worst season in red.       |
| 0.99.24 | 2026-12-30 | Say teams with a bye "won't play" until the round is finished, not "didn't play".                                   |
| 0.99.23 | 2026-12-30 | Add five footy loading lines, and stop the page scrolling sideways on narrow phones.                                |
| 0.99.22 | 2026-12-30 | Fix 25 smaller bugs, so the terminal and page round alike, open pages notice updates and team names match.          |
| 0.99.21 | 2026-12-30 | Fix 15 bugs, including cut-off tips with odds, the page's off-season start and the phone scoreboard.                |
| 0.99.20 | 2026-12-29 | A little extra polish for the web page's scoreboard.                                                                |
| 0.99.19 | 2026-12-29 | Fix 20 bugs, including an empty Squiggle answer wiping a season, and make first-run setup reliable.                 |
| 0.99.18 | 2026-12-22 | Only awful update contacts Squiggle; plain awful says when the data was last updated.                               |
| 0.99.17 | 2026-12-22 | Streak says when a round has no odds yet (and to run awful update-odds); CLI names a missing ROUND.                 |
| 0.99.16 | 2026-12-22 | Updated dependencies to keep things secure: starlette, uvicorn, typer, idna, markdown-it-py, ruff.                  |
| 0.99.15 | 2026-12-22 | Streak, on the web and as awful streak: a round's safest games (100% sure; or 90%+ at $1.35).                       |
| 0.99.14 | 2026-12-22 | Hide Tipping Odds without odds; README explains adding odds locally, and never publishing them.                     |
| 0.99.13 | 2026-12-22 | Betting odds (awful update-odds) and a Tipping Odds engine, with its odds shown beside its name.                    |
| 0.99.12 | 2026-12-21 | Team Results: one team's season, round by round, in the web menu and as awful team.                                 |
| 0.99.11 | 2026-12-21 | Ladder ranks teams by premiership points only, ignoring percentage.                                                 |
| 0.99.10 | 2026-12-21 | Form uses its last 12 games, not 8.                                                                                 |
| 0.99.9  | 2026-12-20 | Retuning counts recent seasons more: a season counts half as much as one 3 seasons more recent.                     |
| 0.99.8  | 2026-12-20 | Minor web cleanups.                                                                                                 |
| 0.99.7  | 2026-12-20 | Style goals.behinds like the points, move engine explanations to Consensus Weights, and set new weights.            |
| 0.99.6  | 2026-12-20 | Show scores as goals.behinds (points), and add the Scoring Shots engine (0% weight for now).                        |
| 0.99.5  | 2026-12-20 | Colour the Consensus Weights pop-up's Unassigned pill and reset button green.                                       |
| 0.99.4  | 2026-12-20 | Add a rainbow Randomise! button to the Consensus Weights pop-up.                                                    |
| 0.99.3  | 2026-12-20 | Add a team pop-up, your own consensus weights on the web, a header menu, and the Ground Advantage engine (off).     |
| 0.99.2  | 2026-12-19 | Predict `awful ladder` like the web Ladder pop-up, and let the pop-up be resized on wider screens.                  |
| 0.99.1  | 2026-12-19 | Hold the first-load football long enough to read its quip, and hide a little something for those who know the code. |
| 0.99.0  | 2026-12-18 | Add contributor guidelines and this changelog; stay before 1.0.0 until the 2027 season is under way.                |
| 0.8.0   | 2026-12-18 | Polish the tipping results pop-up: graded bars, a Best Team column, and outlined team badges.                       |
| 0.7.1   | 2026-12-18 | Add a tooltip to the scoreboard linking to the Adelaide Oval.                                                       |
| 0.7.0   | 2026-12-18 | Draw the round score as an Adelaide Oval-style scoreboard.                                                          |
| 0.6.0   | 2026-12-18 | Add a light/dark theme switch, header tooltips and fuller team names on the web.                                    |
| 0.5.4   | 2026-12-18 | Link the brand to the current round, and GitHub from the footer.                                                    |
| 0.5.3   | 2026-12-18 | Publish the site only for a new version or a changed database.                                                      |
| 0.5.2   | 2026-12-17 | Test `awful results` part-way through a season.                                                                     |
| 0.5.1   | 2026-12-17 | Stop publishing the site on an in-season schedule.                                                                  |
| 0.5.0   | 2026-12-17 | Add `awful results`: awful's tipping record, season by season, on the CLI and the web.                              |
| 0.4.1   | 2026-12-17 | Add a copyright and version footer to the web page, `-v` for `--version`, and require `AWFUL_USER` to download.     |
| 0.4.0   | 2026-12-17 | Score the consensus walk-forward, use the weights in force each round, and learn ground advantage.                  |
| 0.3.0   | 2026-12-16 | Add the web app (`awful serve`), the web ladder, and the static site published to GitHub Pages.                     |
| 0.2.0   | 2026-12-08 | Complete the CLI: Squiggle sync, ladder, round views, ten prediction engines and the consensus.                     |
| 0.1.0   | 2026-12-08 | Initial project scaffold.                                                                                           |

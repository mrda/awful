# Alternative data sources for awful

Notes from an investigation in December 2026 into backup sources of AFL fixtures and results, written for whoever (human or AI) picks this up next. Nothing here is a commitment; it records what was tried, what was found, and what's still unverified.

## Why look

awful gets everything from [Squiggle](https://api.squiggle.com.au/): it's free, needs no key, and has fixtures, results, live scores and history back to 1897. But it's a single, volunteer-run source. If it goes away or is unreachable during the season, awful can't update. A backup would ideally let `awful update` carry on unchanged.

### Squiggle blocked automated updates from GitHub

There's also a more pressing reason. The GitHub Pages deployment originally ran `awful update` as part of each build, so the published site would refresh itself with the latest fixtures and results. That worked exactly once. On the next build, Squiggle refused the request: it had blocked the IP address the build ran from.

We don't know exactly which rule was tripped. GitHub's build machines are shared, so the address may already have had a poor reputation from other users' traffic. Or Squiggle may simply not want requests from cloud build servers. Either way, the message was clear, and the build now publishes from the database committed to the repository instead of downloading anything.

awful should be a good citizen of every service it uses. That means:

- **Respect each provider's fair-use expectations and terms and conditions,** including the ones that are implied rather than written down. Squiggle is run by a volunteer and offered free; a block is a request to stop, not a problem to engineer around.
- **Never try to get around a block,** for example by changing IP address, rotating User-Agents or routing requests through other servers. If a provider says no, the answer is to use something else or ask permission.
- **Keep requests few and identifiable:** cache responses, don't re-fetch what hasn't changed, and say who's asking (awful sends `awful/<version> (<email>)` to Squiggle, using the address from `AWFUL_USER`).

This leaves a real gap **during the season**. Updating by hand from a personal machine (`awful update`, then committing `data/awful.db`) keeps working, but the published site only refreshes as often as someone remembers to do it. Automated in-season updates need a source whose terms actually allow requests from a build server, probably one with an API key that ties requests to an account rather than an IP address. That's the main thing to look for in the sources below.

## What a source must provide

To stand in for Squiggle, a source needs:

- **Teams:** the 18 clubs, mapped onto Squiggle's team ids (1–18) and names, which the database and engines use.
- **The current season's fixture,** including games not yet played (with grounds and kickoff times), and the next season's fixture once it's released.
- **Results:** final scores for every game, and ideally progress for games in play.
- **Rounds and finals:** round numbers and names (Opening Round, Round N, Finals Week 1, Semi-Finals, Preliminary Finals, Grand Final), and which games are finals.
- **Grounds,** mapped onto awful's ground names (`venues.canonical`). The Home Ground and Travel engines and `awful grounds` depend on them.
- **History:** the last 10 completed seasons (`HISTORY_SEASONS`), which the engines learn from. History matters less for a backup: it's already stored locally, and completed seasons are never re-fetched.

The most important of these for a backup is the **current season**: that's what Squiggle being down would actually cost.

## How sources plug in

The `api-sports-data` branch (pushed, not merged) adds a small interface in `src/awful/sources.py`:

- A `DataSource` protocol: `name`, `teams()`, `games(year)` and `close()`, returning Squiggle's own `Team` and `Game` types.
- `SourceError` for failures, and `SeasonUnavailable` for a season the source can't supply (e.g. not on the account's plan). Sync skips and reports those seasons rather than stopping.
- A global `--source` option on the CLI (`squiggle` by default, or `apisports`).

A new source is a module that maps its responses onto `Team` and `Game`, plus an entry in `--source`. Game ids should be offset so they can't clash with Squiggle's (API-Sports uses `GAME_ID_OFFSET = 10_000_000`).

The best way to check a new source is the one used for API-Sports: map a few completed seasons, then compare them game by game with the Squiggle data already in `data/awful.db`, matching on (round, home team, away team) and checking scores, winners, round names, finals, grounds and kickoff times.

## Sources considered

### API-Sports (built, on the `api-sports-data` branch)

[API-Sports' AFL API](https://api-sports.io/documentation/afl/v1): a commercial API with a free tier of 100 requests a day. It needs a key, read from `APISPORTS_KEY` (`APISPORTS-KEY` is also read, but shells can't set names with hyphens).

**Result:** works, but the **free plan only covers 2022–2024**. It refuses the current season and the next fixture, so on the free plan it can't do the one job a backup is for. A paid plan would cover the current season; that hasn't been tested.

Checked against Squiggle for 2022–2024: all 639 games match on round, teams, scores, winner and finals placing, once these quirks are handled:

- **Finals labels are unreliable:** missing in 2022, every game "Regular Season" in 2023, and "Postseason"/"Post Season" in 2024 with Finals Week 1 and the semis merged into one week. awful takes labelled post-season games if there are any, otherwise the last nine games of a finished season, and assigns finals weeks in kickoff order. Qualifying finals (code 3) are told from elimination finals (code 2) by the top four of the home-and-away ladder.
- **Kickoff times:** 2022–2023 times are labelled UTC but are really Melbourne clock time. awful detects this (most "UTC" hours fall in the evening) and corrects it. Four games still disagree with Squiggle by 10 minutes to 4 hours; these are errors in API-Sports' data.
- **Duplicates:** 2024 includes 72 "cancelled" copies of real games. Cancelled, abandoned and similar statuses are dropped.
- **Missing data:** no rounds and no grounds at all for 2022. Grounds are stored blank, so ground-based engines treat those games as neutral.
- **Errors arrive as HTTP 200** with an `errors` object; a `plan` error means the season isn't covered.
- **Etiquette:** a full update is one request for the teams plus one per season (about 13). `/status` doesn't count against the daily limit. The official documentation page refuses automated fetches.

### TheSportsDB (not tried)

[TheSportsDB](https://www.thesportsdb.com/season/4456-australian-afl/2026&view=2) is a community sports database with a proper API and a published free key (`123` in its own docs at the time; some sites cite `3`). The AFL is league 4456 and the 2026 season is listed.

**Unverified concern:** a third-party integration says full AFL coverage needs a premium key, and that the free tier is limited to about 5 events per league per day. If so, the free tier is too thin to be a backup. Worth a handful of test requests to find out. Its documentation is at [thesportsdb.com/documentation](https://www.thesportsdb.com/documentation).

### The AFL's own data feed, as used by fitzRoy (not tried)

[fitzRoy](https://github.com/jimmyday12/fitzRoy) is an MIT-licensed R package for AFL data. It isn't a source itself: it wraps the AFL's website feed, AFL Tables, FootyWire, Squiggle and Fryzigg (player stats). Calling it from awful would mean installing R and running R scripts, outside the project's virtual environment, so it's not a good fit. But its code is a good guide to how each underlying source works.

Its default source for current fixtures and results is the feed behind afl.com.au. fitzRoy fetches a token from the AFL website and then calls the same endpoints the site uses. This is the most authoritative and most current free data, often ahead of other sources for fixtures. The concerns:

- It's undocumented and can change without notice.
- Its terms of use probably don't allow this kind of use. Check with the AFL, or accept the risk knowingly, before relying on it in a public tool.

If this is pursued, write it in Python following fitzRoy's approach rather than depending on R.

### ESPN's undocumented API (not tried)

ESPN's website uses a JSON API (pattern `site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard`) that needs no key, and AFL is reportedly among its sports. The exact AFL path wasn't confirmed. It has [no documentation and no guarantees](https://zuplo.com/blog/2024/10/01/espn-hidden-api-guide), and can break at any time.

### AFL Tables and FootyWire (not tried)

Long-running results websites ([afltables.com](https://afltables.com/afl/afl_index.html), [footywire.com](https://www.footywire.com/)) that update during the season. There's no API, so this means scraping web pages: fragile, and needing care to stay polite (few requests, caching, an identifying User-Agent). AFL Tables has complete history and is a reasonable emergency fallback for results, but is weaker for future fixtures.

### Paid sources

- [Champion Data](https://docs.api.afl.championdata.com/api/): the AFL's official statistics provider. Commercial.
- [Sportradar](https://developer.sportradar.com/aussie-rules-football/reference): commercial, with trial keys.
- API-Sports' paid plans (above).

## Summary

| Source | Free | Current season | Key | Stability | Status |
|---|---|---|---|---|---|
| Squiggle | Yes | Yes | No | Good, but one volunteer-run source | Default |
| API-Sports | 100 requests a day | Paid plans only | Yes | Documented API, messy data | Built on `api-sports-data` |
| TheSportsDB | Limited free tier | Listed; free coverage unclear | Free key | Documented API | Not tried |
| AFL feed (via fitzRoy) | Yes | Yes, the most current | Token from website | Undocumented; terms unclear | Not tried |
| ESPN | Yes | Reportedly | No | Undocumented | Not tried |
| AFL Tables / FootyWire | Yes | Results yes, fixtures weaker | No | Scraping | Not tried |

## Suggested next steps

0. **Consider asking Squiggle.** The simplest fix for the GitHub block may be to ask Squiggle's maintainer whether a scheduled build (say, a few requests after each round) would be acceptable, and if so how they'd like it identified. Only do this with the maintainer's agreement; don't re-enable automated updates otherwise.
1. **Test TheSportsDB's free key** with a few requests (cache every response, as was done for API-Sports in `.apisports-cache/`). If the free tier gives the whole 2026 season, it's the best free backup: a documented API that fits the `DataSource` interface.
2. **If not, decide on the AFL feed.** It's the best data, but needs a decision about the terms-of-use risk before any code is written.
3. **AFL Tables** is the fallback for results only if neither works out.
4. **Merging `api-sports-data`** is useful even without a good free backup: the `--source` interface is what any new source would build on. Expect small conflicts in `.gitignore` and the CLI, since `main` has moved on (`AWFUL_USER`).

# Design decisions

Newest last. ADR-001 to ADR-010 belong to WeScout, the earlier tool, and are in the git history.

## ADR-011: Only openly licensed data, even though it is old

*Partly replaced by ADR-018: the model is still built on this data, but the site shows current players.*

**Chosen:** the 2017/18 Wyscout dataset (CC BY 4.0), openfootball and Wikidata (CC0).
**Rejected:** scraped sources, Kaggle copies of them, StatsBomb open data, API-Football.
See [data-sources.md](data-sources.md).
**Why:** the tool is public. A current season without the right to publish it would put the whole project
at risk. The cost is that built-in advice is about 2017/18, and the app says so on its first screen.

## ADR-012: "Any team" means the user's own file

**Chosen:** a CSV read in the browser and rated against the other players in it.
**Rejected:** fetching current squads from an API or from Wikidata.
**Why:** Wikidata has squads but no performance data, so it cannot say who improves a team. A file keeps the
licence between the user and their provider. Because players are compared only with others in the same file,
differences between providers' definitions cancel out. On a league the model never saw this keeps most of the
accuracy (0.33 against 0.39).

## ADR-013: A static site with the engine in TypeScript

**Chosen:** precomputed JSON, no server; the engine runs in the browser and the backtest imports the same file.
**Rejected:** the previous FastAPI + DuckDB service; an engine in Python with a port to TypeScript.
**Why:** hosting is free, users' files never leave their machine, and there is one implementation, so the
backtest measures exactly what users see.

## ADR-014: Defensive value is left out of ratings

**Why:** it did not repeat between halves of the season (r = 0.001). Showing it would dress noise as insight.
Duels, interceptions and headers still describe *style*.

## ADR-015: Probabilities instead of a verdict alone

**Chosen:** "81% likely to be better than X", from ratings with uncertainty, checked for calibration.
**Rejected:** a single 0-100 player rating.
**Why:** few minutes should make the advice less sure, and users can check a probability.

## ADR-016: No badges, no photos

**Chosen:** a shape drawn from the team's playing style, in the club's colour where Wikidata has one.
**Why:** badges are trademarks and photos have owners. The shape also carries information: a candidate's
style is drawn over it.

## ADR-017: The unflattering results are published

**Chosen:** the app shows that agreement with real signings is modest and that the sell advice does not
predict departures.
**Why:** the tool gives opinions about real people's jobs. Users need to know how much weight they can bear.

## ADR-018: Current players from Highlightly, one request per match

**Chosen:** box scores and line-ups from Highlightly, rated by the eight-stat model trained on the open data.
**Rejected:** scraping; API-Football (no right to publish, free plan stops at 2024); Sportmonks (no storage without
consent); TheStatsAPI (allowed, but $50 a month and a request per player).
**Why:** its terms allow storing and showing the data. A finished match never changes, so it is fetched once. Six
leagues play about 60 matches a week, or about 120 requests with line-ups, against 700 on the free plan.
**Cost:** the first fill needs about 2,700 requests for a full year. Leagues are
filled one after the other to 8 matches per club, Brazil first, so the first one is there on the first day of the free
plan and complete to 8 matches on the second. Then all of them go further back together.

## ADR-019: Twelve rolling months, not "this season"

**Why:** Brazil plays February to December and Europe August to May. A window avoids an empty app every time a
season starts, and always gives players a full year of minutes.

## ADR-020: Leagues on one scale

**Chosen:** a league that is one goal per match stronger adds 1/11 goal to each player. Gaps come from Champions
League, Europa League and Club World Cup results.
**Why:** a rating inside a league says nothing about another league. Few matches connect Brazil with Europe, so that
gap is shrunk towards zero and is probably understated. Open data cannot test this step.

## ADR-021: Ages from Wikidata, looked up by full name

**Chosen:** search footballers by the full name in the box score. A person counts only when the match is
unambiguous; the player's club decides between namesakes. Otherwise the age stays unknown.
**Rejected:** Wikidata's squad lists. They are often years out of date: on the first real Brazilian matches they
gave an age to 66 of 420 players. The provider's own profiles: see ADR-018 and `data-sources.md`.
**Result:** 170 of 227 Brazilian regulars (75%) on 44 matches from November and December 2026. The matches were not
checked by hand, so precision is unmeasured.

## ADR-022: Show a league from 4 matches, with limits that scale

**Chosen:** minutes limits (900 to be suggested, 600 to count as cover) shrink in proportion while less than about
20 matches of a league are loaded. A league appears from 4 matches per club with an "early" label until 12.
Goalkeepers stay unrated until 8.
**Rejected:** the first version, which waited for 8 matches but kept the 900-minute limit. Eight matches are 720
minutes, so no club would have had a single suggestion.
**Why:** see `evaluation.md`, section 5: outfield ratings already carry a signal after 4 matches, goalkeepers' do not.

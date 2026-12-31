# Design decisions

Newest last. ADR-001 to ADR-010 belong to WeScout, the earlier tool, and are in the git history.

## ADR-011: Only openly licensed data, even though it is old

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

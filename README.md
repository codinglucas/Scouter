# Scouter

**Who should your club sign, and who should it sell?** Pick a team and Scouter finds its weak positions,
suggests players who fit and would improve it, and reviews the squad for sales. It is free, needs no
account, and is refreshed every day.

![A signing suggestion for Marseille: the player's style drawn over the team's, with opinions on improvement, team fit and league fit](docs/sign.jpg)

## What it does

- **Current players** of the Brasileirão, Premier League, La Liga, Serie A, Bundesliga and Ligue 1, over the last
  12 months. The open 2017/18 season stays available as an archive.
- **Any other team:** [load a CSV](#your-own-data) of any league and season, or build a squad by hand.
- **Signings**, for one position or anywhere, with an opinion on each: does the player improve you, fit how
  the team plays, and fit the league? Filter by age and league, and choose *win now*, *balanced* or *build*.
- **Sales:** who to sell, who to listen to offers for, who to keep, and why.
- **Try it:** add or remove players and see the advice change.

Every source is used within its licence or terms: [what was checked](docs/data-sources.md).

## How it works

```mermaid
flowchart LR
    W["Wyscout events 2017/18<br/>CC BY 4.0"] --> E["Parse<br/>2.9M actions"]
    E --> V["Action values<br/>gradient boosting"]
    V --> R["Player ratings<br/>shrinkage per skill"]
    O["openfootball<br/>CC0"] --> S["Club and league strength<br/>ridge regression"] --> R
    R --> J["Static JSON"]
    J --> T["Engine in TypeScript<br/>needs, fit, upgrades, sales"]
    H["Highlightly API<br/>new matches, daily"] --> L["Current ratings<br/>eight-stat model"]
    R --> L --> J
    C["Your CSV<br/>stays in the browser"] --> T
    T --> A["Web app"]
    K["Wikidata transfers<br/>CC0"] --> B["Backtest"]
    T --> B
```

1. **Action values.** Two classifiers estimate the chance of scoring and conceding within ten actions. An
   action is worth the change it causes (the idea behind [VAEP](https://doi.org/10.1145/3292500.3330758)).
2. **Ratings.** Passing, carrying, chances, finishing and saves are rated apart, against others in the
   position. Each is pulled towards average according to how many minutes it takes to become reliable, and
   part of the credit goes to the club.
3. **Advice.** The engine compares starters with the league's regulars, candidates with the player they
   would replace, and playing styles with the team and league.

## Does it work?

Everything is fitted on earlier matches and tested on later ones, against simple baselines.

| Question | Baseline | Scouter |
|---|---|---|
| Do first-half ratings predict the second half? (correlation inside each position, 1,324 players) | goals + assists 0.17, raw value 0.28 | **0.39** |
| Same, using only eight basic stats on a league it never saw (your own file) | goals + assists 0.17 | **0.33** |
| Players who changed club mid-season: error at the new club (40 players) | position average 0.215, raw value 0.288 | **0.196** |
| When it says "74% likely to be better", how often is that true? | | **75%** |
| Where do real summer 2018 signings rank among ~236 candidates? (171 signings, 50% is guessing) | highest rating 53% | **56%** ± 4 |
| Does the sell score pick out who really left? (AUC, 0.5 is guessing) | fewest minutes 0.53 | 0.51 |

Read the last two rows honestly: agreement with real clubs is only a little better than chance, and the sell
advice does **not** predict departures. Clubs also weigh money, contracts and people, which no open data
has. Method, caveats and what was tried are in [docs/evaluation.md](docs/evaluation.md).

**Known limits:** defending is barely measured, work off the ball is not measured at all, and there are no
fees, wages or injuries.

## Your own data

One row per player, one provider per file, and the whole league, not only your team.

| Columns | |
|---|---|
| Required | `name`, `team`, `position` (GK, CB, LB, RB, DM, CM, AM, LW, RW, ST), `minutes` |
| For ratings (season totals) | `goals`, `assists`, `shots`, `key_passes`, `passes`, `dribbles`, `tackles`, `interceptions` |
| Optional | `league`, `age`, `crosses`, `aerials` |

Common English and Portuguese header names work, with commas, semicolons or tabs. The app has a template to
download. The file is never uploaded. Only load data you have the right to use.

## Run it

For current players, get a free key at [highlightly.net](https://highlightly.net/login) and put
`HIGHLIGHTLY_API_KEY=...` in `.env`. Without a key the app shows the 2017/18 archive.

Needs [uv](https://docs.astral.sh/uv/) and Node 24 or later.

```bash
uv sync
uv run python -m scouter        # downloads the open data (80 MB) and builds everything
uv run --env-file .env python -m scouter.live   # current players, at most 95 requests a day
cd web
npm ci
npm run backtest                # optional: tests the advice against real transfers
npm run dev                     # http://localhost:5173
```

The first fill of current players needs about 2,700 requests. The free plan (100 a day) fills one league at a time,
about one every two days. A league shows up from 4 matches per club, marked as early. A paid month fills everything
in one run with `--budget 3000`. After that, about 120 requests a week keep it current.

The model build takes about 40 seconds on a laptop, plus the download and about 3 minutes of Wikidata
queries the first time. `npm run build` writes a static site to `web/dist` that any host can serve.

```bash
uv run pytest && uv run ruff check . && uv run mypy scouter
cd web && npm test && npm run lint
```

Tests never use the network. No data is committed: `.github/workflows/deploy.yml` rebuilds it from the
sources and publishes the site every morning.

## Project structure

```
scouter/            Python pipeline: sources, events, value, profiles, strength, ratings, export
scouter/live.py     Current players: highlightly.py fetches matches, people.py adds ages from Wikidata
web/src/engine.ts   The recommendation engine, shared by the app and the backtest
web/src/ownfile.ts  Reads a user's CSV in the browser
web/scripts/        backtest.ts
docs/               data sources, evaluation, design decisions
```

## Licences and credits

Code: [MIT](LICENSE). Data: Pappalardo, L., Cintia, P., Rossi, A. et al.
[*A public data set of spatio-temporal match events in soccer competitions*](https://doi.org/10.1038/s41597-019-0247-7),
Scientific Data 6, 236 (2019), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), aggregated and
modelled by Scouter; openfootball and Wikidata, CC0. Current matches: [Highlightly](https://highlightly.net), under
its terms. Details in [docs/data-sources.md](docs/data-sources.md).

Not affiliated with any club, league or data provider. Scouter was previously called WeScout, a local
scouting tool; its code is in the git history.

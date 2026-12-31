# Data sources and licences

Scouter is public and free, so everything it ships must come from a source that allows showing it to the public. This file records what was checked, when, and why each source is in or out.
Checked on 2026-12-31.

## Used

| Source | Licence | What for | Evidence |
|---|---|---|---|
| [Soccer match event dataset](https://doi.org/10.6084/m9.figshare.c.4415000) (Pappalardo et al., collected by Wyscout), 2017/18 | CC BY 4.0 | Players, clubs, matches, every statistic | The [data paper](https://doi.org/10.1038/s41597-019-0247-7) says: "The data sets are released under the CC BY 4.0 License". The figshare API itself shows no licence field for these files, so the paper is the reference. |
| [openfootball/champions-league](https://github.com/openfootball/champions-league) | CC0 1.0 | 2017/18 results that link the five leagues | `LICENSE.md` in the repository |
| [Wikidata](https://www.wikidata.org/wiki/Wikidata:Licensing) | CC0 1.0 | Ages and club colours; real summer 2018 transfers, used **only** in the backtest | Wikidata licensing page |
| [Highlightly football API](https://highlightly.net) | [Terms](https://highlightly.net/terms/), section 6.1 (version of 3 November 2026) | Current matches, line-ups and player statistics | "You may store the data provided by the Service and use it to build and operate Your own applications, websites, and products, including displaying it to the end users of those products." |
| [Archivo](https://github.com/Omnibus-Type/Archivo) typeface | SIL OFL 1.1 | Text on the site (self-hosted) | Package licence |

CC BY asks for credit, a licence link and a note of changes. The site footer and the "How it works" page
carry all three.

## Not used

| Source | Why not |
|---|---|
| Transfermarkt, SofaScore, FotMob, FBref | Their terms do not allow scraping or republishing. Many "open" Kaggle files are copies of these sites; a new licence label on a scraped copy does not grant rights the uploader never had. |
| [StatsBomb open data](https://github.com/statsbomb/open-data) | The user agreement forbids giving the data to third parties (1.2.1) and any commercial use (1.2.2). Analysis may be shared, but a site that serves per-player numbers is too close to redistribution. |
| [API-Football](https://www.api-football.com) | Its terms, as indexed by search engines, say it gives no licence to publish the data. The free plan stops at the 2024 season. |
| [Sportmonks](https://www.sportmonks.com/terms-of-service/) | Article 6 forbids storing or distributing the data without written consent. |
| [TheStatsAPI](https://www.thestatsapi.com/terms) | Allowed by its terms and a good fallback, but $50 a month and one request per player, against one per match. |
| Highlightly's **player profile** endpoint | Its market values and news links point to Transfermarkt. Scouter does not call it. |
| Club badges, player photos | Trademarks and photographers' copyright. The shape on each team page is drawn from the data instead. |

## Limits on the live data

- The terms do not allow supplying the data to others "for use as data", raw or transformed. So the raw files
  stay in `data/live` (ignored by git), and the site only gets what it shows: ratings, style, minutes, goals and
  assists. Scouter offers no data download and no API.
- The provider says its data comes from "publicly available data, authorised data feeds, and official developer
  APIs". Its contract covers our use, but Scouter cannot verify every upstream source. Feeds licensed directly by the
  leagues exist (Stats Perform, Sportradar) and are priced for companies.
- The provider is isolated in `scouter/highlightly.py`, so it can be replaced without touching the rest.

A user's own file is read in the browser and never uploaded, so the right to use it stays between them and their
provider. This is a reading of the terms by a developer, not legal advice.

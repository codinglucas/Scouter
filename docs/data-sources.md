# Data sources and licences

Scouter is public and free, so everything it ships must come from a source whose licence allows sharing
derived data. This file records what was checked, when, and why each source is in or out.
Checked on 2026-12-31.

## Used

| Source | Licence | What for | Evidence |
|---|---|---|---|
| [Soccer match event dataset](https://doi.org/10.6084/m9.figshare.c.4415000) (Pappalardo et al., collected by Wyscout), 2017/18 | CC BY 4.0 | Players, clubs, matches, every statistic | The [data paper](https://doi.org/10.1038/s41597-019-0247-7) says: "The data sets are released under the CC BY 4.0 License". The figshare API itself shows no licence field for these files, so the paper is the reference. |
| [openfootball/champions-league](https://github.com/openfootball/champions-league) | CC0 1.0 | 2017/18 results that link the five leagues | `LICENSE.md` in the repository |
| [Wikidata](https://www.wikidata.org/wiki/Wikidata:Licensing) | CC0 1.0 | Club colours; real summer 2018 transfers, used **only** in the backtest | Wikidata licensing page |
| [Archivo](https://github.com/Omnibus-Type/Archivo) typeface | SIL OFL 1.1 | Text on the site (self-hosted) | Package licence |

CC BY asks for credit, a licence link and a note of changes. The site footer and the "How it works" page
carry all three.

## Not used

| Source | Why not |
|---|---|
| Transfermarkt, SofaScore, FotMob, FBref | Their terms do not allow scraping or republishing. Many "open" Kaggle files are copies of these sites; a new licence label on a scraped copy does not grant rights the uploader never had. |
| [StatsBomb open data](https://github.com/statsbomb/open-data) | The user agreement forbids giving the data to third parties (1.2.1) and any commercial use (1.2.2). Analysis may be shared, but a site that serves per-player numbers is too close to redistribution. |
| [API-Football](https://www.api-football.com) and similar paid APIs | The terms page could not be read automatically and no clear right to republish was found. The free plan is also limited to old seasons. |
| Club badges, player photos | Trademarks and photographers' copyright. The shape on each team page is drawn from the data instead. |

## What this means for users

No source was found that has current player statistics and a licence for a free public tool. So the
built-in data is one historic season, and any other team or season comes from a file the user loads. That
file is read in the browser and never uploaded, so the right to use it stays between the user and their
provider.

This is a reading of the licences by a developer, not legal advice.

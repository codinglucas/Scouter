"""Club strength on one scale across leagues, in goals per match against an average club.

Domestic results rank clubs inside a league. Champions League results between the five leagues
(openfootball, CC0) are the only bridge between leagues, so the league gaps carry wide uncertainty.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import numpy as np
import polars as pl
from rapidfuzz import fuzz, process

from scouter.transfers import plain

LINE = re.compile(r"^\s*(?:\d\d:\d\d)?\s*(.+?) \(([A-Z]{3})\)\s+v\s+(.+?) \(([A-Z]{3})\)\s+(.*)$")
SCORE = re.compile(r"(\d+)-(\d+)")
ALIAS = {"fc internazionale milano": "inter", "paris saint germain": "psg", "atletico de madrid": "atletico madrid",
         "bayern munchen": "bayern munchen", "as monaco": "monaco", "fc barcelona": "barcelona"}  # fmt: skip


def european_games(raw: Path, teams: pl.DataFrame) -> list[tuple[int, int, float]]:
    """(home, away, goal difference) for ties between clubs of the five leagues, 2017/18 only."""
    names = {row["team"]: (plain(row["club"]), plain(row["official"])) for row in teams.iter_rows(named=True)}
    choices = {(team, i): name for team, pair in names.items() for i, name in enumerate(pair)}

    def resolve(name: str) -> int | None:
        key = plain(name)
        hit = process.extractOne(ALIAS.get(key, key), choices, scorer=fuzz.token_sort_ratio)
        return hit[2][0] if hit and hit[1] >= 70 else None

    games = []
    for line in (raw / "cl_2017-18.txt").read_text().splitlines():
        match = LINE.match(line)
        if not match or not {match[2], match[4]} <= {"ENG", "ESP", "ITA", "GER", "FRA"}:
            continue
        home, away, score = resolve(match[1]), resolve(match[3]), SCORE.search(match[5])
        if home and away and score:
            games.append((home, away, float(int(score[1]) - int(score[2]))))
    return games


def club_strength(build: Path, raw: Path, until: dt.date | None = None) -> tuple[pl.DataFrame, dict[str, float]]:
    """Ridge regression of goal difference on club and league effects (home advantage included)."""
    teams = pl.read_parquet(build / "teams.parquet")
    matches = pl.read_parquet(build / "matches.parquet")
    if until is not None:
        matches = matches.filter(pl.col("date") <= until)
    clubs = sorted(set(matches["home"]) | set(matches["away"]))
    league_of = dict(matches.select("home", "league").unique().iter_rows())
    teams = teams.filter(pl.col("team").is_in(clubs))
    leagues = sorted(set(league_of.values()))
    ci, li = {c: i for i, c in enumerate(clubs)}, {name: len(clubs) + i for i, name in enumerate(leagues)}
    width = len(clubs) + len(leagues) + 1
    games = [(h, a, float(hg - ag)) for h, a, hg, ag in
             matches.select("home", "away", "home_goals", "away_goals").iter_rows()]  # fmt: skip
    x, y = [], []
    for home, away, diff in games + european_games(raw, teams):
        row = np.zeros(width)
        row[ci[home]] += 1
        row[ci[away]] -= 1
        row[li[league_of[home]]] += 1
        row[li[league_of[away]]] -= 1
        row[-1] = 1
        x.append(row)
        y.append(max(-4.0, min(4.0, diff)))
    design, target = np.array(x), np.array(y)
    penalty = np.diag([3.0] * len(clubs) + [12.0] * len(leagues) + [0.0])  # leagues shrink hard: few bridges
    beta = np.linalg.solve(design.T @ design + penalty, design.T @ target)
    offsets = {name: float(beta[index]) for name, index in li.items()}
    frame = pl.DataFrame({
        "team": clubs, "league": [league_of[c] for c in clubs],
        "strength": [float(beta[ci[c]]) + offsets[league_of[c]] for c in clubs],
    })  # fmt: skip
    return frame.join(teams, on="team"), offsets

"""Write the static JSON the web app reads. No database or server is needed after this step."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
import orjson
import polars as pl

from scouter.events import LEAGUES
from scouter.profiles import GROUPS, POSITIONS, aggregate
from scouter.ratings import (
    SD_SCALE,
    K,
    basic_model,
    evaluate,
    fit,
    rate,
    rate_players,
    rating_sd,
    spread,
    standardise,
)
from scouter.strength import club_strength
from scouter.transfers import summer_2018

SEASON_END = dt.date(2018, 6, 30)
MID_SEASON = dt.date(2018, 1, 3)
STYLE = ["passes", "long", "progressive", "key_passes", "crosses", "dribbles", "shots", "tackles",
         "interceptions", "aerials"]  # fmt: skip
SHOWN = ["goals", "assists", "shots", "key_passes", "passes", "progressive", "crosses", "dribbles", "tackles",
         "interceptions", "clearances", "aerials", "box_touches"]  # fmt: skip
SOURCES = [
    {
        "name": "Soccer match event dataset (Wyscout)", "licence": "CC BY 4.0",
        "url": "https://doi.org/10.6084/m9.figshare.c.4415000", "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "credit": "Pappalardo, L., Cintia, P., Rossi, A. et al. A public data set of spatio-temporal match events in "
                  "soccer competitions. Scientific Data 6, 236 (2019). Changes: aggregated and modelled by Scouter.",
        "used_for": "Players, clubs, matches and every statistic",
    },
    {
        "name": "openfootball / champions-league", "licence": "CC0 1.0",
        "url": "https://github.com/openfootball/champions-league", "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "credit": "openfootball contributors", "used_for": "Champions League results that link the leagues",
    },
    {
        "name": "Wikidata", "licence": "CC0 1.0", "url": "https://www.wikidata.org",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/", "credit": "Wikidata contributors",
        "used_for": "Club colours, and real 2018 transfers used only to test the recommendations",
    },
]  # fmt: skip


def _r(values: Any, digits: int = 3) -> list[float]:
    return [round(float(v), digits) + 0.0 for v in values]


def export(raw: Path, build: Path, out: Path, value_report: dict[str, Any]) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    table = pl.read_parquet(build / "player_matches.parquet")
    first = aggregate(table.filter(pl.col("date") <= MID_SEASON), ["player"])
    second = aggregate(table.filter(pl.col("date") > MID_SEASON), ["player"])
    early, _ = club_strength(build, raw, until=MID_SEASON)
    spells = (
        aggregate(table, ["player", "team"]).filter(pl.col("minutes") >= 400)
        .join(table.group_by("player", "team").agg(pl.col("date").min().alias("since")), on=["player", "team"])
        .sort("player", "since").group_by("player", maintain_order=True)
    )  # fmt: skip
    movers = spells.first().join(spells.last(), on="player", suffix="_2").filter(pl.col("team") != pl.col("team_2"))
    report = {
        "action_value": value_report,
        "rating": evaluate(first, second, table, dict(early.select("team", "strength").iter_rows()), movers),
    }

    clubs, offsets = club_strength(build, raw)
    strength = dict(clubs.select("team", "strength").iter_rows())
    season = aggregate(table, ["player"]).filter(pl.col("minutes") >= 90)
    season = season.join(pl.read_parquet(build / "players.parquet"), on="player").sort("player")
    # A player who changed club is judged against the minutes-weighted strength of both clubs.
    at = (
        table.with_columns(s=pl.col("team").replace_strict(strength, return_dtype=pl.Float64))
        .group_by("player")
        .agg(s=(pl.col("s") * pl.col("minutes")).sum() / pl.col("minutes").sum())
    )
    where = season.select("player").join(at, on="player", maintain_order="left")["s"].to_numpy()
    params = fit(season, where)
    parts = rate_players(season, where, params)
    halves = first.join(second, on="player", suffix="_2").filter(
        (pl.col("minutes") >= 300) & (pl.col("minutes_2") >= 450)
    )
    talent_var, _ = spread(halves, table)
    minutes, group = season["minutes"].to_numpy().astype(float), season["group"].to_numpy()
    sd = rating_sd(minutes, group, talent_var)
    total = np.sum(list(parts.values()), axis=0)
    style = standardise(season, STYLE)
    shown = np.column_stack([rate(season, c) for c in SHOWN])
    accuracy = (season["passes_ok"] / season["passes"].clip(1)).to_numpy()
    aerial = (season["aerials_ok"] / season["aerials"].clip(1)).to_numpy()
    shares = season.select([f"at_{p}" for p in POSITIONS]).to_numpy()

    players = []
    for i, p in enumerate(season.iter_rows(named=True)):
        born = dt.date.fromisoformat(p["born"])
        players.append(
            {
                "id": p["player"], "name": p["short"], "full": p["name"], "born": p["born"], "from": p["nation"],
                "age": round((SEASON_END - born).days / 365.25, 1), "foot": p["foot"], "height": p["height"],
                "team": p["last_team"], "minutes": p["minutes"], "starts": p["starts"], "matches": p["matches"],
                "position": p["position"], "group": p["group"],
                "at": {pos: round(float(s), 2) for pos, s in zip(POSITIONS, shares[i], strict=True) if s >= 0.1},
                "rating": round(float(total[i]), 4), "sd": round(float(sd[i]), 4),
                "parts": _r([parts[c][i] for c in K], 4), "style": _r(style[i], 2),
                "stats": _r([*shown[i], accuracy[i], aerial[i]], 2),
                "goals": p["goals"], "assists": p["assists"],
            }
        )  # fmt: skip

    colour: dict[int, list[str]] = {}
    for team, value in pl.read_parquet(build / "colours.parquet").select("team", "hex").iter_rows():
        colour.setdefault(team, []).append(value)
    names = {code: name for code, name in LEAGUES.values()}
    basic = basic_model(first, second)
    basic["sd"] = {g: round(float(np.sqrt(talent_var[g]) * SD_SCALE), 4) for g in GROUPS}
    data = {
        "season": "2017/18", "built": dt.date.today().isoformat(),
        "axes": {"style": STYLE, "stats": [*SHOWN, "pass_accuracy", "aerial_win"], "parts": list(K)},
        "leagues": [{"id": code, "name": name, "strength": round(offsets[code], 3)} for code, name in names.items()],
        "clubs": [
            {"id": c["team"], "name": c["club"], "city": c["city"], "league": c["league"],
             "strength": round(c["strength"], 3), "colours": colour.get(c["team"], [])}
            for c in clubs.sort("club").iter_rows(named=True)
        ],
        "slope": {g: round(params[g]["slope"], 4) for g in GROUPS},
        "average": {g: round(sum(params[g]["mean"].values()), 4) for g in GROUPS},
        "basic": basic, "sources": SOURCES, "players": players,
    }  # fmt: skip
    (out / "scouter.json").write_bytes(orjson.dumps(data))
    # Only the backtest reads this file; the app never sees where players went next.
    (build / "summer_2018.json").write_bytes(orjson.dumps(summer_2018(build).sort("player").to_dicts()))
    (out / "evaluation.json").write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2 | orjson.OPT_SERIALIZE_NUMPY))
    return report

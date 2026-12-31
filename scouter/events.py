"""Raw Wyscout JSON -> tidy parquet tables: actions, appearances, matches, players, teams."""

from __future__ import annotations

import zipfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import orjson
import polars as pl

LEAGUES = {
    "England": ("ENG", "Premier League"),
    "Spain": ("ESP", "La Liga"),
    "Italy": ("ITA", "Serie A"),
    "Germany": ("GER", "Bundesliga"),
    "France": ("FRA", "Ligue 1"),
}
KINDS = [
    "pass", "cross", "launch", "smart", "head_pass", "free_kick", "corner", "throw_in", "goal_kick",
    "shot", "take_on", "tackle", "aerial", "loose", "touch", "accel", "clearance", "foul", "save", "other",
]  # fmt: skip
KIND = {name: index for index, name in enumerate(KINDS)}
SUB = {
    "Simple pass": "pass", "High pass": "pass", "Hand pass": "pass", "Launch": "launch",
    "Smart pass": "smart", "Cross": "cross", "Head pass": "head_pass",
    "Free Kick": "free_kick", "Free kick cross": "free_kick", "Free kick shot": "shot", "Penalty": "shot",
    "Corner": "corner", "Throw in": "throw_in", "Goal kick": "goal_kick", "Shot": "shot",
    "Ground attacking duel": "take_on", "Ground defending duel": "tackle", "Air duel": "aerial",
    "Ground loose ball duel": "loose", "Touch": "touch", "Acceleration": "accel", "Clearance": "clearance",
    "Reflexes": "save", "Save attempt": "save",
}  # fmt: skip
PERIOD = {"1H": 0, "2H": 1, "E1": 2, "E2": 3, "P": 4}


def _load(archive: Path, name: str) -> Any:
    with zipfile.ZipFile(archive) as z:
        return orjson.loads(z.read(name))


def _actions(raw: Path, country: str) -> pl.DataFrame:
    rows = []
    for event in _load(raw / "events.zip", f"events_{country}.json"):
        kind = SUB.get(event["subEventName"]) or ("foul" if event["eventName"] == "Foul" else None)
        if kind is None or not event["positions"]:
            continue  # interruptions, offsides, ball out of the field
        tags = {tag["id"] for tag in event["tags"]}
        start = event["positions"][0]
        end = event["positions"][-1]
        if kind == "shot":
            end = {"x": 100, "y": 50}
        success = 1801 in tags or 703 in tags
        rows.append(
            (
                event["matchId"], PERIOD[event["matchPeriod"]], event["eventSec"], event["teamId"],
                event["playerId"], KIND[kind], event["subEventName"] == "High pass",
                event["subEventName"] == "Penalty", start["x"], start["y"], end["x"], end["y"], success,
                101 in tags and kind == "shot", 102 in tags, 301 in tags, 302 in tags or 301 in tags,
                1401 in tags, 403 in tags,
                next((t - 1200 for t in tags if 1201 <= t <= 1223), 0),
            )
        )  # fmt: skip
    columns = [
        "match", "period", "sec", "team", "player", "kind", "high", "penalty", "x", "y", "ex", "ey",
        "ok", "goal", "own_goal", "assist", "key_pass", "interception", "header", "zone",
    ]  # fmt: skip
    frame = pl.DataFrame(rows, schema=columns, orient="row", infer_schema_length=None)
    return frame.sort("match", "period", "sec", maintain_order=True).with_columns(league=pl.lit(LEAGUES[country][0]))


def _appearances(raw: Path, country: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    apps, games = [], []
    for match in _load(raw / "matches.zip", f"matches_{country}.json"):
        sides = {side["side"]: side for side in match["teamsData"].values()}
        games.append(
            {
                "match": match["wyId"], "league": LEAGUES[country][0], "week": match["gameweek"],
                "date": match["dateutc"][:10], "home": sides["home"]["teamId"], "away": sides["away"]["teamId"],
                "home_goals": sides["home"]["score"], "away_goals": sides["away"]["score"],
            }
        )  # fmt: skip
        for side in sides.values():
            formation = side["formation"]
            span = {p["playerId"]: [0, 90] for p in formation["lineup"]}
            subs = formation["substitutions"]
            for sub in subs if isinstance(subs, list) else []:
                minute = min(int(sub["minute"]), 90)
                if sub["playerOut"] in span:
                    span[sub["playerOut"]][1] = minute
                span[sub["playerIn"]] = [minute, 90]
            for p in formation["lineup"] + formation["bench"]:
                if p["playerId"] in span and p["redCards"] not in ("0", "null", 0):
                    span[p["playerId"]][1] = min(span[p["playerId"]][1], int(p["redCards"]))
            starters = {p["playerId"] for p in formation["lineup"]}
            for player, (on, off) in span.items():
                if player:
                    apps.append(
                        {
                            "match": match["wyId"], "team": side["teamId"], "player": player,
                            "started": player in starters, "minutes": max(off - on, 1),
                        }
                    )  # fmt: skip
    return apps, games


def _people(raw: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    def text(value: str) -> str:  # the files hold double-escaped unicode ("Mbapp\\u00e9")
        return value.encode("latin-1", "backslashreplace").decode("unicode_escape") if "\\u" in value else value

    players = [
        {
            "player": p["wyId"], "short": text(p["shortName"]),
            "name": " ".join(text(f"{p['firstName']} {p['lastName']}").split()),
            "born": p["birthDate"], "height": p["height"] or None, "foot": p["foot"] or None,
            "role": p["role"]["code2"], "nation": p["birthArea"]["name"],
        }
        for p in orjson.loads((raw / "players.json").read_bytes())
    ]  # fmt: skip
    teams = [
        {
            "team": t["wyId"],
            "club": text(t["name"]),
            "official": text(t["officialName"]),
            "city": text(t["city"]),
        }
        for t in orjson.loads((raw / "teams.json").read_bytes())
        if t["type"] == "club"
    ]
    return pl.DataFrame(players, infer_schema_length=None), pl.DataFrame(teams)


def build(raw: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=3, mp_context=get_context("spawn")) as pool:
        actions = pl.concat(pool.map(_actions, [raw] * len(LEAGUES), LEAGUES))
    actions.write_parquet(out / "actions.parquet")
    apps: list[dict[str, Any]] = []
    games: list[dict[str, Any]] = []
    for country in LEAGUES:
        a, g = _appearances(raw, country)
        apps += a
        games += g
    pl.DataFrame(apps).write_parquet(out / "appearances.parquet")
    pl.DataFrame(games).with_columns(pl.col("date").str.to_date()).write_parquet(out / "matches.parquet")
    players, teams = _people(raw)
    players.write_parquet(out / "players.parquet")
    teams.write_parquet(out / "teams.parquet")

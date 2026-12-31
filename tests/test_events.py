"""Parsing, on invented matches in the shape of the Wyscout files."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from scouter import events


def event(
    sub: str, tags: list[int], x: int = 50, y: int = 50, ex: int = 60, ey: int = 50, **over: Any
) -> dict[str, Any]:
    base = {
        "eventName": "Pass", "subEventName": sub, "tags": [{"id": t} for t in tags], "matchId": 1, "matchPeriod": "1H",
        "eventSec": 1.0, "teamId": 10, "playerId": 100, "positions": [{"x": x, "y": y}, {"x": ex, "y": ey}],
    }  # fmt: skip
    return base | over


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    rows = [
        event("Shot", [101, 1801, 1205], x=90, eventSec=5.0),
        event("Simple pass", [1801, 302], eventSec=2.0),
        event("Penalty", [1802], x=89, eventSec=9.0),
        event("Ball out of the field", [], eventSec=6.0),
    ]
    side = {
        "side": "home", "teamId": 10, "score": 1,
        "formation": {
            "lineup": [{"playerId": 100, "redCards": "0"}, {"playerId": 101, "redCards": "70"}],
            "bench": [{"playerId": 102, "redCards": "0"}],
            "substitutions": [{"playerIn": 102, "playerOut": 100, "minute": 60}],
        },
    }  # fmt: skip
    away = side | {"side": "away", "teamId": 20, "score": 0,
                   "formation": {"lineup": [], "bench": [], "substitutions": "null"}}  # fmt: skip
    match = {
        "wyId": 1,
        "gameweek": 1,
        "dateutc": "2017-08-12 14:00:00",
        "teamsData": {"10": side, "20": away},
    }
    with zipfile.ZipFile(tmp_path / "events.zip", "w") as z:
        z.writestr("events_England.json", json.dumps(rows))
    with zipfile.ZipFile(tmp_path / "matches.zip", "w") as z:
        z.writestr("matches_England.json", json.dumps([match]))
    return tmp_path


def test_actions_are_ordered_and_typed(raw: Path) -> None:
    a = events._actions(raw, "England")
    assert a["kind"].to_list() == [events.KIND["pass"], events.KIND["shot"], events.KIND["shot"]]
    assert a["goal"].to_list() == [False, True, False]
    assert a["key_pass"].to_list() == [True, False, False]
    assert a["penalty"].to_list() == [False, False, True]
    assert a["zone"].to_list() == [0, 5, 0]


def test_minutes_follow_substitutions_and_red_cards(raw: Path) -> None:
    apps, games = events._appearances(raw, "England")
    assert {a["player"]: a["minutes"] for a in apps} == {100: 60, 101: 70, 102: 30}
    assert {a["player"]: a["started"] for a in apps} == {100: True, 101: True, 102: False}
    assert games[0]["home_goals"] == 1 and games[0]["date"] == "2017-08-12"


def test_names_with_escaped_accents_are_decoded(tmp_path: Path) -> None:
    person = {
        "wyId": 1, "shortName": "K. Mbapp\\u00e9", "firstName": "Kylian", "lastName": "Mbapp\\u00e9 ",
        "birthDate": "1998-12-20", "height": 178, "foot": "right", "role": {"code2": "FW"},
        "birthArea": {"name": "France"},
    }  # fmt: skip
    team = {"wyId": 2, "name": "Alav\\u00e9s", "officialName": "x", "city": "y", "type": "club"}
    (tmp_path / "players.json").write_text(json.dumps([person]))
    (tmp_path / "teams.json").write_text(json.dumps([team, team | {"type": "national"}]))
    players, teams = events._people(tmp_path)
    assert players["short"][0] == "K. Mbappé" and players["name"][0] == "Kylian Mbappé"
    assert teams["club"].to_list() == ["Alavés"]
    assert isinstance(players, pl.DataFrame)

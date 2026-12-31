"""The parts where a silent mistake would corrupt every number in the app."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from scouter import ratings, strength, transfers, value
from scouter.profiles import COMPONENTS, GROUPS, position_expr


def actions(rows: list[tuple[int, int, bool, bool]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=["match", "team", "goal", "own_goal"], orient="row")


def test_labels_see_goals_ahead_for_both_teams_and_stop_at_the_goal() -> None:
    a = actions([(1, 10, False, False), (1, 20, False, False), (1, 10, True, False), (1, 20, False, False)])
    scores, concedes = value.labels(a)
    assert scores.tolist() == [True, False, True, False]
    assert concedes.tolist() == [False, True, False, False]


def test_labels_do_not_leak_across_matches_or_past_the_window() -> None:
    a = actions([(1, 10, False, False), (2, 10, True, False)])
    assert value.labels(a)[0].tolist() == [False, True]
    late = actions([(1, 10, False, False)] * value.WINDOW + [(1, 10, True, False)])
    assert value.labels(late)[0].tolist() == [False] + [True] * value.WINDOW


def test_own_goal_counts_for_the_other_side() -> None:
    scores, concedes = value.labels(actions([(1, 10, False, False), (1, 20, False, True)]))
    assert scores.tolist() == [True, False] and concedes.tolist() == [False, True]


@pytest.mark.parametrize(
    ("role", "x", "y", "expected"),
    [("GK", 5, 50, "GK"), ("DF", 35, 40, "CB"), ("DF", 50, 15, "LB"), ("DF", 50, 85, "RB"), ("MD", 45, 50, "DM"),
     ("MD", 55, 45, "CM"), ("MD", 63, 52, "AM"), ("MD", 55, 87, "RB"), ("MD", 69, 77, "RW"), ("FW", 65, 20, "LW"),
     ("FW", 69, 47, "ST")],
)  # fmt: skip
def test_position_from_role_and_location(role: str, x: float, y: float, expected: str) -> None:
    frame = pl.DataFrame({"role": [role], "cx": [float(x)], "cy": [float(y)]})
    assert frame.select(position=position_expr())["position"][0] == expected


def squad(minutes: list[int], passing: list[float]) -> pl.DataFrame:
    n = len(minutes)
    data = {c: [0.0] * n for c in COMPONENTS} | {"passing": passing}
    return pl.DataFrame({"minutes": minutes, "group": ["CM"] * n, "value": passing, **data})


def test_few_minutes_pull_a_rating_towards_average() -> None:
    frame = squad([3000, 300], [30.0, 3.0])  # the same rate per 90
    params = {g: {"mean": dict.fromkeys(COMPONENTS, 0.0), "strength": 0.0, "slope": 0.0} for g in GROUPS}
    regular, newcomer = ratings.rate_players(frame, np.zeros(2), params)["passing"]
    assert regular > 3 * newcomer > 0


def test_the_same_output_at_a_stronger_club_earns_a_lower_rating() -> None:
    frame = squad([2000, 2000], [10.0, 10.0])
    params = {g: {"mean": dict.fromkeys(COMPONENTS, 0.0), "strength": 0.0, "slope": 0.05} for g in GROUPS}
    weak, strong = ratings.rate_players(frame, np.array([-1.0, 1.5]), params)["passing"]
    assert weak > strong


def test_defensive_value_is_not_rated() -> None:
    assert "defending" in COMPONENTS and "defending" not in ratings.K


def test_club_strength_orders_clubs_and_bridges_leagues(tmp_path: Path) -> None:
    teams = pl.DataFrame({"team": [1, 2, 3, 4], "club": ["Alpha", "Beta", "Gamma", "Delta"],
                          "official": ["Alpha FC", "Beta FC", "Gamma CF", "Delta CF"], "city": [""] * 4})  # fmt: skip
    games = [(1, 2, 3, 0, "ENG"), (2, 1, 0, 2, "ENG"), (3, 4, 2, 0, "ESP"), (4, 3, 0, 1, "ESP")] * 5
    pl.DataFrame(games, schema=["home", "away", "home_goals", "away_goals", "league"], orient="row").with_columns(
        date=pl.date(2017, 9, 1)
    ).write_parquet(tmp_path / "matches.parquet")
    teams.write_parquet(tmp_path / "teams.parquet")
    line = "    20:45  Gamma CF (ESP)  v Alpha FC (ENG)  4-0 (2-0)\n"
    (tmp_path / "cl_2017-18.txt").write_text("= UEFA\n" + line * 6 + "    Porto (POR) v Alpha FC (ENG)  1-0\n")
    frame, offsets = strength.club_strength(tmp_path, tmp_path)
    s = dict(frame.select("club", "strength").iter_rows())
    assert s["Alpha"] > s["Beta"] and s["Gamma"] > s["Delta"] and s["Gamma"] > s["Alpha"]
    assert offsets["ESP"] > offsets["ENG"]


def test_name_matching_accepts_long_names_and_rejects_namesakes() -> None:
    assert transfers.name_score("L. Messi", "Lionel Andrés Messi Cuccittini", "Lionel Messi") >= 0.8
    assert transfers.name_score("Ł. Fabiański", "Łukasz Fabiański", "Łukasz Fabiański") >= 0.8
    assert transfers.name_score("D. Costa", "Diego Costa", "Douglas Souza") < 0.8

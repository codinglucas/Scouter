"""The live pipeline against a fake Highlightly: invented clubs and players, no network."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import httpx
import pytest

from scouter import live, people
from scouter.highlightly import LEAGUES, BudgetSpent, Client, Store, played, sync
from scouter.ratings import BASIC

NOW = dt.datetime(2026, 12, 31, 12, tzinfo=dt.UTC)
CLUBS = 6


class Provider:
    """Two leagues of six clubs. In both, club 1 is the best and its striker shoots the most."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.finished_until = dt.date(2026, 12, 20)
        self.matches: dict[int, list[dict[str, Any]]] = {}
        pairs = [(h, a) for h in range(CLUBS) for a in range(CLUBS) if h != a]
        for index in range(2):
            days = [dt.date(2026, 9, 1) + dt.timedelta(days=2 * n) for n in range(len(pairs))]
            self.matches[index + 1] = [
                self.match(index, n, h, a, day) for n, ((h, a), day) in enumerate(zip(pairs, days, strict=True))
            ]

    def match(self, index: int, n: int, h: int, a: int, day: dt.date) -> dict[str, Any]:
        def team(i: int) -> dict[str, Any]:
            return {"id": (index + 1) * 100 + i, "name": f"Club {index}{i}"}

        return {
            "id": (index + 1) * 1000 + n, "date": f"{day}T18:00:00.000Z", "homeTeam": team(h), "awayTeam": team(a),
            "day": day, "score": f"{max(0, a - h)} - {max(0, h - a)}",
        }  # fmt: skip

    def show(self, m: dict[str, Any]) -> dict[str, Any]:
        done = m["day"] <= self.finished_until
        state = {
            "description": "Finished" if done else "Not started",
            "score": {"current": m["score"] if done else None},
        }
        return {k: v for k, v in m.items() if k not in ("day", "score")} | {"state": state}

    def side(self, team: dict[str, Any]) -> list[dict[str, Any]]:
        club = team["id"] % 100
        roles = ["Goalkeeper"] + ["Defender"] * 4 + ["Midfielder"] * 5 + ["Forward"]
        return [
            {
                "id": team["id"] * 100 + i, "name": f"First{i} Last{team['id']}", "position": role, "minutesPlayed": 90,
                "isSubstitute": False,
                "statistics": {
                    "goalsScored": int(i == 10 and club == 0), "assists": 0,
                    "shotsTotal": (10 - club) if i == 10 else 1,
                    "passesKey": 1,
                    "passesTotal": 30 + i, "dribblesTotal": 1, "tacklesTotal": 2, "interceptionsTotal": 1,
                    "duelsTotal": 5, "goalsConceded": club if i == 0 else 0,
                    **({"expectedGoalsOnTargetConceded": 2.0} if i == 0 else {}),
                },
            }
            for i, role in enumerate(roles)
        ]  # fmt: skip

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, query = request.url.path, request.url.params
        self.calls.append(path)
        assert request.headers["x-rapidapi-key"] == "test-key"
        rows: list[dict[str, Any]]
        if path == "/leagues":
            country = query.get("countryName")
            league = {"Brazil": (1, "Serie A"), "England": (2, "Premier League")}.get(country or "")
            other = next((x for x in LEAGUES if x.country == country), None)
            found = league or ((90, other.aliases[0]) if other else None)
            rows = [{"id": 77, "name": "Cup", "seasons": []}]
            rows += [{"id": found[0], "name": found[1], "seasons": [{"season": 2026}]}] if found else []
        elif path == "/matches":
            rows = [self.show(m) for m in self.matches.get(int(query["leagueId"]), [])]
            rows = [m for m in rows if m["date"].startswith(query.get("date", ""))]
        else:
            number = int(path.rsplit("/", 1)[1])
            m = next(x for x in self.matches[number // 1000] if x["id"] == number)
            sides = [m["homeTeam"], m["awayTeam"]]
            if path.startswith("/box-score"):
                return httpx.Response(200, json=[{"team": t, "players": self.side(t)} for t in sides])
            ids = [[p["id"] for p in self.side(t)] for t in sides]
            split = [[e[:1], e[1:5], e[5:7], e[7:10], e[10:]] for e in ids]
            shaped = [
                {"id": t["id"], "initialLineup": [[{"id": i} for i in row] for row in s]}
                for t, s in zip(sides, split, strict=True)
            ]
            return httpx.Response(200, json={"homeTeam": shaped[0], "awayTeam": shaped[1]})
        start = int(query["offset"])
        page = {"totalCount": len(rows), "offset": start, "limit": 100}
        return httpx.Response(200, json={"data": rows[start : start + 100], "pagination": page})


def client(provider: Provider, budget: int = 5000) -> Client:
    return Client("test-key", budget, httpx.MockTransport(provider), sleep=lambda _: None)


@pytest.fixture
def model() -> dict[str, Any]:
    groups = ["GK", "CB", "FB", "DM", "CM", "AM", "W", "ST"]
    weights = [0.0, 0.01, 0.05, 0.05, 0.0, 0.0, 0.0, 0.0]
    basic = {"stats": BASIC, "k": 700, "weights": dict.fromkeys(groups, weights), "sd": dict.fromkeys(groups, 0.1)}
    return {"basic": basic, "slope": {}, "average": {}, "sources": []}


def test_a_finished_match_is_fetched_once(tmp_path: Path) -> None:
    provider, store = Provider(), Store(tmp_path)
    assert sync(client(provider), store, NOW, log=lambda _: None)
    boxes = [c for c in provider.calls if c.startswith("/box-score")]
    assert len(boxes) == len(set(boxes)) == sum(len(played(store, c, NOW)) for c in ("BRA", "ENG"))
    provider.calls.clear()
    assert sync(client(provider), store, NOW, log=lambda _: None)
    assert not [c for c in provider.calls if c.startswith(("/box-score", "/lineups"))]


def test_a_new_result_costs_only_a_few_requests(tmp_path: Path) -> None:
    provider, store = Provider(), Store(tmp_path)
    upcoming = provider.match(0, 900, 0, 1, dt.date(2026, 12, 30))
    provider.matches[1].append(upcoming)
    assert sync(client(provider), store, NOW - dt.timedelta(days=3), log=lambda _: None)
    provider.finished_until = dt.date(2026, 12, 30)
    provider.calls.clear()
    assert sync(client(provider), store, NOW, log=lambda _: None)
    assert provider.calls == ["/matches", "/box-score/1900", "/lineups/1900"]


def test_the_budget_is_never_exceeded_and_work_resumes(tmp_path: Path) -> None:
    provider, store = Provider(), Store(tmp_path)
    runs = 0
    while True:
        before = len(provider.calls)
        done = sync(client(provider, budget=40), store, NOW, log=lambda _: None)
        assert len(provider.calls) - before <= 40
        runs += 1
        if done:
            break
    assert runs > 2
    boxes = [c for c in provider.calls if c.startswith("/box-score")]
    assert len(boxes) == len(set(boxes))


def test_the_provider_can_lower_the_budget() -> None:
    def nearly_out(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[], headers={"x-ratelimit-requests-remaining": "0"})

    c = Client("k", 50, httpx.MockTransport(nearly_out), sleep=lambda _: None)
    c.get("/box-score/1")
    with pytest.raises(BudgetSpent):
        c.get("/box-score/2")


def test_a_bad_key_is_explained() -> None:
    c = Client("k", 5, httpx.MockTransport(lambda _: httpx.Response(401, json={})), sleep=lambda _: None)
    with pytest.raises(RuntimeError, match="HIGHLIGHTLY_API_KEY"):
        c.get("/leagues")


def test_dataset_from_live_matches(tmp_path: Path, model: dict[str, Any]) -> None:
    store = Store(tmp_path)
    sync(client(Provider()), store, NOW, log=lambda _: None)
    born = {"qid": "Q1", "born": "2000-06-30", "clubs": ["Q9"], "roles": []}
    wiki = {"clubs": {"100": {"qid": "Q9", "colours": ["#ff0000"]}}, "names": {"First10 Last100": [born]}}
    data = live.build(store, model, NOW, wiki, log=lambda _: None)
    assert data is not None
    assert [x["id"] for x in data["leagues"]] == ["BRA", "ENG"]
    assert len(data["clubs"]) == 2 * CLUBS and data["updated"] == "2026-10-29"
    by_id = {p["id"]: p for p in data["players"]}
    striker, keeper, left_back = by_id[10010], by_id[10000], by_id[10001]
    assert (striker["position"], keeper["position"], left_back["position"]) == ("ST", "GK", "LB")
    assert striker["name"] == "First10 Last100" and striker["age"] == 26.5
    assert striker["rating"] > by_id[10510]["rating"]  # more shots and goals than the last club's striker
    assert keeper["sd"] > 0 and keeper["rating"] > by_id[10500]["rating"]  # concedes less than expected
    assert "stats" in striker and striker["stats"] == []  # raw statistics are not handed out


def test_no_dataset_before_there_are_enough_matches(tmp_path: Path, model: dict[str, Any]) -> None:
    store = Store(tmp_path)
    sync(client(Provider(), budget=12), store, NOW, log=lambda _: None)
    assert live.build(store, model, NOW, {"clubs": {}, "names": {}}, log=lambda _: None) is None


def test_early_leagues_are_shown_without_goalkeeper_ratings(tmp_path: Path, model: dict[str, Any]) -> None:
    store = Store(tmp_path)
    sync(client(Provider(), budget=30), store, NOW, log=lambda _: None)
    data = live.build(store, model, NOW, {"clubs": {}, "names": {}}, log=lambda _: None)
    assert data is not None
    assert [4 <= x["matches"] < 8 for x in data["leagues"]] == [True]
    assert {p["sd"] for p in data["players"] if p["group"] == "GK"} == {0}
    assert all(p["sd"] for p in data["players"] if p["group"] != "GK")


@pytest.mark.parametrize(
    ("shape", "expected"),
    [
        ([1, 4, 2, 3, 1], "GK LB CB CB RB DM DM LW AM RW ST"),
        ([1, 4, 3, 3], "GK LB CB CB RB CM DM CM LW ST RW"),
        ([1, 4, 4, 2], "GK LB CB CB RB LW CM CM RW ST ST"),
        ([1, 3, 5, 2], "GK CB CB CB LB CM DM CM RB ST ST"),
        ([1, 3, 4, 2, 1], "GK CB CB CB LB CM CM RB AM AM ST"),
        ([1, 5, 3, 2], "GK LB CB CB CB RB CM DM CM ST ST"),
        ([1, 4, 1, 4, 1], "GK LB CB CB RB DM LW CM CM RW ST"),
    ],
)
def test_positions_from_the_formation(shape: list[int], expected: str) -> None:
    ids = iter(range(11))
    found = live.positions([[next(ids) for _ in range(n)] for n in shape])
    assert " ".join(found[i] for i in range(11)) == expected


def test_an_incomplete_lineup_gives_no_positions() -> None:
    assert live.positions([[1], [2, 3], [4]]) == {}


def test_people_are_linked_only_when_it_is_clear() -> None:
    def person(qid: str, *clubs: str) -> dict[str, Any]:
        return {"qid": qid, "clubs": list(clubs)}

    known = {
        "Pedro": [person("Q1", "Q100"), person("Q2")], "João da Silva": [person("Q3"), person("Q4")],
        "Lucas Piton Crivellaro": [person("Q5")], "Lucas Piton": [person("Q5"), person("Q6")],
        "Zé": [person("Q7")],
    }  # fmt: skip

    def qid(short: str, full: str, club: str | None = "Q100") -> str | None:
        return (people.pick_person(short, full, club, known) or {}).get("qid")

    assert qid("Pedro", "Pedro") == "Q1"  # two Pedros, one of them at this club
    assert qid("Pedro", "Pedro", None) is None
    assert qid("João", "João da Silva") is None  # two people with the same full name
    assert qid("Lucas Piton", "Lucas Piton Crivellaro") == "Q5"
    assert qid("Zé", "Zé") is None  # a nickname alone is not enough
    assert qid("Nobody", "Nobody Known") is None


def test_club_names_survive_abbreviations() -> None:
    clubs = [{"qid": q, "fame": f, "names": n} for q, f, n in [
        ("Q1", 60, ["Clube Atlético Mineiro", "Atlético-MG"]), ("Q2", 50, ["CR Vasco da Gama"]),
        ("Q3", 20, ["Vasco SC"]), ("Q4", 23, ["Botafogo Futebol Clube", "Botafogo-PB"]),
        ("Q5", 62, ["Botafogo F.R.", "Botafogo de Futebol e Regatas"]), ("Q6", 126, ["Coritiba F.C."])]]  # fmt: skip
    assert (people.pick_club("Atletico-MG", clubs) or {})["qid"] == "Q1"
    assert (people.pick_club("Vasco DA Gama", clubs) or {})["qid"] == "Q2"
    assert (people.pick_club("Botafogo", clubs) or {})["qid"] == "Q5"  # the better known namesake
    assert (people.pick_club("Coritiba", clubs) or {})["qid"] == "Q6"
    assert people.pick_club("Unknown Town", clubs) is None

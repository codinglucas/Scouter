"""Current matches from the Highlightly football API, kept inside a daily request budget.

Finished matches never change, so each one is fetched once and stored under data/live. A normal day
only costs the new matches. Highlightly's terms (section 6.1) allow storing the data and showing it in
our own app; they do not allow handing it on as data, so the raw files are never committed or published.

The player profile endpoint is deliberately not used: its market values and news links point to
Transfermarkt, whose terms do not allow this. Ages come from Wikidata instead (scouter.people).
"""

from __future__ import annotations

import datetime as dt
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import orjson

from scouter.sources import UA
from scouter.transfers import plain

BASE = "https://soccer.highlightly.net"
FINISHED = {"Finished", "Finished after penalties", "Finished after extra time"}
OFF = {"Postponed", "Cancelled", "Abandoned", "Awarded", "To be announced"}
WINDOW_DAYS = 365
FILL_FIRST = 8  # matches per club to fetch for one league before going on to the next
LINEUPS_PER_TEAM = 8  # enough to know where a regular plays
LIST_MAX_AGE_DAYS = 30  # full fixture lists; in between, only dates with due matches are refreshed
STATS = {
    "goals": "goalsScored", "assists": "assists", "shots": "shotsTotal", "key_passes": "passesKey",
    "passes": "passesTotal", "dribbles": "dribblesTotal", "tackles": "tacklesTotal",
    "interceptions": "interceptionsTotal", "duels": "duelsTotal", "conceded": "goalsConceded",
    "xg": "expectedGoals", "xa": "expectedAssists", "xgot_faced": "expectedGoalsOnTargetConceded",
}  # fmt: skip


@dataclass(frozen=True)
class League:
    code: str
    name: str
    country: str
    aliases: tuple[str, ...]


LEAGUES = [
    League("BRA", "Brasileirão", "Brazil", ("serie a", "brasileirao", "brasileirao serie a")),
    League("ENG", "Premier League", "England", ("premier league",)),
    League("ESP", "La Liga", "Spain", ("la liga", "laliga", "primera division")),
    League("ITA", "Serie A", "Italy", ("serie a",)),
    League("GER", "Bundesliga", "Germany", ("bundesliga",)),
    League("FRA", "Ligue 1", "France", ("ligue 1",)),
]  # fmt: skip
# Matches between leagues: only their scores are used, to put the leagues on one scale.
BRIDGES = [
    League("CL", "Champions League", "", ("uefa champions league",)),
    League("EL", "Europa League", "", ("uefa europa league",)),
    League("CWC", "Club World Cup", "", ("fifa club world cup",)),
]


class BudgetSpent(Exception):
    """Today's requests are used up; the next run continues where this one stopped."""


class Client:
    def __init__(self, key: str, budget: int, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:  # fmt: skip
        headers = {"x-rapidapi-key": key, "User-Agent": UA}
        self.http = httpx.Client(base_url=BASE, headers=headers, timeout=30, transport=transport)
        self.left, self.used, self.sleep = budget, 0, sleep

    def get(self, path: str, **params: Any) -> Any:
        for attempt in range(3):
            if self.left <= 0:
                raise BudgetSpent
            self.left -= 1
            self.used += 1
            response = self.http.get(path, params=params)
            remaining = response.headers.get("x-ratelimit-requests-remaining", "")
            if remaining.isdigit():
                self.left = min(self.left, int(remaining))
            if response.status_code in (401, 403):
                raise RuntimeError("Highlightly rejected the key. Check HIGHLIGHTLY_API_KEY.")
            if response.status_code == 429 and self.left <= 0:
                raise BudgetSpent
            if response.status_code == 404:
                return None
            if response.status_code < 400:
                self.sleep(0.15)
                return response.json()
            self.sleep(5 * (attempt + 1))
        raise RuntimeError(f"Highlightly answered HTTP {response.status_code} for {path}")

    def pages(self, path: str, since: str = "", **params: Any) -> list[dict[str, Any]]:
        """All pages; a list sorted newest first stops at `since`."""
        rows: list[dict[str, Any]] = []
        while True:
            page = self.get(path, limit=100, offset=len(rows), **params) or {}
            rows += page.get("data", [])
            if not page.get("data") or len(rows) >= page["pagination"]["totalCount"]:
                return rows
            if since and rows[0]["date"] > rows[-1]["date"] and rows[-1]["date"][:10] < since:
                return rows


def _load(path: Path) -> Any:
    return orjson.loads(path.read_bytes()) if path.exists() else None


def _save(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    partial.write_bytes(orjson.dumps(value))
    partial.replace(path)


def _match(row: dict[str, Any]) -> dict[str, Any]:
    score = ((row.get("state") or {}).get("score") or {}).get("current") or ""
    goals = [int(g) for g in score.replace(" ", "").split("-") if g.isdigit()]
    return {
        "id": row["id"], "date": row["date"], "state": row["state"]["description"],
        "home": row["homeTeam"]["id"], "home_name": row["homeTeam"]["name"],
        "away": row["awayTeam"]["id"], "away_name": row["awayTeam"]["name"],
        "goals": goals if len(goals) == 2 else None,
    }  # fmt: skip


def _box(teams: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [
        {
            "team": side["team"]["id"], "id": p["id"], "name": p["name"], "full": p.get("fullName") or p["name"],
            "role": p.get("position"), "minutes": p["minutesPlayed"], "started": not p["isSubstitute"],
            **{ours: p["statistics"].get(theirs) for ours, theirs in STATS.items()},
        }
        for side in teams or [] for p in side["players"] if p["id"] and p["minutesPlayed"]
    ]  # fmt: skip


def _lineup(both: dict[str, Any] | None) -> dict[str, list[list[int]]]:
    sides = [(both or {}).get(k) for k in ("homeTeam", "awayTeam")]
    return {str(s["id"]): [[p["id"] for p in row] for row in s.get("initialLineup") or []] for s in sides if s}


class Store:
    """Everything fetched so far, as small JSON files."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def leagues(self) -> dict[str, Any]:
        return _load(self.root / "leagues.json") or {}

    def matches(self, code: str) -> list[dict[str, Any]]:
        files = sorted((self.root / "matches").glob(f"{code}_*.json"))
        return [{**m, "season": f["season"]} for f in map(_load, files) for m in f["matches"]]

    def box(self, match: int) -> list[dict[str, Any]] | None:
        box: list[dict[str, Any]] | None = _load(self.root / "box" / f"{match}.json")
        return box

    def lineup(self, match: int) -> dict[str, list[list[int]]] | None:
        rows: dict[str, list[list[int]]] | None = _load(self.root / "lineup" / f"{match}.json")
        return rows


def _find_league(client: Client, store: Store, league: League, now: dt.datetime) -> dict[str, Any]:
    known = store.leagues()
    entry: dict[str, Any] | None = known.get(league.code)
    if entry and now - dt.datetime.fromisoformat(entry["at"]) < dt.timedelta(days=7):
        return entry
    query = {"countryName": league.country} if league.country else {"leagueName": league.aliases[0]}
    rows = client.pages("/leagues", **query)
    hits = [r for r in rows if plain(r["name"]) in league.aliases]
    hits.sort(key=lambda r: league.aliases.index(plain(r["name"])))
    if not hits and league in LEAGUES:
        names = ", ".join(r["name"] for r in rows[:20])
        raise RuntimeError(f"{league.name} not found in {league.country}. The provider lists: {names}")
    seasons = sorted(s["season"] for s in hits[0]["seasons"]) if hits else []  # a missing cup is remembered too
    entry = {"at": now.isoformat(), "id": hits[0]["id"] if hits else None, "seasons": seasons}
    _save(store.root / "leagues.json", known | {league.code: entry})
    return entry


def _refresh_list(client: Client, store: Store, code: str, league: int, season: int, now: dt.datetime) -> None:
    path = store.root / "matches" / f"{code}_{season}.json"
    known = _load(path)
    if not known or now - dt.datetime.fromisoformat(known["at"]) > dt.timedelta(days=LIST_MAX_AGE_DAYS):
        since = (now - dt.timedelta(days=WINDOW_DAYS if code in {x.code for x in LEAGUES} else 730)).date().isoformat()
        rows = [_match(r) for r in client.pages("/matches", since, leagueId=league, season=season)]
        _save(path, {"season": season, "at": now.isoformat(), "matches": rows})
        return
    due = sorted(
        {m["date"][:10] for m in known["matches"]
         if m["state"] not in FINISHED | OFF and _when(m) + dt.timedelta(hours=3) < now}
    )  # fmt: skip
    for day in due:
        fresh = {r["id"]: _match(r) for r in client.pages("/matches", leagueId=league, season=season, date=day)}
        known["matches"] = [
            fresh.pop(m["id"], m if m["date"][:10] != day else {**m, "state": "Postponed"}) for m in known["matches"]
        ] + list(fresh.values())
        _save(path, known)


def _when(match: dict[str, Any]) -> dt.datetime:
    when = dt.datetime.fromisoformat(match["date"])
    return when if when.tzinfo else when.replace(tzinfo=dt.UTC)


def played(store: Store, code: str, now: dt.datetime) -> list[dict[str, Any]]:
    """Finished matches of the last twelve months, newest first."""
    since = now - dt.timedelta(days=WINDOW_DAYS)
    rows = [m for m in store.matches(code) if m["state"] in FINISHED and since <= _when(m) <= now]
    return sorted(rows, key=lambda m: (m["date"], m["id"]), reverse=True)


def _wanted(store: Store, code: str, now: dt.datetime) -> list[tuple[int, str, int]]:
    """Missing requests of a league as (how many matches back, kind, match), newest first."""
    queue: list[tuple[int, str, int]] = []
    seen: Counter[int] = Counter()
    for i, match in enumerate(played(store, code, now)):
        recent = now - _when(match) < dt.timedelta(days=3)
        box = store.box(match["id"])
        if box is None or (not box and recent):
            queue.append((i, "box", match["id"]))
        if min(seen[match["home"]], seen[match["away"]]) < LINEUPS_PER_TEAM:
            if store.lineup(match["id"]) is None:
                queue.append((i, "lineup", match["id"]))
            seen.update((match["home"], match["away"]))
    return queue


def _first_fill(store: Store, code: str, now: dt.datetime) -> int:
    """How many matches back a league must go before it can be shown; a little spare for uneven fixtures."""
    clubs = {m["home"] for m in played(store, code, now)[:100]}
    return round(FILL_FIRST * len(clubs) * 0.55)


def _fetch(client: Client, store: Store, kind: str, match: int) -> None:
    if kind == "box":
        _save(store.root / "box" / f"{match}.json", _box(client.get(f"/box-score/{match}")))
    else:
        _save(store.root / "lineup" / f"{match}.json", _lineup(client.get(f"/lineups/{match}")))


def sync(client: Client, store: Store, now: dt.datetime, log: Callable[[str], None] = print) -> bool:
    """Fetch what is missing. True when nothing is left to do, False when the budget ran out first.

    Leagues are made usable one after the other; then all of them go further back together.
    """
    try:
        for league in LEAGUES + BRIDGES:
            entry = _find_league(client, store, league, now)
            for season in reversed(entry["seasons"][-2:]):
                _refresh_list(client, store, league.code, entry["id"], season, now)
            if league in LEAGUES:
                enough = _first_fill(store, league.code, now)
                for back, kind, match in _wanted(store, league.code, now):
                    if back < enough:
                        _fetch(client, store, kind, match)
        rest = [(back, order, kind, match) for order, league in enumerate(LEAGUES)
                for back, kind, match in _wanted(store, league.code, now)]  # fmt: skip
        log(f"{len(rest)} requests needed to complete twelve months")
        for _, _, kind, match in sorted(rest):
            _fetch(client, store, kind, match)
    except BudgetSpent:
        log(f"daily budget used ({client.used} requests); the next run continues from here")
        return False
    log(f"up to date ({client.used} requests)")
    return True

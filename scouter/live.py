"""Today's players: `uv run python -m scouter.live`, after `python -m scouter` has built the model once.

The rating is the eight-stat model trained on the open 2017/18 data and tested on leagues it had not
seen (docs/evaluation.md). It only compares players inside one league and position, so differences in how
providers count do not matter. Two things then put everybody on one scale:

* Half of the link between club strength and rating is taken as the club's doing, as in the main model.
* A league that is one goal per match stronger adds 1/11 goal to each of its players. The league gaps
  rest on few matches between leagues, and this step cannot be tested with open data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import orjson
import polars as pl

from scouter import people
from scouter.highlightly import BRIDGES, LEAGUES, Client, Store, played, sync
from scouter.profiles import GROUP, POSITIONS
from scouter.ratings import BASIC, CLUB_EFFECT, K, standardise

MIN_MATCHES = 4  # per club: below this a league is not shown (docs/evaluation.md, section 5)
KEEPER_MATCHES = 8  # goalkeepers need more: after 4 matches their rating says next to nothing
STYLE = ["passes", "key_passes", "shots", "dribbles", "duels", "tackling", "interceptions"]
SOURCE = {
    "name": "Highlightly football API", "licence": "Highlightly terms, section 6.1", "url": "https://highlightly.net",
    "licence_url": "https://highlightly.net/terms/", "credit": "Changes: aggregated and modelled by Scouter.",
    "used_for": "Current matches, players and statistics",
}  # fmt: skip
BROAD = {"Goalkeeper": "GK", "Defender": "CB", "Midfielder": "CM", "Forward": "ST"}
ROLE = {
    "goalkeeper": "GK", "centre-back": "CB", "central defender": "CB", "left-back": "LB", "right-back": "RB",
    "defensive midfielder": "DM", "central midfielder": "CM", "attacking midfielder": "AM", "left winger": "LW",
    "right winger": "RW", "winger": "LW", "centre-forward": "ST", "striker": "ST",
}  # fmt: skip


def positions(rows: list[list[int]]) -> dict[int, str]:
    """Detailed position of each starter from the rows of the formation, listed left to right."""
    if len(rows) < 3 or len(rows[0]) != 1 or sum(map(len, rows)) != 11:
        return {}
    back, middle, front = rows[1], rows[2:-1], rows[-1]
    out = {rows[0][0]: "GK"}

    def put(row: list[int], names: list[str]) -> None:
        out.update(zip(row, names, strict=True))

    wide = len(back) >= 4
    put(back, ["LB", *["CB"] * (len(back) - 2), "RB"] if wide else ["CB"] * len(back))
    put(front, {1: ["ST"], 2: ["ST", "ST"], 3: ["LW", "ST", "RW"]}.get(len(front), ["ST"] * len(front)))
    for i, row in enumerate(middle):
        n, deepest, highest = len(row), i == 0, i == len(middle) - 1
        inner = ["CM"] * (n - 2)
        if n >= 4:
            flank = ("L", "R")
            side = "B" if not wide and deepest else "W"
            if n == 5:
                inner = ["CM", "DM", "CM"]
            put(row, [flank[0] + side, *inner, flank[1] + side])
        elif len(middle) == 1:
            put(row, {1: ["CM"], 2: ["DM", "CM"], 3: ["CM", "DM", "CM"]}[n])
        elif deepest:
            put(row, {1: ["DM"], 2: ["DM", "DM"], 3: ["CM", "DM", "CM"]}[n])
        elif highest:
            put(row, {1: ["AM"], 2: ["AM", "AM"], 3: ["LW", "AM", "RW"]}[n])
        else:
            put(row, ["CM"] * n)
    return out


def _table(store: Store, now: dt.datetime) -> tuple[pl.DataFrame, dict[int, Counter[str]], dict[str, dict[str, Any]]]:
    """One row per player and match, positions seen in lineups, and what each league covers."""
    rows, seen, cover = [], defaultdict[int, Counter[str]](Counter), {}
    for league in LEAGUES:
        matches = played(store, league.code, now)
        per_season = Counter(m["season"] for m in matches)
        if not matches:
            continue
        season = max((s for s, n in per_season.items() if n >= 30), default=max(per_season))
        clubs = {
            m[side]: m[f"{side}_name"] for m in matches if m["season"] == season for side in ("home", "away")
        }  # fmt: skip
        have: Counter[int] = Counter()
        newest = ""
        for m in matches:
            box = store.box(m["id"])
            if not box:
                continue
            have.update((m["home"], m["away"]))
            newest = max(newest, m["date"][:10])
            rows += [{**p, "league": league.code, "date": m["date"], "match": m["id"]} for p in box]
            for eleven in (store.lineup(m["id"]) or {}).values():
                for player, position in positions(eleven).items():
                    seen[player][position] += 1
        typical = float(np.median([have[c] for c in clubs]))
        cover[league.code] = {"clubs": clubs, "matches": typical, "updated": newest, "games": matches}
    schema = {"team": pl.Int64, "id": pl.Int64, "name": pl.String, "full": pl.String, "role": pl.String,
              "minutes": pl.Float64, "started": pl.Boolean, "league": pl.String, "date": pl.String, "match": pl.Int64,
              **{c: pl.Float64 for c in [*BASIC, "duels", "conceded", "xg", "xa", "xgot_faced"]}}  # fmt: skip
    return pl.DataFrame(rows, schema=schema), seen, cover


def strengths(
    store: Store, now: dt.datetime, cover: dict[str, dict[str, Any]]
) -> tuple[dict[int, float], dict[str, float]]:
    """Goals per match above an average club: the same ridge as the main model, on current results."""
    league_of = {club: code for code, c in cover.items() for m in c["games"] for club in (m["home"], m["away"])}
    clubs, leagues = sorted(league_of), sorted(cover)
    ci = {c: i for i, c in enumerate(clubs)}
    li = {name: len(clubs) + i for i, name in enumerate(leagues)}
    games = [(m, 1.0) for c in cover.values() for m in c["games"]]
    since = now - dt.timedelta(days=730)
    for bridge in BRIDGES:
        neutral = 0.0 if bridge.code == "CWC" else 1.0
        games += [(m, neutral) for m in store.matches(bridge.code) if m["date"][:10] >= since.date().isoformat()]
    x, y = [], []
    for m, home in games:
        if m["home"] not in league_of or m["away"] not in league_of or not m["goals"]:
            continue
        row = np.zeros(len(clubs) + len(leagues) + 1)
        row[ci[m["home"]]] += 1
        row[ci[m["away"]]] -= 1
        row[li[league_of[m["home"]]]] += 1
        row[li[league_of[m["away"]]]] -= 1
        row[-1] = home
        x.append(row)
        y.append(max(-4, min(4, m["goals"][0] - m["goals"][1])))
    design, target = np.array(x), np.array(y, dtype=float)
    penalty = np.diag([3.0] * len(clubs) + [12.0] * len(leagues) + [0.0])
    beta = np.linalg.solve(design.T @ design + penalty, design.T @ target)
    offset = {name: float(beta[i]) for name, i in li.items()}
    return {c: float(beta[ci[c]]) + offset[league_of[c]] for c in clubs}, offset


def _club(name: str) -> str:
    """The provider writes "Vasco DA Gama"."""
    return re.sub(r"\b(DA|DE|DO)\b", lambda m: m[0].lower(), name)


def rate_live(
    season: pl.DataFrame, basic: dict[str, Any], strength: dict[int, float], offset: dict[str, float]
) -> np.ndarray[Any, Any]:
    """Goals per 90 above an average player in the position, at a neutral club, across leagues."""
    group, league = season["group"].to_numpy(), season["league"].to_numpy()
    minutes = season["minutes"].to_numpy().astype(float)
    weights = np.array([basic["weights"][g] for g in group])
    rating = (standardise(season, BASIC, league) * weights).sum(axis=1)
    keeper = group == "GK"
    known = season["saved_minutes"].to_numpy().astype(float)
    saved = season["saved"].to_numpy() / np.maximum(known, 1) * 90
    for code in np.unique(league):
        i = keeper & (league == code) & (known > 0)
        if i.any():
            rating[i] = (saved[i] - np.average(saved[i], weights=known[i])) * known[i] / (known[i] + K["keeping"])
    inside = np.array([strength[t] - offset[c] for t, c in zip(season["team"], league, strict=True)])
    for g in np.unique(group):
        i = (group == g) & (minutes >= 300)
        if g == "GK" or i.sum() < 10:
            continue
        slope = CLUB_EFFECT * float(np.polyfit(inside[i], rating[i], 1, w=np.sqrt(minutes[i]))[0])
        j = group == g
        rating[j] -= max(slope, 0.0) * (inside[j] - np.average(inside[i], weights=minutes[i]))
    return np.asarray(rating + np.array([offset[c] for c in league]) / 11)


def build(store: Store, model: dict[str, Any], now: dt.datetime, wiki: dict[str, Any] | None = None,
          log: Any = print) -> dict[str, Any] | None:  # fmt: skip
    """The app's dataset, or None while no league has enough matches yet."""
    table, seen, cover = _table(store, now)
    for code, c in cover.items():
        ready = "shown" if c["matches"] >= MIN_MATCHES else f"waiting for {MIN_MATCHES}"
        log(f"{code}: {c['matches']:.0f} matches per club, newest {c['updated'] or 'none'} ({ready})")
    if not any(c["matches"] >= MIN_MATCHES for c in cover.values()):
        return None
    strength, offset = strengths(store, now, cover)
    cover = {code: c for code, c in cover.items() if c["matches"] >= MIN_MATCHES}
    club_name = {club: name for c in cover.values() for club, name in c["clubs"].items()}
    club_league = {club: code for code, c in cover.items() for club in c["clubs"]}
    sums = [*BASIC, "duels", "conceded", "xg", "xa"]
    season = (
        table.sort("date")
        # Shot quality is missing in some matches; those do not count for the keeper. Conceding nothing without
        # a value means no shot on target was faced.
        .with_columns(saved=pl.when(pl.col("xgot_faced").is_null() & (pl.col("conceded") == 0)).then(0.0)
                      .otherwise(pl.col("xgot_faced") - pl.col("conceded")))
        .group_by("id", maintain_order=True)
        .agg(pl.col("name", "full", "team").last(), pl.col("role").drop_nulls().mode().first(),
             pl.col("minutes").sum(), pl.col("started").sum(), pl.col(sums).sum(),
             saved=pl.col("saved").sum(), saved_minutes=pl.col("minutes").filter(pl.col("saved").is_not_null()).sum())
        .filter(pl.col("team").is_in(list(club_name)) & (pl.col("minutes") >= 90))
        .with_columns(league=pl.col("team").replace_strict(club_league, return_dtype=pl.String))
    )  # fmt: skip
    names_of = list(season.select("name", "full").iter_rows())
    if wiki is None:
        clubs = [{"id": c, "name": n, "league": club_league[c]} for c, n in sorted(club_name.items())]
        wiki = people.fetch(clubs, names_of, store.root / "wikidata.json", now.date())
    person: dict[int, dict[str, Any]] = {}
    for player, team, name, full in season.select("id", "team", "name", "full").iter_rows():
        hit = people.pick_person(name, full, wiki["clubs"].get(str(team), {}).get("qid"), wiki["names"])
        if hit:
            person[player] = hit

    shares: list[dict[str, float]] = []
    for player, role in season.select("id", "role").iter_rows():
        starts = seen.get(player)
        if starts:
            shares.append({p: n / starts.total() for p, n in starts.items()})
            continue
        # Never started a match we have a lineup for: use the position on Wikidata, if it agrees with the box score.
        named = [ROLE[r] for r in person.get(player, {}).get("roles", []) if r in ROLE]
        shares.append(
            {(named[0] if named and (role != "Goalkeeper") == (named[0] != "GK") else BROAD.get(role, "CM")): 1.0}
        )
    main = [max(POSITIONS, key=lambda p: s.get(p, 0)) for s in shares]
    season = season.with_columns(group=pl.Series([GROUP[p] for p in main]), tackling=pl.col("tackles"))
    rating = rate_live(season, model["basic"], strength, offset)
    style = standardise(season, STYLE, season["league"].to_numpy())
    enough = [code for code, c in cover.items() if c["matches"] >= KEEPER_MATCHES]
    rated = (season["group"] != "GK") | ((season["saved_minutes"] > 0) & season["league"].is_in(enough))

    players = []
    for i, p in enumerate(season.iter_rows(named=True)):
        born = person.get(p["id"], {}).get("born")
        age = round((now.date() - dt.date.fromisoformat(born)).days / 365.25, 1) if born else None
        players.append({
            "id": p["id"], "name": p["name"], "full": p["full"], "age": age, "foot": None,
            "height": None, "from": None, "team": p["team"], "minutes": round(p["minutes"]), "starts": p["started"],
            "position": main[i], "group": p["group"], "at": {k: round(v, 2) for k, v in shares[i].items() if v >= 0.1},
            "rating": round(float(rating[i]), 4) if rated[i] else 0,
            "sd": model["basic"]["sd"][p["group"]] if rated[i] else 0,
            "parts": [], "style": [round(float(z), 2) for z in style[i]], "stats": [],
            "goals": round(p["goals"]), "assists": round(p["assists"]),
        })  # fmt: skip
    regulars = [p for p in players if p["minutes"] >= min(600, 45 * cover[club_league[p["team"]]]["matches"])]
    aged = sum(p["age"] is not None for p in regulars) / max(1, len(regulars))
    log(f"{len(players)} players, {aged:.0%} of regulars with a known age")
    names = {league.code: league.name for league in LEAGUES}
    return {
        "season": "last 12 months", "live": True, "updated": max(c["updated"] for c in cover.values()),
        "built": now.isoformat(timespec="minutes"), "axes": {"style": STYLE, "stats": [], "parts": []},
        "leagues": [
            {"id": c, "name": names[c], "strength": round(offset[c], 3), "updated": cover[c]["updated"],
             "matches": int(cover[c]["matches"])}
            for c in names if c in cover
        ],
        "clubs": [
            {"id": c, "name": _club(n), "city": "", "league": club_league[c], "strength": round(strength[c], 3),
             "colours": wiki["clubs"].get(str(c), {}).get("colours", [])}
            for c, n in sorted(club_name.items(), key=lambda x: x[1])
        ],
        "slope": model["slope"], "average": model["average"], "basic": model["basic"],
        "sources": [SOURCE, *model["sources"]], "players": players,
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(prog="scouter.live", description=__doc__)
    parser.add_argument("--store", type=Path, default=Path("data/live"))
    parser.add_argument("--out", type=Path, default=Path("web/public/data"))
    parser.add_argument("--budget", type=int, default=int(os.getenv("HIGHLIGHTLY_DAILY_REQUESTS") or 95),
                        help="requests to use at most today (free plan: 100 a day)")  # fmt: skip
    parser.add_argument("--offline", action="store_true", help="rebuild from what is already stored")
    args = parser.parse_args()
    store, now = Store(args.store), dt.datetime.now(dt.UTC)
    key = os.getenv("HIGHLIGHTLY_API_KEY")
    if not args.offline:
        if not key:
            raise SystemExit("Set HIGHLIGHTLY_API_KEY (free key: https://highlightly.net/login), or use --offline.")
        sync(Client(key, args.budget), store, now)
    data = build(store, orjson.loads((args.out / "scouter.json").read_bytes()), now)
    if data is None:
        print("Not enough matches yet. Run again tomorrow, or raise --budget on a paid plan.")
        return
    (args.out / "live.json").write_bytes(orjson.dumps(data))
    print(f"wrote {args.out / 'live.json'}: {len(data['clubs'])} clubs, updated {data['updated']}")


if __name__ == "__main__":
    main()

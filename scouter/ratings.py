"""Player ratings: expected goals added per 90 above an average player in the same position.

rating = Σ over components of (player rate − position mean − club effect) × minutes / (minutes + K)

* Each component has its own K: the number of minutes at which half of what we see is signal. K was
  chosen by predicting the second half of the season from the first.
* Defensive value gets no weight. Between half-seasons it does not repeat at all, so crediting it would
  be noise presented as insight. Duel volume and success still show up in the style profile.
* Half of the link between club strength and output is treated as the club's doing, not the player's.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray
from scipy.stats import norm
from sklearn.linear_model import Ridge

from scouter.profiles import COMPONENTS, GROUPS

Array = NDArray[np.float64]
K = {"passing": 1000, "carrying": 5000, "chances": 700, "finishing": 5000, "keeping": 5000}
CLUB_SHARE = {"passing": 0.4, "chances": 0.6}
CLUB_EFFECT = 0.5
SD_K = 1500
SD_SCALE = 1.3  # fitted: the width that best predicts which of two players does better next half
BASIC = ["passes", "key_passes", "shots", "goals", "assists", "dribbles", "tackles", "interceptions"]
BASIC_K = 700
RIDGE = 30.0


def rate(frame: pl.DataFrame, column: str, suffix: str = "") -> Array:
    out = frame[column + suffix].to_numpy() / frame["minutes" + suffix].to_numpy() * 90
    return np.asarray(out, dtype=float)


def fit(frame: pl.DataFrame, strength: Array) -> dict[str, dict[str, Any]]:
    """Position means and club slopes, estimated on players with a fair number of minutes."""
    minutes = frame["minutes"].to_numpy().astype(float)
    group = frame["group"].to_numpy()
    params: dict[str, dict[str, Any]] = {}
    for g in GROUPS:
        i = (group == g) & (minutes >= 300)
        w = minutes[i]
        params[g] = {
            "mean": {c: float(np.average(rate(frame, c)[i], weights=w)) for c in COMPONENTS},
            "strength": float(np.average(strength[i], weights=w)),
            "slope": CLUB_EFFECT * float(np.polyfit(strength[i], rate(frame, "value")[i], 1, w=np.sqrt(w))[0]),
        }
    return params


def rate_players(frame: pl.DataFrame, strength: Array, params: dict[str, dict[str, Any]]) -> dict[str, Array]:
    """Rating per component, in goals per 90, as if everyone played for the same average club."""
    minutes = frame["minutes"].to_numpy().astype(float)
    group = frame["group"].to_numpy()
    out = {}
    for c, k in K.items():
        mean = np.array([params[g]["mean"][c] for g in group])
        share = np.array([(c == "passing") * 1.0 if g == "GK" else CLUB_SHARE.get(c, 0.0) for g in group])
        club = (
            share
            * np.array([params[g]["slope"] for g in group])
            * (strength - np.array([params[g]["strength"] for g in group]))
        )
        out[c] = (rate(frame, c) - mean - club) * minutes / (minutes + k)
    return out


def predict(frame: pl.DataFrame, talent: Array, strength: Array, params: dict[str, dict[str, Any]]) -> Array:
    """Expected value per 90 at a club of the given strength."""
    group = frame["group"].to_numpy()
    mean = np.array([sum(params[g]["mean"].values()) for g in group])
    slope = np.array([params[g]["slope"] for g in group])
    return np.asarray(mean + talent + slope * (strength - np.array([params[g]["strength"] for g in group])))


def standardise(frame: pl.DataFrame, columns: list[str], within: Array | None = None) -> Array:
    """Per-90 rates as z-scores inside each position (and league, if given), damped for few minutes."""
    minutes, group = frame["minutes"].to_numpy().astype(float), frame["group"].to_numpy()
    x = np.column_stack([rate(frame, c) for c in columns])
    keys = np.array([f"{g}|{w}" for g, w in zip(group, within, strict=True)]) if within is not None else group
    for key in np.unique(keys):
        i = keys == key
        mean = np.average(x[i], axis=0, weights=minutes[i])
        sd = np.sqrt(np.average((x[i] - mean) ** 2, axis=0, weights=minutes[i])) + 1e-9
        x[i] = (x[i] - mean) / sd
    return np.asarray(x * (minutes / (minutes + BASIC_K))[:, None])


def _halves(first: pl.DataFrame, second: pl.DataFrame) -> pl.DataFrame:
    joined = first.join(second, on="player", suffix="_2")
    return joined.filter((pl.col("minutes") >= 300) & (pl.col("minutes_2") >= 450))


def basic_model(first: pl.DataFrame, second: pl.DataFrame) -> dict[str, Any]:
    """Predict next-half value from eight basic stats, so that anybody's own file can be rated."""
    j = _halves(first, second)
    x = standardise(j, BASIC, j["last_league"].to_numpy())
    y, w, group = rate(j, "value", "_2"), j["minutes_2"].to_numpy(), j["group"].to_numpy()
    weights = {}
    for g in GROUPS:
        i = group == g
        model = Ridge(alpha=RIDGE).fit(x[i], y[i], sample_weight=w[i] / w.mean())
        weights[g] = [round(float(c), 5) for c in model.coef_]
    return {"stats": BASIC, "k": BASIC_K, "weights": weights}


def spread(j: pl.DataFrame, table: pl.DataFrame) -> tuple[dict[str, float], dict[str, float]]:
    """True talent variance (what repeats between halves) and match noise, per position."""
    group = j["group"].to_numpy()
    raw, later = rate(j, "value"), rate(j, "value", "_2")
    talent = {g: float(max(np.cov(raw[group == g], later[group == g])[0, 1], 0.0016)) for g in GROUPS}
    per_match = (
        table.filter(pl.col("minutes") >= 60)
        .join(j.select("player", "group"), on="player")
        .with_columns(v=pl.sum_horizontal(COMPONENTS))
    )
    within = per_match.with_columns(d=pl.col("v") - pl.col("v").mean().over("player"))
    noise = {g: float((within.filter(pl.col("group") == g)["d"].to_numpy() ** 2).mean()) for g in GROUPS}
    return talent, noise


def rating_sd(minutes: Array, group: Array, talent_var: dict[str, float]) -> Array:
    return SD_SCALE * np.sqrt(np.array([talent_var[g] for g in group]) * SD_K / (minutes + SD_K))


def evaluate(first: pl.DataFrame, second: pl.DataFrame, table: pl.DataFrame, strength: dict[int, float],
             movers: pl.DataFrame) -> dict[str, Any]:  # fmt: skip
    """Everything is fitted on the first half and scored on the second."""
    j = _halves(first, second)
    at = np.array([strength[t] for t in j["last_team"]])
    later_at = np.array([strength[t] for t in j["last_team_2"]])
    group, league = j["group"].to_numpy(), j["last_league"].to_numpy()
    y, w = rate(j, "value", "_2"), j["minutes_2"].to_numpy().astype(float)
    params = fit(j, at)
    talent = np.sum(list(rate_players(j, at, params).values()), axis=0)
    guess = predict(j, talent, later_at, params)
    mean = np.array([sum(params[g]["mean"].values()) for g in group])

    def unseen_league(columns: list[str]) -> Array:
        x, out = standardise(j, columns, league), np.zeros(len(j))
        for g in GROUPS:
            for held in np.unique(league):
                tr, te = (group == g) & (league != held), (group == g) & (league == held)
                model = Ridge(alpha=RIDGE).fit(x[tr], y[tr], sample_weight=w[tr] / w.mean())
                out[te] = model.predict(x[te])
        return out

    def row(name: str, p: Array) -> dict[str, Any]:
        within = [np.corrcoef(p[group == g], y[group == g])[0, 1] if np.ptp(p[group == g]) else 0.0 for g in GROUPS]
        size = [(group == g).sum() for g in GROUPS]
        return {
            "model": name,
            "rmse": round(float(np.sqrt(np.average((y - p) ** 2, weights=w))), 4),
            "correlation": round(float(np.average(within, weights=size)), 3),
        }

    report: dict[str, Any] = {
        "players": len(j),
        "forecast": [
            row("position average", mean), row("raw first-half value", rate(j, "value")),
            row("goals + assists (unseen league)", unseen_league(["goals", "assists"])),
            row("eight basic stats (unseen league)", unseen_league(BASIC)), row("Scouter rating", guess),
        ],
        "by_position": {
            g: round(float(np.corrcoef(guess[group == g], y[group == g])[0, 1]), 2) for g in GROUPS
        },
    }  # fmt: skip

    # Is "72% likely to be better" right 72% of the time? Same-position pairs, second half as the judge.
    talent_var, noise = spread(j, table)
    sd = rating_sd(j["minutes"].to_numpy().astype(float), group, talent_var)
    rng = np.random.default_rng(7)
    said, happened = [], []
    for g in GROUPS:
        index = np.flatnonzero(group == g)
        a, b = rng.choice(index, 6000), rng.choice(index, 6000)
        a, b = a[a != b], b[a != b]
        total = np.sqrt(sd[a] ** 2 + sd[b] ** 2 + noise[g] * 90 * (1 / w[a] + 1 / w[b]))
        p = norm.cdf((guess[a] - guess[b]) / total)
        flip = p < 0.5
        said.append(np.where(flip, 1 - p, p))
        happened.append(np.where(flip, y[a] < y[b], y[a] > y[b]))
    p, hit = np.concatenate(said), np.concatenate(happened)
    report["calibration"] = [
        {"from": round(lo, 2), "said": round(float(p[i].mean()), 3), "happened": round(float(hit[i].mean()), 3),
         "pairs": int(i.sum())}
        for lo in np.arange(0.5, 1, 0.1) if (i := (p >= lo) & (p < lo + 0.1)).sum() >= 50
    ]  # fmt: skip

    # The real question: players who changed club mid-season, rated on the old club, judged at the new one.
    old_at = np.array([strength[t] for t in movers["team"]])
    new_at = np.array([strength[t] for t in movers["team_2"]])
    moved = np.sum(list(rate_players(movers, old_at, params).values()), axis=0)
    truth, mw = rate(movers, "value", "_2"), movers["minutes_2"].to_numpy()
    base = np.array([sum(params[g]["mean"].values()) for g in movers["group"]])

    def error(p: Array) -> float:
        return round(float(np.sqrt(np.average((truth - p) ** 2, weights=mw))), 4)

    report["movers"] = {
        "players": len(movers),
        "rmse": {"position average": error(base), "raw value at old club": error(rate(movers, "value")),
                 "Scouter rating": error(predict(movers, moved, new_at, params))},
    }  # fmt: skip
    return report

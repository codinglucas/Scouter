"""Action values: how much each on-ball action changes the chance of scoring and conceding.

This follows the VAEP idea (Decroos et al., KDD 2019), re-implemented here: two classifiers estimate
P(score) and P(concede) within the next ten actions, and an action is worth the change it causes.
Shots also get an expected-goals value so that lucky and unlucky finishing can be separated later.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from scouter.events import KIND

Array = NDArray[np.float64]
WINDOW = 10
PENALTY_XG = 0.76


def _geometry(x: Array, y: Array) -> tuple[Array, Array]:
    dx, dy = (100 - x) * 1.05, (y - 50) * 0.68
    return np.hypot(dx, dy), np.arctan2(np.abs(dy), np.maximum(dx, 0.1))


def features(a: pl.DataFrame) -> Array:
    """The current action and the two before it, seen from the current team's side of the pitch."""
    col = {c: a[c].to_numpy() for c in ("match", "period", "team", "kind", "ok", "x", "y", "ex", "ey", "sec")}
    out: list[Any] = []
    n = len(a)
    for lag in range(3):
        index = np.maximum(np.arange(n) - lag, 0)
        valid = (col["match"][index] == col["match"]) & (col["period"][index] == col["period"])
        same = col["team"][index] == col["team"]

        def side(name: str, index: Any = index, valid: Any = valid, same: Any = same) -> Array:
            value = col[name][index].astype(float)
            return np.asarray(np.where(valid, np.where(same, value, 100 - value), np.nan))

        ex, ey = side("ex"), side("ey")
        distance, angle = _geometry(ex, ey)
        out += [np.where(valid, col["kind"][index], np.nan), np.where(valid, col["ok"][index], np.nan)]
        out += [side("x"), side("y"), ex, ey, distance, angle]
        if lag:
            out += [np.where(valid, same, np.nan), np.where(valid, col["sec"] - col["sec"][index], np.nan)]
    return np.column_stack(out).astype(np.float32)


def labels(a: pl.DataFrame) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """Does the acting team score / concede within the next WINDOW actions (this one included)?"""
    match, team = a["match"].to_numpy(), a["team"].to_numpy()
    goal, own = a["goal"].to_numpy(), a["own_goal"].to_numpy()
    n = len(a)
    scores, concedes = np.zeros(n, bool), np.zeros(n, bool)
    alive = np.ones(n, bool)
    for lag in range(WINDOW):
        index = np.minimum(np.arange(n) + lag, n - 1)
        ok = (np.arange(n) + lag < n) & (match[index] == match) & alive
        same = team[index] == team
        scores |= ok & ((goal[index] & same) | (own[index] & ~same))
        concedes |= ok & ((goal[index] & ~same) | (own[index] & same))
        alive &= ~(goal[index] | own[index])
    return scores, concedes


def _model(seed: int = 0) -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        max_iter=120, learning_rate=0.1, max_leaf_nodes=31, min_samples_leaf=200,
        categorical_features=[0, 8, 18], early_stopping=False, random_state=seed,
    )  # fmt: skip


def _shot_features(shots: pl.DataFrame, placement: bool) -> Array:
    distance, angle = _geometry(shots["x"].to_numpy().astype(float), shots["y"].to_numpy().astype(float))
    columns = [distance, angle, distance * angle, np.log(distance + 1), shots["header"].to_numpy()]
    if placement:  # where on goal it went: 1-9 are the on-target zones
        zone = shots["zone"].to_numpy()
        columns += [zone == z for z in range(1, 10)]
    return np.column_stack(columns).astype(float)


def _xg(shots: pl.DataFrame, target: pl.DataFrame, placement: bool = False) -> Array:
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500))
    model.fit(_shot_features(shots, placement), shots["goal"].to_numpy())
    return np.asarray(model.predict_proba(_shot_features(target, placement))[:, 1])


def _scores(name: str, truth: Any, p: Any) -> dict[str, Any]:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return {
        "model": name,
        "log_loss": round(float(log_loss(truth, p)), 5),
        "brier": round(float(brier_score_loss(truth, p)), 5),
        "auc": round(float(roc_auc_score(truth, p)), 4) if len(np.unique(p)) > 1 else 0.5,
    }


def evaluate(a: pl.DataFrame, x: Array, scores: Any, concedes: Any) -> dict[str, Any]:
    """Time split: learn on the first part of the season, test on matches played after it."""
    cut = a["date"].sort()[len(a) // 2]
    train, test = (a["date"] <= cut).to_numpy(), (a["date"] > cut).to_numpy()
    report: dict[str, Any] = {"split_date": str(cut), "test_actions": int(test.sum())}
    for name, y in (("score", scores), ("concede", concedes)):
        location = make_pipeline(StandardScaler(), LogisticRegression())
        columns = [2, 3, 6, 7]
        location.fit(x[train][:, columns], y[train])
        report[name] = [
            _scores("constant rate", y[test], np.full(test.sum(), y[train].mean())),
            _scores("location only (logistic)", y[test], location.predict_proba(x[test][:, columns])[:, 1]),
            _scores("gradient boosting", y[test], _model().fit(x[train], y[train]).predict_proba(x[test])[:, 1]),
        ]
    shots = a.with_columns(train=pl.Series(train)).filter((pl.col("kind") == KIND["shot"]) & ~pl.col("penalty"))
    fit, held = shots.filter(pl.col("train")), shots.filter(~pl.col("train"))
    truth = held["goal"].to_numpy()
    report["xg"] = [
        _scores("constant rate", truth, np.full(len(held), fit["goal"].to_numpy().mean())),
        _scores("shot location", truth, _xg(fit, held)),
    ]
    return report


def value_actions(build: Path) -> dict[str, Any]:
    """Add `value` (scoring minus conceding, shots excluded), `xg` and `psxg`; return the evaluation."""
    matches = pl.read_parquet(build / "matches.parquet").select("match", "date")
    a = pl.read_parquet(build / "actions.parquet").join(matches, on="match", maintain_order="left")
    x = features(a)
    scores, concedes = labels(a)
    report = evaluate(a, x, scores, concedes)

    # Cross-fitting by match: no action is valued by a model that saw the goal it led to.
    fold = a["match"].to_numpy() % 2
    p_score, p_concede = np.zeros(len(a)), np.zeros(len(a))
    for held in (0, 1):
        for target, y in ((p_score, scores), (p_concede, concedes)):
            model = _model().fit(x[fold != held], y[fold != held])
            target[fold == held] = model.predict_proba(x[fold == held])[:, 1]

    match, period, team = (a[c].to_numpy() for c in ("match", "period", "team"))
    same = team[1:] == team[:-1]
    linked = (match[1:] == match[:-1]) & (period[1:] == period[:-1])
    linked &= ~(a["goal"].to_numpy()[:-1] | a["own_goal"].to_numpy()[:-1])
    before = np.zeros(len(a))
    before_concede = np.zeros(len(a))
    before[1:] = np.where(linked, np.where(same, p_score[:-1], p_concede[:-1]), 0)
    before_concede[1:] = np.where(linked, np.where(same, p_concede[:-1], p_score[:-1]), 0)
    is_set_piece = np.isin(a["kind"].to_numpy(), [KIND["corner"], KIND["throw_in"], KIND["goal_kick"]])
    is_set_piece |= a["kind"].to_numpy() == KIND["free_kick"]
    before = np.where(is_set_piece, p_score, before)  # winning the restart is not the taker's doing
    before_concede = np.where(is_set_piece, p_concede, before_concede)
    value = (p_score - before) - (p_concede - before_concede)

    shot = (a["kind"] == KIND["shot"]).to_numpy()
    xg, psxg = np.zeros(len(a)), np.zeros(len(a))
    open_shot = shot & ~a["penalty"].to_numpy()
    on_target = open_shot & (a["ok"].to_numpy() | a["goal"].to_numpy())
    for held in (0, 1):
        fit, target_mask = open_shot & (fold != held), open_shot & (fold == held)
        xg[target_mask] = _xg(a.filter(pl.Series(fit)), a.filter(pl.Series(target_mask)))
        fit, target_mask = on_target & (fold != held), on_target & (fold == held)
        psxg[target_mask] = _xg(a.filter(pl.Series(fit)), a.filter(pl.Series(target_mask)), placement=True)
    xg[shot & a["penalty"].to_numpy()] = PENALTY_XG
    a.with_columns(value=pl.Series(np.where(shot, 0.0, value)), xg=pl.Series(xg), psxg=pl.Series(psxg)).write_parquet(
        build / "valued.parquet"
    )
    return report

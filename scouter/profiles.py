"""Player seasons: positions played, box statistics and value by component."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from scouter.events import KIND

POSITIONS = ["GK", "CB", "LB", "RB", "DM", "CM", "AM", "LW", "RW", "ST"]
GROUP = {"GK": "GK", "CB": "CB", "LB": "FB", "RB": "FB", "DM": "DM", "CM": "CM", "AM": "AM",
         "LW": "W", "RW": "W", "ST": "ST"}  # fmt: skip
GROUPS = ["GK", "CB", "FB", "DM", "CM", "AM", "W", "ST"]
COMPONENTS = ["passing", "carrying", "defending", "chances", "finishing", "keeping"]
PASSES = [KIND[k] for k in ("pass", "cross", "launch", "smart", "head_pass")]
SET_PIECES = [KIND[k] for k in ("free_kick", "corner", "throw_in", "goal_kick")]
CARRIES = [KIND[k] for k in ("take_on", "touch", "accel")]
DEFENCE = [KIND[k] for k in ("tackle", "aerial", "loose", "clearance", "foul")]
# Counting columns; every rate the app shows is built from these.
COUNTS = ["passes", "passes_ok", "long", "progressive", "key_passes", "crosses", "dribbles", "dribbles_ok",
          "shots", "goals", "assists", "tackles", "interceptions", "clearances", "aerials", "aerials_ok",
          "fouls", "box_touches"]  # fmt: skip


def position_expr() -> pl.Expr:
    """Wyscout only gives GK/DF/MD/FW, so the detailed position comes from where the player acted."""
    wide, x, left = (pl.col("cy") - 50).abs(), pl.col("cx"), pl.col("cy") < 50

    def flank(name: str) -> pl.Expr:
        return pl.when(left).then(pl.lit("L" + name)).otherwise(pl.lit("R" + name))

    centre = pl.when(x < 49.5).then(pl.lit("DM")).when(x < 59.5).then(pl.lit("CM")).otherwise(pl.lit("AM"))
    return (
        pl.when(pl.col("role") == "GK").then(pl.lit("GK"))
        .when(pl.col("role") == "DF").then(pl.when(wide >= 28).then(flank("B")).otherwise(pl.lit("CB")))
        .when(pl.col("role") == "MD").then(
            pl.when((wide >= 28) & (x < 56)).then(flank("B"))
            .when((wide >= 25) | ((wide >= 18) & (x >= 60))).then(flank("W"))
            .otherwise(centre))
        .otherwise(pl.when(wide >= 15).then(flank("W")).when(x < 61).then(pl.lit("AM")).otherwise(pl.lit("ST")))
    )  # fmt: skip


def match_table(build: Path) -> pl.DataFrame:
    """One row per player per match: minutes, position, counts and value components."""
    a = pl.read_parquet(build / "valued.parquet")
    apps = pl.read_parquet(build / "appearances.parquet")
    players = pl.read_parquet(build / "players.parquet").select("player", "role")
    matches = pl.read_parquet(build / "matches.parquet").select("match", "date", "league", "home", "away")
    kind, ok = pl.col("kind"), pl.col("ok")
    is_pass, live = kind.is_in(PASSES), ~pl.col("penalty")
    value = pl.col("value")
    progress = (pl.col("ex") - pl.col("x")) * 1.05
    stats = a.group_by("match", "player").agg(
        cx=pl.col("x").mean(), cy=pl.col("y").mean(), actions=pl.len(),
        passes=is_pass.sum(), passes_ok=(is_pass & ok).sum(),
        long=((kind == KIND["launch"]) | (is_pass & pl.col("high"))).sum(),
        progressive=(is_pass & ok & (progress >= 15) & (pl.col("ex") > 45)).sum(),
        key_passes=pl.col("key_pass").sum(), crosses=(kind == KIND["cross"]).sum(),
        dribbles=(kind == KIND["take_on"]).sum(), dribbles_ok=((kind == KIND["take_on"]) & ok).sum(),
        shots=((kind == KIND["shot"]) & live).sum(), goals=pl.col("goal").sum(), assists=pl.col("assist").sum(),
        tackles=(kind == KIND["tackle"]).sum(), interceptions=pl.col("interception").sum(),
        clearances=(kind == KIND["clearance"]).sum(), aerials=(kind == KIND["aerial"]).sum(),
        aerials_ok=((kind == KIND["aerial"]) & ok).sum(), fouls=(kind == KIND["foul"]).sum(),
        box_touches=((pl.col("x") >= 84) & (pl.col("y") - 50).abs().le(30)).sum(),
        passing=value.filter(kind.is_in(PASSES + SET_PIECES)).sum(),
        carrying=value.filter(kind.is_in(CARRIES)).sum(), defending=value.filter(kind.is_in(DEFENCE)).sum(),
        chances=pl.col("xg").filter(live).sum(),
        finishing=(pl.col("goal").cast(pl.Float64) - pl.col("xg")).filter(live & (kind == KIND["shot"])).sum(),
    )  # fmt: skip
    # Keepers: goals prevented on the shots they faced, given how good each on-target shot was.
    faced = (
        a.filter((kind == KIND["shot"]) & live & (ok | pl.col("goal")))
        .join(matches.select("match", "home", "away"), on="match")
        .with_columns(team=pl.when(pl.col("team") == pl.col("home")).then("away").otherwise("home"))
        .group_by("match", "team")
        .agg(faced=pl.len(), conceded=pl.col("goal").sum(), psxg=pl.col("psxg").sum())
    )
    table = (
        apps.join(stats, on=["match", "player"], how="inner")
        .join(players, on="player").join(matches.select("match", "date", "league"), on="match")
        .join(faced, on=["match", "team"], how="left")
        .with_columns(pl.col("faced", "conceded", "psxg").fill_null(0))
        .with_columns(
            pl.when(pl.col("role") == "GK").then(pl.col("faced", "conceded", "psxg") * pl.col("minutes") / 90)
            .otherwise(0.0)
        )
        .with_columns(keeping=pl.col("psxg") - pl.col("conceded"))
    )  # fmt: skip
    # A single match is noisy, so blend its average location with the player's season average.
    season = [((pl.col(c) * pl.col("actions")).sum() / pl.col("actions").sum()).over("player") for c in ("cx", "cy")]
    return table.with_columns(
        cx=0.5 * pl.col("cx") + 0.5 * season[0], cy=0.5 * pl.col("cy") + 0.5 * season[1]
    ).with_columns(position=position_expr())


def aggregate(table: pl.DataFrame, by: list[str]) -> pl.DataFrame:
    """Season (or half-season) totals with the main position and the share of minutes in each."""
    totals = table.group_by(by).agg(
        pl.col("minutes").sum(), pl.len().alias("matches"), pl.col("started").sum().alias("starts"),
        pl.col(COUNTS + COMPONENTS + ["faced", "conceded"]).sum(),
        pl.col("team").sort_by("date").last().alias("last_team"),
        pl.col("league").sort_by("date").last().alias("last_league"),
    )  # fmt: skip
    shares = (
        table.group_by([*by, "position"]).agg(pl.col("minutes").sum())
        .pivot("position", index=by, values="minutes").fill_null(0)
    )  # fmt: skip
    shares = shares.with_columns(pl.lit(0).alias(p) for p in POSITIONS if p not in shares.columns)
    total = pl.sum_horizontal(POSITIONS)
    shares = shares.select(*by, *[(pl.col(p) / total).alias(f"at_{p}") for p in POSITIONS])
    out = totals.join(shares, on=by)
    grid = out.select([f"at_{p}" for p in POSITIONS]).to_numpy()
    main = [POSITIONS[i] for i in np.argmax(grid, axis=1)]
    return out.with_columns(
        position=pl.Series(main), group=pl.Series([GROUP[p] for p in main]),
        value=pl.sum_horizontal(COMPONENTS),
    )  # fmt: skip

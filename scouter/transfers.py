"""What really happened next: club spells from Wikidata (CC0), matched by birth date and name.

Used only to test the recommendations (did real clubs sign these players in summer 2018?) and
never as a model input, because it is information from after the season.
"""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import polars as pl
from anyascii import anyascii
from rapidfuzz import fuzz

from scouter.sources import UA, batches, sparql

PEOPLE = """
SELECT ?p ?name ?dob (GROUP_CONCAT(DISTINCT ?alt; separator="|") AS ?alts) WHERE {
  VALUES ?dob { %s }
  ?p wdt:P569 ?dob ; wdt:P106 wd:Q937857 ; rdfs:label ?name . FILTER(LANG(?name) IN ("en", "mul"))
  OPTIONAL { ?p skos:altLabel ?alt . FILTER(LANG(?alt) IN ("en", "mul")) }
} GROUP BY ?p ?name ?dob"""
SPELLS = """
SELECT ?p ?club ?clubName ?start ?end ?acq WHERE {
  VALUES ?p { %s }
  ?p p:P54 ?s . ?s ps:P54 ?club ; pq:P580 ?start .
  OPTIONAL { ?s pq:P582 ?end } OPTIONAL { ?s pq:P1642 ?acq }
  ?club rdfs:label ?clubName . FILTER(LANG(?clubName) = "en")
  FILTER NOT EXISTS { ?club wdt:P31/wdt:P279* wd:Q6979593 }
}"""
NOISE = r"\b(fc|cf|sc|ac|afc|as|ss|ssc|us|rc|rcd|cd|ud|sd|ca|sv|vfb|vfl|tsg|bsc|sl|calcio|club|de|futbol|football|" \
        r"1899|1846|1907|05|04|96|1|05|09|real|stade|olympique)\b"  # fmt: skip


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", anyascii(text).lower()).split())


def name_score(short: str, full: str, candidate: str) -> float:
    """Token overlap on the full name; the short name ("L. Messi") settles long Iberian names."""
    a, b = plain(full), plain(candidate)
    last = plain(short).split()[-1]
    score = fuzz.token_set_ratio(a, b) / 100
    return score if last in b.split() else score * 0.85


def fetch(build: Path) -> None:
    active = pl.read_parquet(build / "appearances.parquet").select("player").unique()
    players = pl.read_parquet(build / "players.parquet").join(active, on="player")
    by_dob: dict[str, list[dict[str, str]]] = {}
    spells = []
    with httpx.Client(headers={"User-Agent": UA}, timeout=120) as http:
        for chunk in batches(sorted(players["born"].unique()), 220):
            values = " ".join(f'"{d}T00:00:00Z"^^xsd:dateTime' for d in chunk)
            for row in sparql(PEOPLE % values, http):
                by_dob.setdefault(row["dob"][:10], []).append(row)
        links = []
        for p in players.iter_rows(named=True):
            scored = sorted(
                (
                    max(name_score(p["short"], p["name"], n) for n in [row["name"], *row["alts"].split("|")] if n),
                    row["p"].rsplit("/", 1)[1],
                )
                for row in by_dob.get(p["born"], [])
            )
            if scored and scored[-1][0] >= 0.8 and (len({q for _, q in scored if _ >= 0.8}) == 1):
                links.append({"player": p["player"], "qid": scored[-1][1], "match_score": scored[-1][0]})
        for group in batches([link["qid"] for link in links], 250):
            spells += sparql(SPELLS % " ".join(f"wd:{q}" for q in group), http)
    pl.DataFrame(links).write_parquet(build / "wikidata_links.parquet")
    pl.DataFrame(
        [
            {
                "qid": s["p"].rsplit("/", 1)[1], "club_qid": s["club"].rsplit("/", 1)[1], "club": s["clubName"],
                "start": s["start"][:10], "end": s.get("end", "")[:10] or None,
                "loan": s.get("acq", "").endswith("Q2914547"),
            }
            for s in spells
        ],
        schema={"qid": pl.String, "club_qid": pl.String, "club": pl.String, "start": pl.String, "end": pl.String,
                "loan": pl.Boolean},
    ).unique().write_parquet(build / "wikidata_spells.parquet")  # fmt: skip


def club_ids(build: Path) -> pl.DataFrame:
    """Our club -> Wikidata club: the one most of its 2017/18 players were at in January 2018."""
    spells, links = (
        pl.read_parquet(build / "wikidata_spells.parquet"),
        pl.read_parquet(build / "wikidata_links.parquet"),
    )
    apps = pl.read_parquet(build / "appearances.parquet").select("player", "team").unique()
    during = (pl.col("start") <= "2018-02-01") & (pl.col("end").is_null() | (pl.col("end") >= "2018-01-01"))
    return (
        apps.join(links, on="player").join(spells.filter(during), on="qid")
        .group_by("team", "club_qid").len().sort(["len", "club_qid"], descending=True)
        .group_by("team", maintain_order=True).first().select("team", "club_qid")
    )  # fmt: skip


def colours(build: Path) -> None:
    """Official club colours, where Wikidata has them."""
    clubs = club_ids(build)
    values = " ".join(f"wd:{q}" for q in clubs["club_qid"])
    query = f"SELECT ?c ?hex WHERE {{ VALUES ?c {{ {values} }} ?c wdt:P6364 ?k . ?k wdt:P465 ?hex }}"
    with httpx.Client(headers={"User-Agent": UA}, timeout=60) as http:
        rows = sparql(query, http)
    pl.DataFrame(
        sorted({(r["c"].rsplit("/", 1)[1], "#" + r["hex"].lower()) for r in rows}),
        schema=["club_qid", "hex"], orient="row",
    ).join(clubs, on="club_qid").write_parquet(build / "colours.parquet")  # fmt: skip


def summer_2018(build: Path) -> pl.DataFrame:
    """Who left in summer 2018 and, if it was to one of the 98 clubs, where to (`to`, else null).

    Only players still appearing in March 2018 or later count, so winter moves are not mistaken for
    summer ones. Wikidata often stores just the year, which is why any 2018 start date is accepted
    when the club is new for the player.
    """
    spells, links = (
        pl.read_parquet(build / "wikidata_spells.parquet"),
        pl.read_parquet(build / "wikidata_links.parquet"),
    )
    clubs = club_ids(build)
    apps = pl.read_parquet(build / "appearances.parquet").join(
        pl.read_parquet(build / "matches.parquet").select("match", "date"), on="match"
    )
    last = apps.sort("date").group_by("player").agg(pl.col("team").last(), pl.col("date").last())
    last = last.filter(pl.col("date") >= pl.date(2018, 3, 1)).join(links, on="player")
    was_at = apps.select("player", "team").unique().join(clubs, on="team").select("player", "club_qid")
    new = (
        last.join(spells.filter(pl.col("start").str.starts_with("2018") & (pl.col("start") < "2018-10-15")), on="qid")
        .filter(~((pl.col("start") > "2018-01-01") & (pl.col("start") < "2018-05-01")))
        .join(was_at, on=["player", "club_qid"], how="anti")
        .join(clubs.rename({"team": "to"}), on="club_qid", how="left")
        .sort("start").group_by("player", maintain_order=True).last()
    )  # fmt: skip
    # A known spell covering the season is needed to call somebody a stayer.
    known = last.join(spells, on="qid").select("player").unique()
    return known.join(new.select("player", "to", "club", "loan"), on="player", how="left").with_columns(
        moved=pl.col("club").is_not_null()
    )

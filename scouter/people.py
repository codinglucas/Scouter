"""Birth dates, usual positions and club colours for current squads, from Wikidata (CC0)."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx
import orjson
from rapidfuzz import fuzz

from scouter.sources import UA, batches, sparql
from scouter.transfers import plain

COUNTRY = {"BRA": "Q155", "ENG": "Q145", "ESP": "Q29", "ITA": "Q38", "GER": "Q183", "FRA": "Q142"}
CLUBS = """
SELECT ?c ?n (GROUP_CONCAT(DISTINCT ?name; separator="|") AS ?names)
  (GROUP_CONCAT(DISTINCT ?hex; separator="|") AS ?hexes) WHERE {
  ?c wdt:P31 ?kind ; wdt:P17 wd:%s ; wikibase:sitelinks ?n . FILTER(?n >= 15)
  VALUES ?kind { wd:Q476028 wd:Q103229495 wd:Q15944511 }
  { ?c rdfs:label ?name } UNION { ?c skos:altLabel ?name } FILTER(LANG(?name) IN ("en", "mul"))
  OPTIONAL { ?c wdt:P6364 ?k . ?k wdt:P465 ?hex }
} GROUP BY ?c ?n"""
SQUADS = """
SELECT ?club ?p ?dob (GROUP_CONCAT(DISTINCT ?name; separator="|") AS ?names)
  (GROUP_CONCAT(DISTINCT ?role; separator="|") AS ?roles) WHERE {
  VALUES ?club { %s }
  ?p p:P54 ?s ; wdt:P569 ?dob . ?s ps:P54 ?club . FILTER(?dob > "1980-01-01T00:00:00Z"^^xsd:dateTime)
  OPTIONAL { ?s pq:P580 ?start } OPTIONAL { ?s pq:P582 ?end }
  FILTER(!BOUND(?end) || ?end >= "%s"^^xsd:dateTime) FILTER NOT EXISTS { ?p wdt:P21 wd:Q6581072 }
  FILTER(BOUND(?end) || ?start >= "2012-01-01T00:00:00Z"^^xsd:dateTime)
  { ?p rdfs:label ?name } UNION { ?p skos:altLabel ?name } FILTER(LANG(?name) IN ("en", "mul"))
  OPTIONAL { ?p wdt:P413 ?r . ?r rdfs:label ?role . FILTER(LANG(?role) = "en") }
} GROUP BY ?club ?p ?dob"""
FILLER = {"fc", "cf", "sc", "ac", "afc", "ec", "se", "cr", "ca", "club", "clube", "de", "do", "da", "futebol",
          "regatas",
          "esporte", "football", "calcio", "sv", "ssc", "as", "ss", "rc", "rcd", "ud", "cd", "sd"}  # fmt: skip


def _core(name: str) -> str:
    words = [w for w in plain(name).split() if w not in FILLER]
    return " ".join(words) or plain(name)


def pick_club(name: str, clubs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Best name match; the better known club wins a tie ("Atletico" in Brazil)."""
    target = _core(name)
    scored = [(max(fuzz.token_sort_ratio(target, _core(n)) for n in c["names"]), c["fame"], c["qid"], c) for c in clubs]
    best = max(scored, key=lambda s: s[:3], default=None)
    return best[3] if best and best[0] >= 84 else None


def same_person(short: str, full: str, names: list[str]) -> float:
    """1 for an equal name, less for "Y. Fofana" against "Yahia Fofana", 0 when they cannot be the same."""
    best = 0.0
    for ours in {plain(short), plain(full)}:
        words = ours.split()
        for theirs in map(plain, names):
            other = theirs.split()
            if not words or not other:
                continue
            if ours == theirs:
                return 1.0
            if len(words[0]) == 1 and len(words) > 1:
                if words[0] == other[0][0] and " ".join(words[1:]) in theirs:
                    best = max(best, 0.9)
            elif len(words) > 1 and len(other) > 1 and (set(words) <= set(other) or set(other) <= set(words)):
                best = max(best, 0.88)
            elif len(words) > 1 and words[-1] == other[-1]:
                best = max(best, 0.85 * fuzz.token_sort_ratio(ours, theirs) / 100)
    return best


def match_people(squad: list[tuple[int, str, str]], people: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Link a club's players to Wikidata. Two equally good candidates mean no link rather than a guess."""
    pairs = sorted(
        ((same_person(short, full, p["names"]), player, p["qid"], p) for player, short, full in squad for p in people),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    tied: dict[tuple[float, int], set[str]] = defaultdict(set)
    for score, player, qid, _ in pairs:
        tied[(score, player)].add(qid)
    out: dict[int, dict[str, Any]] = {}
    taken: set[str] = set()
    for score, player, qid, person in pairs:
        if score < 0.7:
            break
        if player in out or qid in taken or len(tied[(score, player)] - taken) > 1:
            continue
        out[player] = person
        taken.add(qid)
    return out


def fetch(clubs: list[dict[str, Any]], path: Path, today: dt.date) -> dict[str, Any]:
    """Wikidata squads for our clubs ({id, name, league}), kept for 30 days."""
    known = orjson.loads(path.read_bytes()) if path.exists() else None
    ids = {str(c["id"]) for c in clubs}
    if known and ids <= set(known["asked"]) and (today - dt.date.fromisoformat(known["at"])).days < 30:
        return dict(known)
    out: dict[str, Any] = {"at": today.isoformat(), "asked": sorted(ids), "clubs": {}, "people": {}}
    with httpx.Client(headers={"User-Agent": UA}, timeout=120) as http:
        for league in sorted({c["league"] for c in clubs}):
            rows = sparql(CLUBS % COUNTRY[league], http)
            options = [
                {"qid": r["c"].rsplit("/", 1)[1], "fame": int(r["n"]), "names": r["names"].split("|"),
                 "colours": sorted({"#" + h.lower() for h in r.get("hexes", "").split("|") if h})}
                for r in rows
            ]  # fmt: skip
            for club in (c for c in clubs if c["league"] == league):
                if hit := pick_club(club["name"], options):
                    out["clubs"][str(club["id"])] = {"qid": hit["qid"], "colours": hit["colours"]}
        since = f"{today - dt.timedelta(days=400)}T00:00:00Z"
        for group in batches(sorted({c["qid"] for c in out["clubs"].values()}), 12):
            for r in sparql(SQUADS % (" ".join(f"wd:{q}" for q in group), since), http):
                out["people"].setdefault(r["club"].rsplit("/", 1)[1], []).append(
                    {"qid": r["p"].rsplit("/", 1)[1], "born": r["dob"][:10], "names": r["names"].split("|"),
                     "roles": [x for x in r.get("roles", "").split("|") if x]}
                )  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orjson.dumps(out))
    return out

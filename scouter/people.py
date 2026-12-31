"""Birth dates, usual positions and club colours for current players, from Wikidata (CC0).

Wikidata's squad lists are often years old, so players are looked up by their full names instead.
"""

from __future__ import annotations

import datetime as dt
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
NAMES = """
SELECT ?name ?p ?dob (GROUP_CONCAT(DISTINCT ?club; separator="|") AS ?clubs)
  (GROUP_CONCAT(DISTINCT ?role; separator="|") AS ?roles) WHERE {
  VALUES ?name { %s }
  { ?p rdfs:label ?name } UNION { ?p skos:altLabel ?name }
  ?p wdt:P106 wd:Q937857 ; wdt:P569 ?dob . FILTER(?dob > "1982-01-01T00:00:00Z"^^xsd:dateTime)
  FILTER NOT EXISTS { ?p wdt:P21 wd:Q6581072 }
  OPTIONAL { ?p wdt:P54 ?club } OPTIONAL { ?p wdt:P413 ?r . ?r rdfs:label ?role . FILTER(LANG(?role) = "en") }
} GROUP BY ?name ?p ?dob"""
LANGUAGES = ("en", "pt", "pt-br", "es", "mul", "fr")
KEEP_DAYS = 90
FILLER = {
    "fc", "cf", "sc", "ac", "afc", "ec", "se", "cr", "ca", "fr", "fbpa", "club", "clube", "de", "do", "da", "e",
    "futebol", "regatas", "esporte", "esportiva", "sociedade", "associacao", "foot", "ball", "football", "calcio",
    "sv", "ssc", "as", "ss", "rc", "rcd", "ud", "cd", "sd",
}  # fmt: skip


def _core(name: str) -> str:
    words = [w for w in plain(name.replace(".", "")).split() if w not in FILLER]
    return " ".join(words) or plain(name)


def pick_club(name: str, clubs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Best name match; the better known club wins a tie ("Atletico" in Brazil)."""
    target = _core(name)
    scored = [(max(fuzz.token_sort_ratio(target, _core(n)) for n in c["names"]), c["fame"], c["qid"], c) for c in clubs]
    best = max(scored, key=lambda s: s[:3], default=None)
    return best[3] if best and best[0] >= 84 else None


def pick_person(
    short: str, full: str, club: str | None, known: dict[str, list[dict[str, Any]]]
) -> dict[str, Any] | None:
    """The one footballer who can be meant, or None: no age is better than a namesake's age."""
    by_full = {p["qid"]: p for p in known.get(full, [])}
    by_short = {p["qid"]: p for p in known.get(short, [])}
    both = by_full | by_short
    at_club = [p for p in both.values() if club and club in p["clubs"]]
    options = [at_club, [by_full[q] for q in by_full.keys() & by_short.keys()] if full != short else []]
    if len(plain(full).split()) >= 2:
        options.append(list(by_full.values()))
    for found in options:
        if found:
            return found[0] if len(found) == 1 else None
    return None


def fetch(clubs: list[dict[str, Any]], players: list[tuple[str, str]], path: Path, today: dt.date) -> dict[str, Any]:
    """Wikidata entries for our clubs ({id, name, league}) and player names; only new ones are looked up."""
    known = orjson.loads(path.read_bytes()) if path.exists() else {}
    if "names" not in known or (today - dt.date.fromisoformat(known["at"])).days > KEEP_DAYS:
        known = {"at": today.isoformat(), "clubs": {}, "names": {}}
    with httpx.Client(headers={"User-Agent": UA}, timeout=120) as http:
        for league in sorted({c["league"] for c in clubs if str(c["id"]) not in known["clubs"]}):
            rows = sparql(CLUBS % COUNTRY[league], http)
            options = [
                {"qid": r["c"].rsplit("/", 1)[1], "fame": int(r["n"]), "names": r["names"].split("|"),
                 "colours": sorted({"#" + h.lower() for h in r.get("hexes", "").split("|") if h})}
                for r in rows
            ]  # fmt: skip
            for club in (c for c in clubs if c["league"] == league):
                hit = pick_club(club["name"], options)
                known["clubs"][str(club["id"])] = {"qid": hit["qid"], "colours": hit["colours"]} if hit else {}
        new = sorted({n for pair in players for n in pair if n} - set(known["names"]))
        for group in batches(new, 120):
            values = " ".join(f"{orjson.dumps(n).decode()}@{lang}" for n in group for lang in LANGUAGES)
            found: dict[str, dict[str, Any]] = {n: {} for n in group}
            for r in sparql(NAMES % values, http):
                qid = r["p"].rsplit("/", 1)[1]
                found[r["name"]][qid] = {
                    "qid": qid, "born": r["dob"][:10], "roles": [x for x in r["roles"].split("|") if x],
                    "clubs": [c.rsplit("/", 1)[1] for c in r["clubs"].split("|") if c],
                }  # fmt: skip
            known["names"] |= {n: list(people.values()) for n, people in found.items()}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(orjson.dumps(known))
    path.write_bytes(orjson.dumps(known))
    return dict(known)

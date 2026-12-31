"""Download the open datasets Scouter is built on. Every source here is CC BY 4.0 or CC0.

Nothing else may be added without a licence that allows redistribution of derived data;
see docs/data-sources.md.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Iterable
from pathlib import Path

import httpx

UA = "Scouter/1.0 (open football research; offline build)"
RAW = Path("data/open")

# Pappalardo et al. 2019, "Soccer match event dataset", CC BY 4.0, doi:10.6084/m9.figshare.c.4415000
WYSCOUT = {
    "players.json": ("15073721", "f28ddf6326281efeda6488b2169f5609"),
    "teams.json": ("15073697", "1381ff9449f21105090729cf0e086b5b"),
    "matches.zip": ("14464622", "51d80beb17480919f69a53a0152c2d71"),
    "events.zip": ("14464685", "7c20e8647e7eda58d7838a0c7b1ec6ab"),
}
# openfootball/champions-league, CC0 1.0
OPENFOOTBALL = "https://raw.githubusercontent.com/openfootball/champions-league/master/{season}/cl.txt"
EURO_SEASONS = ("2016-17", "2017-18")
WIKIDATA = "https://query.wikidata.org/sparql"


def _md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(raw: Path = RAW) -> None:
    """Download whatever is missing. Wyscout files must match the checksums figshare publishes."""
    raw.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as http:
        for name, (file_id, md5) in WYSCOUT.items():
            path = raw / name
            if not (path.exists() and _md5(path) == md5):
                with http.stream("GET", f"https://ndownloader.figshare.com/files/{file_id}") as response:
                    response.raise_for_status()
                    with path.open("wb") as handle:
                        for chunk in response.iter_bytes(1 << 20):
                            handle.write(chunk)
                if _md5(path) != md5:
                    path.unlink()
                    raise RuntimeError(f"{name}: checksum mismatch, refusing to use it")
        for season in EURO_SEASONS:
            path = raw / f"cl_{season}.txt"
            if not path.exists():
                response = http.get(OPENFOOTBALL.format(season=season))
                response.raise_for_status()
                path.write_text(response.text)


def sparql(query: str, http: httpx.Client, tries: int = 4) -> list[dict[str, str]]:
    """One Wikidata query (CC0). Sequential, with backoff, as their usage policy asks."""
    for attempt in range(tries):
        response = http.post(WIKIDATA, data={"query": query}, headers={"Accept": "application/sparql-results+json"})
        if response.status_code == 200:
            rows = response.json()["results"]["bindings"]
            time.sleep(1)
            return [{key: cell["value"] for key, cell in row.items()} for row in rows]
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Wikidata query failed: HTTP {response.status_code}")


def batches[T](items: Iterable[T], size: int) -> Iterable[list[T]]:
    chunk: list[T] = []
    for item in items:
        chunk.append(item)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk

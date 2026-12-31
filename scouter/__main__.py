"""Rebuild everything from the open sources: `uv run python -m scouter`."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import orjson

from scouter import events, export, profiles, sources, transfers, value


def main() -> None:
    parser = argparse.ArgumentParser(prog="scouter", description=__doc__)
    parser.add_argument("--raw", type=Path, default=sources.RAW)
    parser.add_argument("--build", type=Path, default=Path("data/build"))
    parser.add_argument("--out", type=Path, default=Path("web/public/data"))
    parser.add_argument("--refresh-wikidata", action="store_true", help="query Wikidata again")
    parser.add_argument("--from", dest="start", choices=["events", "values", "export"], default="events",
                        help="skip earlier steps that are already built")  # fmt: skip
    args = parser.parse_args()
    began = time.perf_counter()

    def log(step: str) -> None:
        print(f"[{time.perf_counter() - began:6.1f}s] {step}", flush=True)

    report_path = args.build / "value_report.json"
    log("downloading open data")
    sources.fetch(args.raw)
    if args.start == "events":
        log("parsing events")
        events.build(args.raw, args.build)
    if args.start in ("events", "values"):
        log("training and testing the action-value model")
        report_path.write_bytes(orjson.dumps(value.value_actions(args.build)))
    if args.refresh_wikidata or not (args.build / "wikidata_spells.parquet").exists():
        log("reading club spells from Wikidata (about 3 minutes)")
        transfers.fetch(args.build)
    if args.refresh_wikidata or not (args.build / "colours.parquet").exists():
        transfers.colours(args.build)
    if args.start != "export":
        log("building player profiles")
        profiles.match_table(args.build).write_parquet(args.build / "player_matches.parquet")
    log("rating players and exporting")
    export.export(args.raw, args.build, args.out, orjson.loads(report_path.read_bytes()))
    log(f"done: {args.out}")


if __name__ == "__main__":
    main()

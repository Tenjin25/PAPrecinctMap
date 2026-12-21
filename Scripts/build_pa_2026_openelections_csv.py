#!/usr/bin/env python3
"""Combine verified 2026 county precinct returns into the 2024 CSV layout."""

from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/Openelections/2026"
INPUTS = (
    BASE / "20261103__pa__general__precinct_county_official.csv",
    BASE / "20261103__pa__general__district_races_county_official.csv",
)
OUTPUT = BASE / "20261103__pa__general__precinct_official.csv"
MANIFEST = ROOT / "data/precinct_returns_manifest.json"


def main() -> None:
    fields = None
    rows = []
    seen = set()
    for path in INPUTS:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if fields is None:
                fields = reader.fieldnames
            elif reader.fieldnames != fields:
                raise ValueError(f"Incompatible 2026 precinct CSV columns: {path}")
            for row in reader:
                key = tuple(row[field] for field in ("county", "precinct", "office", "district", "party", "candidate"))
                if key in seen:
                    raise ValueError(f"Duplicate 2026 precinct candidate: {key}")
                if not row["votes"].isdigit():
                    raise ValueError(f"Non-numeric 2026 precinct vote: {key}")
                seen.add(key)
                rows.append(row)
    if not fields or not rows:
        raise ValueError("2026 precinct inputs are empty")
    rows.sort(key=lambda row: (row["county"], row["precinct"], row["office"], row["district"],
                               row["party"], row["candidate"]))
    with OUTPUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entry = next(item for item in manifest["years"] if item["year"] == 2026)
    entry["openelections_output"] = OUTPUT.relative_to(ROOT).as_posix()
    entry["openelections_rows"] = len(rows)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows):,} 2026 precinct candidate rows across {len({r['county'] for r in rows})} counties")


if __name__ == "__main__":
    main()

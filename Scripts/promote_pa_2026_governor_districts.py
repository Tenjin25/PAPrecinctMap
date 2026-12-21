"""Publish audited 2026 governor district estimates in the app data folder."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/district_aggregation_work/2026"
TARGET = ROOT / "data/district_contests"
EXPECTED = {"congressional": 17, "state_house": 203, "state_senate": 50}


def main():
    manifest_path = TARGET / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for scope, count in EXPECTED.items():
        filename = f"{scope}_governor_2026.json"
        payload = json.loads((WORK / filename).read_text(encoding="utf-8"))
        if len(payload["general"]["results"]) != count:
            raise ValueError(f"{scope}: expected {count} districts")
        if payload["meta"]["allocation_audit"]["unallocated_votes"]:
            raise ValueError(f"{scope}: unresolved votes remain")
        payload["meta"]["allocation_audit"]["detail_file"] = (
            "../district_aggregation_work/2026/governor_block_estimate_audit.json"
        )
        (TARGET / filename).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        manifest["files"] = [
            row for row in manifest["files"]
            if not (row["scope"] == scope and row["contest_type"] == "governor" and row["year"] == 2026)
        ]
        manifest["files"].append({
            "scope": scope,
            "contest_type": "governor",
            "year": 2026,
            "file": filename,
            "districts": count,
            "rows": count,
        })
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

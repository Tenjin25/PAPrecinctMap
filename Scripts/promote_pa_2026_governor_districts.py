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
        if "district_calibration_source" in payload["meta"]["allocation_audit"]:
            payload["meta"]["allocation_audit"]["district_calibration_source"] = (
                "../source_reports/2026_general/state_navigate_governor_district_controls.csv"
            )
        (TARGET / filename).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        entry = {
            "scope": scope,
            "contest_type": "governor",
            "year": 2026,
            "file": filename,
            "districts": count,
            "rows": count,
        }
        matches = [index for index, row in enumerate(manifest["files"])
                   if row["scope"] == scope and row["contest_type"] == "governor"
                   and row["year"] == 2026]
        if len(matches) != 1:
            raise ValueError(f"{scope}: expected one manifest entry, got {len(matches)}")
        manifest["files"][matches[0]] = entry
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

"""Publish certified 2026 congressional and legislative race totals by district."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from candidate_name_normalizer import normalize_node


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TARGET = DATA / "district_contests"
SOURCE = DATA / "source_reports/2026_general/pa_official_district_race_county_controls.csv"
API = "https://www.electionreturns.pa.gov/api/ElectionReturn/GetCountyData"
COUNTIES = (
    "ADAMS ALLEGHENY ARMSTRONG BEAVER BEDFORD BERKS BLAIR BRADFORD BUCKS BUTLER CAMBRIA CAMERON CARBON CENTRE CHESTER CLARION CLEARFIELD CLINTON COLUMBIA CRAWFORD CUMBERLAND DAUPHIN DELAWARE ELK ERIE FAYETTE FOREST FRANKLIN FULTON GREENE HUNTINGDON INDIANA JEFFERSON JUNIATA LACKAWANNA LANCASTER LAWRENCE LEBANON LEHIGH LUZERNE LYCOMING MCKEAN MERCER MIFFLIN MONROE MONTGOMERY MONTOUR NORTHAMPTON NORTHUMBERLAND PERRY PHILADELPHIA PIKE POTTER SCHUYLKILL SNYDER SOMERSET SULLIVAN SUSQUEHANNA TIOGA UNION VENANGO WARREN WASHINGTON WAYNE WESTMORELAND WYOMING YORK"
).split()
OFFICES = {
    "Representative in Congress": ("congressional", "us_house", 17),
    "Representative in the General Assembly": ("state_house", "state_house", 203),
    "Senator in the General Assembly": ("state_senate", "state_senate", 25),
}
PRECINCT_OFFICES = {"U.S. House": "congressional", "State House": "state_house",
                    "State Senate": "state_senate"}


def fetch(county: str) -> list[dict]:
    query = urlencode({"countyName": county, "methodName": "GetCountyData", "electionid": 117,
                       "electiontype": "G", "isactive": 1})
    request = Request(f"{API}?{query}", headers={"User-Agent": "PAPrecinctMap/1.0"})
    with urlopen(request, timeout=40) as response:
        document = json.load(response)
    document = json.loads(document) if isinstance(document, str) else document
    election = document.get("Election", {})
    groups = next(iter(election.values()), []) if len(election) == 1 else []
    if not groups:
        raise ValueError(f"{county}: missing official county return")
    rows = []
    for group in groups:
        for office, batches in group.items():
            if office not in OFFICES:
                continue
            scope, _, _ = OFFICES[office]
            for batch in batches:
                for district in batch.get("Districts", []):
                    match = re.match(r"\s*(\d+)", district.get("District", ""))
                    if not match:
                        raise ValueError(f"{county}: invalid {office} district label")
                    for candidate in district.get("Candidates", []):
                        raw_party = candidate.get("PartyName", "").strip().upper()
                        party = "DEM" if raw_party in {"D/R", "DEM/REP"} else (
                            "REP" if raw_party in {"R/D", "REP/DEM"} else raw_party)
                        rows.append({
                            "county": county, "scope": scope, "district": str(int(match.group(1))),
                            "party": party, "official_party": raw_party,
                            "candidate": " ".join(candidate.get("CandidateName", "").split()).title(),
                            "votes": int(candidate.get("Votes") or 0),
                        })
    return rows


def main() -> None:
    with ThreadPoolExecutor(max_workers=8) as pool:
        county_rows = list(pool.map(fetch, COUNTIES))
    rows = sorted((row for group in county_rows for row in group),
                  key=lambda r: (r["county"], r["scope"], int(r["district"]), r["party"], r["candidate"]))
    if len({row["county"] for row in rows}) != 67:
        raise ValueError("Expected district race returns from all 67 counties")
    by_district = defaultdict(list)
    for row in rows:
        by_district[(row["scope"], row["district"])].append(row)
    expected = {scope: count for scope, _, count in OFFICES.values()}
    for scope, count in expected.items():
        observed = {district for item_scope, district in by_district if item_scope == scope}
        required = {str(i) for i in (range(2, 51, 2) if scope == "state_senate" else range(1, count + 1))}
        if observed != required:
            raise ValueError(f"{scope}: expected districts {sorted(required)}, got {sorted(observed)}")

    # Reconcile each county/district/party present in the precinct subset.
    precinct_path = DATA / "Openelections/2026/20261103__pa__general__district_races_county_official.csv"
    precinct = Counter()
    with precinct_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["office"] in PRECINCT_OFFICES and row["party"] != "WRI":
                bucket = row["party"] if row["party"] in {"DEM", "REP"} else "OTHER"
                precinct[(row["county"], PRECINCT_OFFICES[row["office"]], row["district"], bucket)] += int(row["votes"])
    official = Counter()
    for row in rows:
        bucket = row["party"] if row["party"] in {"DEM", "REP"} else "OTHER"
        official[(row["county"], row["scope"], row["district"], bucket)] += row["votes"]
    # State county API reports named candidates but omits write-ins in some counties.
    mismatches = [(key, votes, official[key]) for key, votes in precinct.items()
                  if votes != official[key]]
    if mismatches:
        raise ValueError(f"Precinct subset disagrees with official county controls: {mismatches[:12]}")

    manifest_path = TARGET / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    retrieved_at = datetime.now(timezone.utc).isoformat()
    outputs = {}
    for office, (scope, contest_type, count) in OFFICES.items():
        results = {}
        for district in sorted((d for s, d in by_district if s == scope), key=int):
            candidates = by_district[(scope, district)]
            party_votes = Counter()
            names = defaultdict(Counter)
            for row in candidates:
                party = row["party"]
                bucket = "DEM" if party.startswith("DEM") else "REP" if party.startswith("REP") else "OTHER"
                party_votes[bucket] += row["votes"]
                names[bucket][row["candidate"]] += row["votes"]
            dem, rep, other = (party_votes[bucket] for bucket in ("DEM", "REP", "OTHER"))
            total = dem + rep + other
            margin = abs(dem - rep)
            results[district] = {
                "dem_votes": dem, "rep_votes": rep, "other_votes": other,
                "total_votes": total,
                "dem_candidate": names["DEM"].most_common(1)[0][0] if names["DEM"] else "",
                "rep_candidate": names["REP"].most_common(1)[0][0] if names["REP"] else "",
                "winner": "D" if dem > rep else "R" if rep > dem else "",
                "margin": margin, "margin_pct": margin / total * 100 if total else 0.0,
            }
        filename = f"{scope}_{contest_type}_2026.json"
        outputs[filename] = {
            "scope": scope, "contest_type": contest_type, "year": 2026,
            "meta": {"districts_observed": len(results), "districts_expected": count,
                     "coverage_percent": 100.0, "status": "official",
                     "source": "Pennsylvania Department of State county district returns",
                     "source_url": API, "retrieved_at": retrieved_at,
                     "vote_note": "State API named-candidate totals; write-ins are not consistently reported in county data",
                     "county_controls_file": "../source_reports/2026_general/pa_official_district_race_county_controls.csv"},
            "general": {"results": results},
        }
        manifest["files"] = [item for item in manifest["files"] if not (
            item["scope"] == scope and item["contest_type"] == contest_type and item["year"] == 2026)]
        manifest["files"].append({"scope": scope, "contest_type": contest_type,
                                  "year": 2026, "file": filename, "districts": count, "rows": count})

    SOURCE.parent.mkdir(parents=True, exist_ok=True)
    with SOURCE.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("county", "scope", "district", "party", "official_party", "candidate", "votes"), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for filename, payload in outputs.items():
        normalize_node(payload)
        (TARGET / filename).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print({name: len(payload["general"]["results"]) for name, payload in outputs.items()})
    print(f"Reconciled {len(precinct)} precinct named-party county/district totals")


if __name__ == "__main__":
    main()

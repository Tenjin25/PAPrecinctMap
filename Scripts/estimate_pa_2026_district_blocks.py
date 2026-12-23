#!/usr/bin/env python3
"""Estimate unresolved 2026 governor district votes and calibrate split areas."""

from __future__ import annotations

import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
WORK = DATA / "district_aggregation_work/2026"
SCOPES = ("congressional", "state_house", "state_senate")
OFFICES = {"U.S. House": "congressional", "State House": "state_house", "State Senate": "state_senate"}
MONTGOMERY_SPLIT_IDS = {
    ("congressional", "MONTGOMERY - 0911710"): "401103",  # Lower Merion 11-3
    ("congressional", "MONTGOMERY - UNMATCHED Horsham 4-1"): "360401",
    ("state_house", "MONTGOMERY - 0913060"): "540201",  # Upper Dublin 2-1
}
DISTRICT_CONTROLS = DATA / "source_reports/2026_general/state_navigate_governor_district_controls.csv"
# The user-provided State Navigate CSV supplies district totals, not precinct returns.
# Each pair below changes only the estimate for the named split county/precinct.
CALIBRATION_GROUPS = (
    ("state_house", ("68", "110"), "BRADFORD", ""),
    ("state_house", ("151", "153"), "MONTGOMERY", "MONTGOMERY - 0913060"),
    ("state_senate", ("25", "35"), "CENTRE", "CENTRE - 027150"),
)


def csv_rows(path: Path):
    with path.open(newline="", encoding="utf-8") as handle:
        yield from csv.DictReader(handle)


def allocations(votes: int, weights: dict[str, int]) -> dict[str, int]:
    total = sum(weights.values())
    if not total:
        raise ValueError("Cannot allocate without block voting-age population")
    base = {district: votes * weight // total for district, weight in weights.items()}
    remainders = sorted(weights, key=lambda district: (-(votes * weights[district] % total), int(district)))
    for district in remainders[:votes - sum(base.values())]:
        base[district] += 1
    assert sum(base.values()) == votes
    return base


def calibrate_estimates(estimate, estimated_rows):
    controls = {}
    for row in csv_rows(DISTRICT_CONTROLS):
        dem = int(row["dem_votes"])
        rep = int(row["rep_votes"])
        total = int(row["total_votes"])
        if min(dem, rep, total - dem - rep) < 0:
            raise ValueError(f"Invalid district control: {row}")
        key = (row["scope"], row["district"])
        if key in controls:
            raise ValueError(f"Duplicate district control: {key}")
        controls[key] = {"DEM": dem, "REP": rep, "LIB": total - dem - rep}

    used = set()
    for scope, districts, county, precinct in CALIBRATION_GROUPS:
        for party in ("DEM", "REP", "LIB"):
            deltas = {
                district: controls[(scope, district)][party] - estimate[(scope, district)][party]
                for district in districts
            }
            if sum(deltas.values()) != 0:
                raise ValueError(f"District controls do not conserve {scope} {party}: {deltas}")
            for district, delta in deltas.items():
                matches = [row for row in estimated_rows if row["scope"] == scope
                           and row["district"] == district and row["party"] == party
                           and row["county"] == county and row["precinct"] == precinct]
                if len(matches) != 1 or matches[0]["votes"] + delta < 0:
                    raise ValueError(f"Cannot calibrate {(scope, district, party)}: {matches}")
                matches[0]["votes"] += delta
                matches[0]["method"] = "state_navigate_district_control_calibrated_estimate"
                estimate[(scope, district)][party] += delta
        used.update((scope, district) for district in districts)
    if used != set(controls):
        raise ValueError(f"Unexpected district controls: {set(controls) - used}")
    for key, votes in controls.items():
        if dict(estimate[key]) != votes:
            raise ValueError(f"District control mismatch: {key}")


def main() -> None:
    source = json.loads((WORK / "governor_allocation_audit.json").read_text(encoding="utf-8"))
    features = json.loads((DATA / "pa_current_voting_districts.geojson").read_text(encoding="utf-8"))["features"]
    precinct_vtds = defaultdict(set)
    for feature in features:
        prop = feature["properties"]
        if prop.get("VTD20"):
            precinct_vtds[(prop["county_norm"], prop["precinct_norm"])].add((prop["COUNTYFP"], prop["VTD20"]))

    block_to_vtd = {}
    for row in csv_rows(DATA / "crosswalks/pa_block20_to_vtd20.csv"):
        block_to_vtd[row["block"]] = (row["countyfp_dst"], row["dst_vtd"])
    vap = {}
    with gzip.open(DATA / "crosswalks/pa_block20_vap.csv.gz", "rt", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            vap[row["block"]] = int(row["vap"] or 0)
    weights = defaultdict(Counter)
    county_weights = defaultdict(Counter)
    for scope in SCOPES:
        for row in csv_rows(DATA / f"crosswalks/pa_block20_to_{scope}_2022.csv"):
            vtd = block_to_vtd.get(row["block"])
            if vtd:
                district = str(int(row["district"]))
                weights[(scope, vtd)][district] += vap.get(row["block"], 0)
                county_weights[(scope, vtd[0])][district] += vap.get(row["block"], 0)

    explicit = defaultdict(set)
    congressional_turnout = defaultdict(Counter)
    for row in csv_rows(DATA / "Openelections/2026/20261103__pa__general__district_races_county_official.csv"):
        scope = OFFICES.get(row["office"])
        if scope:
            explicit[(scope, row["county"], row["precinct"])].add(row["district"])
            if scope == "congressional":
                congressional_turnout[(row["county"], row["precinct"])][row["district"]] += int(row["votes"])

    montgomery_gis = json.loads((DATA / "source_reports/2026_general/montgomery_voting_district_attributes.json").read_text(encoding="utf-8-sig"))["features"]
    montgomery_weights = defaultdict(Counter)
    for item in montgomery_gis:
        precinct_number = item["Precinct_Number"]
        for scope, field in (("congressional", "CD_2022"), ("state_house", "PA_House_2022")):
            raw = item[field]
            if raw and str(raw)[0].isdigit():
                district = str(int("".join(char for char in str(raw) if char.isdigit())))
                montgomery_weights[(scope, precinct_number)][district] += int(item["Registered_Voters"] or 0)

    estimate = defaultdict(Counter)
    for row in source["governor_districts"]:
        estimate[(row["scope"], row["district"])].update(row["votes"])
    estimated_rows = []
    still_unresolved = defaultdict(list)
    for scope, items in source["governor_unresolved"].items():
        for item in items:
            county, precinct = item["county"], item["precinct"]
            gis_id = MONTGOMERY_SPLIT_IDS.get((scope, precinct)) if county == "MONTGOMERY" else None
            district_weights = montgomery_weights.get((scope, gis_id), Counter()) if gis_id else Counter()
            method = "county_registered_voter_estimate" if district_weights else "2020_block_vap_estimate"
            allowed = explicit.get((scope, county, precinct), set())
            if not district_weights:
                vtds = precinct_vtds.get((county, precinct), set())
                if len(vtds) == 1:
                    candidate_weights = weights.get((scope, next(iter(vtds))), Counter())
                    if candidate_weights and (not allowed or set(candidate_weights) == allowed):
                        district_weights = candidate_weights
            if not district_weights and scope == "congressional":
                turnout = congressional_turnout.get((county, precinct), Counter())
                if len(turnout) > 1 and all(votes > 0 for votes in turnout.values()):
                    district_weights = turnout
                    method = "same_election_congressional_race_turnout_estimate"
            if not district_weights or (allowed and set(district_weights) != allowed):
                still_unresolved[scope].append({**item, "reason": "no_unique_current_vtd20_or_valid_turnout"})
                continue
            if sum(district_weights.values()) == 0:
                still_unresolved[scope].append({**item, "reason": "zero_block_vap"})
                continue
            for party, vote_count in item["votes"].items():
                parts = allocations(vote_count, district_weights)
                for district, votes in parts.items():
                    estimate[(scope, district)][party] += votes
                    estimated_rows.append({"scope": scope, "county": county, "precinct": precinct,
                                           "district": district, "party": party, "votes": votes,
                                           "method": method})

    bradford = source["bradford_state_house_county_votes_unassigned"]
    bradford_weights = county_weights[("state_house", "015")]
    if set(bradford_weights) != {"68", "110"}:
        raise ValueError(f"Unexpected Bradford state House block districts: {dict(bradford_weights)}")
    for party, vote_count in bradford.items():
        for district, votes in allocations(vote_count, bradford_weights).items():
            estimate[("state_house", district)][party] += votes
            estimated_rows.append({"scope": "state_house", "county": "BRADFORD", "precinct": "",
                                   "district": district, "party": party, "votes": votes,
                                   "method": "2020_county_block_vap_estimate"})

    calibrate_estimates(estimate, estimated_rows)

    result = {
        "status": "estimated_not_certified_district_totals",
        "weight_source": "2020 Census block voting-age population, Montgomery County split precinct registered voters, 2026 congressional race turnout, and user-provided State Navigate district controls for three split areas",
        "exact_source": "governor_allocation_audit.json",
        "district_calibration_source": "../source_reports/2026_general/state_navigate_governor_district_controls.csv",
        "districts": [{"scope": scope, "district": district, "votes": dict(sorted(votes.items())),
                       "total_votes": sum(votes.values())}
                      for (scope, district), votes in sorted(estimate.items(), key=lambda item: (item[0][0], int(item[0][1])))],
        "estimated_contributions": estimated_rows,
        "still_unresolved": dict(still_unresolved),
        "still_unresolved_votes": {
            scope: dict(sum((Counter(item["votes"]) for item in still_unresolved[scope]), Counter()))
            for scope in SCOPES
        },
    }
    (WORK / "governor_block_estimate_audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    controls = json.loads((DATA / "contests/governor_2026.json").read_text(encoding="utf-8"))
    statewide = {
        "DEM": sum(row["dem_votes"] for row in controls["rows"]),
        "REP": sum(row["rep_votes"] for row in controls["rows"]),
        "LIB": sum(row["other_votes"] for row in controls["rows"]),
    }
    for scope, expected_districts in (("congressional", 17), ("state_house", 203), ("state_senate", 50)):
        scope_rows = [row for row in result["districts"] if row["scope"] == scope]
        if len(scope_rows) != expected_districts:
            raise ValueError(f"{scope}: expected {expected_districts} districts, got {len(scope_rows)}")
        unassigned = result["still_unresolved_votes"][scope]
        assigned_total = sum(row["total_votes"] for row in scope_rows)
        estimated_total = sum(row["votes"] for row in estimated_rows if row["scope"] == scope)
        if assigned_total + sum(unassigned.values()) != sum(statewide.values()):
            raise ValueError(f"{scope}: vote conservation failed")
        formatted = {}
        for row in scope_rows:
            dem = row["votes"].get("DEM", 0)
            rep = row["votes"].get("REP", 0)
            other = row["votes"].get("LIB", 0)
            total = dem + rep + other
            margin = abs(dem - rep)
            formatted[row["district"]] = {
                "dem_votes": dem,
                "rep_votes": rep,
                "other_votes": other,
                "total_votes": total,
                "dem_candidate": "Josh Shapiro",
                "rep_candidate": "Stacy Garrity",
                "winner": "D" if dem > rep else "R" if rep > dem else "",
                "margin": float(margin),
                "margin_pct": margin / total * 100 if total else 0.0,
            }
        payload = {
            "scope": scope,
            "contest_type": "governor",
            "year": 2026,
            "meta": {
                "districts_observed": len(formatted),
                "districts_expected": expected_districts,
                "coverage_percent": len(formatted) / expected_districts * 100,
                "vote_coverage_percent": assigned_total / sum(statewide.values()) * 100,
                "exact_vote_percent": (assigned_total - estimated_total) / sum(statewide.values()) * 100,
                "status": "estimated_complete_allocation" if not unassigned else "partial_estimate",
                "source": "verified 2026 precinct returns + certified whole-county governor controls + audited split-precinct estimates",
                "allocation_audit": {
                    "source_votes": sum(statewide.values()),
                    "allocated_votes": assigned_total,
                    "unallocated_votes": sum(unassigned.values()),
                    "unallocated_votes_by_party": unassigned,
                    "estimated_vote_contributions": estimated_total,
                    "detail_file": "governor_block_estimate_audit.json",
                    **({"district_calibration_source": "../../source_reports/2026_general/state_navigate_governor_district_controls.csv"}
                       if scope != "congressional" else {}),
                },
            },
            "general": {"results": formatted},
        }
        (WORK / f"{scope}_governor_2026.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
    print("Estimated precincts by scope:", {scope: len({(r["county"], r["precinct"]) for r in estimated_rows
                                                        if r["scope"] == scope and r["precinct"]}) for scope in SCOPES})
    print("Still unresolved:", {scope: len(still_unresolved[scope]) for scope in SCOPES})


if __name__ == "__main__":
    main()

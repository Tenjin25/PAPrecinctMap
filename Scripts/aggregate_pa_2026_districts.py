#!/usr/bin/env python3
"""Audit 2026 district rollups without assigning ambiguous precincts."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/Openelections"
OUT = ROOT / "data/district_aggregation_work/2026"
SCOPES = {"U.S. House": "congressional", "State House": "state_house", "State Senate": "state_senate"}
COUNTY_DISTRICT_INDEX = {"congressional": 0, "state_senate": 1, "state_house": 2}
MISSING_COUNTY_DISTRICTS = {
    "BRADFORD": ("9", "23", None),
    "CLARION": ("15", "21", "63"),
    "COLUMBIA": ("9", "27", "109"),
    "MCKEAN": ("15", "25", "67"),
    "SULLIVAN": ("9", "23", "84"),
    "WYOMING": ("9", "20", "110"),
}
# County reports use abbreviated municipality labels and precinct numbers.
# The state's Senate legal descriptions assign the named municipalities below
# in full to one district:
# https://www.pa.gov/agencies/vote/resources/redistricting/pennsylvania-redistricting-state-senate
CHESTER_SENATE_MUNICIPALITIES = {
    "WEST BRADFORD": "19", "EAST CALN": "19", "COATESVILLE": "19",
    "EAST DOWNINGTOWN": "19", "WEST DOWNINGTOWN": "19",
    "EAST NOTTINGHAM": "19", "TREDYFFRIN": "19", "VALLEY": "19",
    "KENNETT TOWNSHIP": "9", "LONDON GROVE": "9",
    "EAST MARLBOROUGH": "9", "NEW GARDEN": "9",
}
OFFICIAL_WHOLE_COUNTY_SENATE = {"SCHUYLKILL": "29"}
PHILADELPHIA_WHOLE_WARD_SENATE = {"08": "1", "20": "3", "24": "7"}
LEGAL_SENATE_MUNICIPALITIES = {
    "ALLEGHENY": {"FRANKLIN PK": "37", "JEFFERSON HL": "37"},
    "BERKS": {"ALSACE": "11", "CAERNARVON": "13", "EXETER": "11",
              "FLEETWOOD": "11", "ROBESON": "13", "RUSCOMBMANOR": "11", "SPRING": "11"},
    "BUTLER": {"CENTER": "21", "CONNOQUENESSING": "21", "MIDDLESEX": "47"},
    "CENTRE": {"FERGUSON": "35", "HALFMOON": "35", "RUSH": "35"},
    "CHESTER": CHESTER_SENATE_MUNICIPALITIES,
    "CUMBERLAND": {"LOWER ALLEN": "31", "UPPER ALLEN": "31"},
    "DAUPHIN": {"CITY": "15", "LOWER PAXTON": "15", "WEST HANOVER": "15"},
    "ERIE": {"LEBOEUF": "49", "MCKEAN": "49", "UNION CITY": "49"},
    "JEFFERSON": {"FALLS CREEK": "25", "PUNXSUTAWNEY": "41"},
    "LANCASTER": {"E LAMP": "13", "W LAMP": "13", "MANR": "13", "PEQUE": "13"},
    "YORK": {"MOUNT WOLF": "31"},
}


def rows(path: Path):
    with path.open(newline="", encoding="utf-8") as handle:
        yield from csv.DictReader(handle)


def geometry_districts() -> dict[tuple[str, str, str], set[str]]:
    """Resolve only current VTDs wholly inside one 2022-plan district."""
    geometry = json.loads((ROOT / "data/pa_current_voting_districts.geojson").read_text(encoding="utf-8"))
    precinct_vtd20 = defaultdict(set)
    for feature in geometry["features"]:
        prop = feature["properties"]
        if prop.get("VTD20"):
            precinct_vtd20[(prop["county_norm"], prop["precinct_norm"])].add((prop["COUNTYFP"], prop["VTD20"]))
    block_vtd = {}
    for row in rows(ROOT / "data/crosswalks/pa_block20_to_vtd20.csv"):
        block_vtd[row["block"]] = (row["countyfp_dst"], row["dst_vtd"])
    result = {}
    for scope in SCOPES.values():
        membership = defaultdict(set)
        for row in rows(ROOT / f"data/crosswalks/pa_block20_to_{scope}_2022.csv"):
            vtd = block_vtd.get(row["block"])
            if vtd:
                membership[vtd].add(str(int(row["district"])))
        for (county, precinct), vtds in precinct_vtd20.items():
            districts = set().union(*(membership[vtd] for vtd in vtds))
            if len(districts) == 1 and all(vtd in membership for vtd in vtds):
                result[(county, precinct, scope)] = districts
    return result


def whole_house_to_senate() -> dict[str, str]:
    block_house = {}
    for row in rows(ROOT / "data/crosswalks/pa_block20_to_state_house_2022.csv"):
        block_house[row["block"]] = str(int(row["district"]))
    senate_by_house = defaultdict(set)
    for row in rows(ROOT / "data/crosswalks/pa_block20_to_state_senate_2022.csv"):
        house = block_house.get(row["block"])
        if house:
            senate_by_house[house].add(str(int(row["district"])))
    return {house: next(iter(senates)) for house, senates in senate_by_house.items() if len(senates) == 1}


def whole_house_congress_to_senate() -> dict[tuple[str, str], str]:
    block_house = {row["block"]: str(int(row["district"]))
                   for row in rows(ROOT / "data/crosswalks/pa_block20_to_state_house_2022.csv")}
    block_congress = {row["block"]: str(int(row["district"]))
                      for row in rows(ROOT / "data/crosswalks/pa_block20_to_congressional_2022.csv")}
    senate_by_pair = defaultdict(set)
    for row in rows(ROOT / "data/crosswalks/pa_block20_to_state_senate_2022.csv"):
        block = row["block"]
        if block in block_house and block in block_congress:
            senate_by_pair[(block_house[block], block_congress[block])].add(str(int(row["district"])))
    return {pair: next(iter(senates)) for pair, senates in senate_by_pair.items() if len(senates) == 1}


def normalized_precinct_name(value: str) -> str:
    aliases = {"TP": "TOWNSHIP", "TWP": "TOWNSHIP", "BORO": "BOROUGH", "BOR": "BOROUGH",
               "BR": "BOROUGH", "WD": "WARD", "PCT": "DISTRICT",
               "PRECINCT": "DISTRICT", "DIST": "DISTRICT", "VTD": "DISTRICT",
               "ED": "DISTRICT", "VOTING": ""}
    tokens = re.findall(r"[A-Z]+|\d+", value.upper())
    return " ".join(part for token in tokens
                    if (part := str(int(token)) if token.isdigit() else aliases.get(token, token)))


def municipality_name(value: str) -> str:
    tokens = normalized_precinct_name(value).split()
    for marker in ("WARD", "DISTRICT"):
        if marker in tokens:
            tokens = tokens[:tokens.index(marker)]
    if tokens and tokens[-1] in {"TOWNSHIP", "BOROUGH", "CITY"}:
        tokens.pop()
    return " ".join(tokens)


def legal_municipality_senate(county: str, value: str) -> str | None:
    if county == "PHILADELPHIA":
        ward = re.match(r"^(\d{2})-\d{2}$", value.strip())
        return PHILADELPHIA_WHOLE_WARD_SENATE.get(ward.group(1)) if ward else None
    label = re.sub(r"[^A-Z0-9]+", " ", value.upper()).strip()
    label = re.sub(r"^\d+\s+", "", label)
    if county == "CHESTER":
        label = re.sub(r"^E\s+", "EAST ", label)
        label = re.sub(r"^W\s+", "WEST ", label)
    for name, district in sorted(LEGAL_SENATE_MUNICIPALITIES.get(county, {}).items(), key=lambda item: -len(item[0])):
        if label == name or label.startswith(name + " "):
            return district
    return None


def normalized_geometry_senate() -> tuple[dict[tuple[str, str], str], dict[tuple[str, str], str]]:
    geometry = json.loads((ROOT / "data/pa_current_voting_districts.geojson").read_text(encoding="utf-8"))
    by_name = defaultdict(set)
    by_municipality = defaultdict(set)
    for feature in geometry["features"]:
        prop = feature["properties"]
        if prop.get("VTD20"):
            by_name[(prop["county_norm"], normalized_precinct_name(prop["precinct_name"]))].add(
                (prop["COUNTYFP"], prop["VTD20"]))
            by_municipality[(prop["county_norm"], municipality_name(prop["precinct_name"]))].add(
                (prop["COUNTYFP"], prop["VTD20"]))
    block_vtd = {row["block"]: (row["countyfp_dst"], row["dst_vtd"])
                 for row in rows(ROOT / "data/crosswalks/pa_block20_to_vtd20.csv")}
    senate_by_vtd = defaultdict(set)
    for row in rows(ROOT / "data/crosswalks/pa_block20_to_state_senate_2022.csv"):
        if row["block"] in block_vtd:
            senate_by_vtd[block_vtd[row["block"]]].add(str(int(row["district"])))
    def unambiguous(groups):
        result = {}
        for key, vtds in groups.items():
            districts = set().union(*(senate_by_vtd[vtd] for vtd in vtds))
            if len(districts) == 1 and all(vtd in senate_by_vtd for vtd in vtds):
                result[key] = next(iter(districts))
        return result
    return unambiguous(by_name), unambiguous(by_municipality)


def county_gis_senate() -> tuple[dict[tuple[str, str], str], dict[tuple[str, str], str]]:
    source = ROOT / "data/source_reports/2026_general/delaware_voting_areas_202601_attributes.json"
    attributes = json.loads(source.read_text(encoding="utf-8-sig"))["features"]
    by_name = defaultdict(set)
    by_municipality = defaultdict(set)
    for item in attributes:
        district = str(int(item["Senate"]))
        by_name[("DELAWARE", normalized_precinct_name(item["name"]))].add(district)
        by_municipality[("DELAWARE", municipality_name(item["name"]))].add(district)
    montgomery = ROOT / "data/source_reports/2026_general/montgomery_voting_district_attributes.json"
    for item in json.loads(montgomery.read_text(encoding="utf-8-sig"))["features"]:
        district = str(int(re.match(r"\d+", item["PA_Senate_2022"]).group()))
        name = re.sub(r"\s+\d+(?:st|nd|rd|th)\s+(?:Congressional|State House)$", "",
                      item["Precinct_Name"], flags=re.IGNORECASE)
        by_name[("MONTGOMERY", normalized_precinct_name(name))].add(district)
        by_municipality[("MONTGOMERY", municipality_name(name))].add(district)
    return ({key: next(iter(values)) for key, values in by_name.items() if len(values) == 1},
            {key: next(iter(values)) for key, values in by_municipality.items() if len(values) == 1})


def main() -> None:
    current_geometry = geometry_districts()
    house_senate = whole_house_to_senate()
    house_congress_senate = whole_house_congress_to_senate()
    name_senate, municipality_senate = normalized_geometry_senate()
    gis_name_senate, gis_municipality_senate = county_gis_senate()
    assignments = defaultdict(set)
    for year, filename in ((2022, "20221108__pa__general__precinct.csv"),
                           (2024, "20241105__pa__general__precinct_official.csv")):
        for row in rows(BASE / str(year) / filename):
            if row["office"] in SCOPES:
                assignments[(year, row["county"], row["precinct"], SCOPES[row["office"]])].add(row["district"])
    for row in rows(BASE / "2026/20261103__pa__general__district_races_county_official.csv"):
        if row["office"] in SCOPES:
            assignments[(2026, row["county"], row["precinct"], SCOPES[row["office"]])].add(row["district"])

    county_whole = {}
    for scope in SCOPES.values():
        by_county = defaultdict(set)
        for (year, county, _, item_scope), districts in assignments.items():
            if year in ((2022, 2024) if scope == "state_senate" else (2024,)) and item_scope == scope:
                by_county[county].update(districts)
        county_whole[scope] = {county: next(iter(districts)) for county, districts in by_county.items()
                               if len(districts) == 1}
    for county, district_tuple in MISSING_COUNTY_DISTRICTS.items():
        for scope, district in zip(("congressional", "state_senate", "state_house"), district_tuple):
            if district:
                county_whole[scope][county] = district
    county_whole["state_senate"].update(OFFICIAL_WHOLE_COUNTY_SENATE)
    for scope, counties in county_whole.items():
        for county, district in list(counties.items()):
            observed = set().union(*(targets for (year, item_county, _, item_scope), targets in assignments.items()
                                     if year == 2026 and item_county == county and item_scope == scope))
            if observed and observed != {district}:
                if county in MISSING_COUNTY_DISTRICTS:
                    raise ValueError(f"2026 {county} {scope} contradicts whole-county assignment {district}: {observed}")
                del counties[county]

    governor = defaultdict(Counter)
    unresolved = defaultdict(lambda: defaultdict(Counter))
    assignment_counts = defaultdict(Counter)
    input_totals = Counter()
    precinct_path = BASE / "2026/20261103__pa__general__precinct_county_official.csv"
    for row in rows(precinct_path):
        if row["office"] != "Governor":
            continue
        county, precinct, party, votes = row["county"], row["precinct"], row["party"], int(row["votes"])
        input_totals[party] += votes
        for scope in SCOPES.values():
            district = county_whole[scope].get(county)
            method = "whole_county" if district else ""
            current_targets = assignments.get((2026, county, precinct, scope), set())
            explicit_split = len(current_targets) > 1 or (
                not current_targets and any(len(assignments.get((year, county, precinct, scope), set())) > 1
                                            for year in (2024, 2022)))
            if not district and not explicit_split:
                for year in (2026, 2024, 2022):
                    targets = assignments.get((year, county, precinct, scope), set())
                    if len(targets) == 1:
                        district = next(iter(targets))
                        method = f"precinct_{year}"
                        break
            if not district and scope == "state_senate" and not explicit_split:
                houses = assignments.get((2026, county, precinct, "state_house"), set())
                senates = {house_senate[house] for house in houses if house in house_senate}
                if houses and len(senates) == 1 and all(house in house_senate for house in houses):
                    district = next(iter(senates))
                    method = "2026_house_wholly_in_senate"
            if not district and scope == "state_senate" and not explicit_split:
                houses = assignments.get((2026, county, precinct, "state_house"), set())
                congresses = assignments.get((2026, county, precinct, "congressional"), set())
                pairs = {(house, congress) for house in houses for congress in congresses}
                senates = {house_congress_senate[pair] for pair in pairs if pair in house_congress_senate}
                if pairs and len(senates) == 1 and all(pair in house_congress_senate for pair in pairs):
                    district = next(iter(senates))
                    method = "2026_house_congress_pair_wholly_in_senate"
            if not district and scope == "state_senate" and not explicit_split and " - UNMATCHED " in precinct:
                name = precinct.split(" - UNMATCHED ", 1)[1]
                district = name_senate.get((county, normalized_precinct_name(name)))
                if district:
                    method = "normalized_current_vtd_name_wholly_in_senate"
            if not district and scope == "state_senate" and not explicit_split and " - UNMATCHED " in precinct:
                name = precinct.split(" - UNMATCHED ", 1)[1]
                district = municipality_senate.get((county, municipality_name(name)))
                if district:
                    method = "municipality_wholly_in_senate"
            if not district and scope == "state_senate" and not explicit_split and " - UNMATCHED " in precinct:
                name = precinct.split(" - UNMATCHED ", 1)[1]
                district = gis_name_senate.get((county, normalized_precinct_name(name)))
                if district:
                    method = "county_gis_202601_precinct_senate"
            if not district and scope == "state_senate" and not explicit_split and " - UNMATCHED " in precinct:
                name = precinct.split(" - UNMATCHED ", 1)[1]
                district = gis_municipality_senate.get((county, municipality_name(name)))
                if district:
                    method = "county_gis_202601_municipality_wholly_in_senate"
            if not district and scope == "state_senate" and not explicit_split and " - UNMATCHED " in precinct:
                name = precinct.split(" - UNMATCHED ", 1)[1]
                district = legal_municipality_senate(county, name)
                if district:
                    method = "state_senate_legal_municipality_description"
            if not district and not explicit_split:
                targets = current_geometry.get((county, precinct, scope), set())
                if len(targets) == 1:
                    district = next(iter(targets))
                    method = "current_vtd_wholly_in_district"
            if district:
                governor[(scope, district)][party] += votes
                assignment_counts[scope][method] += votes
            else:
                unresolved[scope][(county, precinct)][party] += votes

    controls = {row["county"]: row for row in json.loads((ROOT / "data/contests/governor_2026.json").read_text(encoding="utf-8"))["rows"]}
    fallback_totals = Counter()
    for county, district_tuple in MISSING_COUNTY_DISTRICTS.items():
        control = controls[county]
        for scope, district in zip(("congressional", "state_senate", "state_house"), district_tuple):
            if not district:
                continue
            for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes"), ("LIB", "other_votes")):
                votes = int(control[field])
                governor[(scope, district)][party] += votes
                fallback_totals[(scope, district, county, party)] += votes
                assignment_counts[scope]["certified_missing_county"] += votes

    for scope in SCOPES.values():
        for party in ("DEM", "REP", "LIB"):
            assigned = sum(votes[party] for (item_scope, _), votes in governor.items() if item_scope == scope)
            open_votes = sum(votes[party] for votes in unresolved[scope].values())
            excluded = sum(int(controls[county][{"DEM": "dem_votes", "REP": "rep_votes", "LIB": "other_votes"}[party]])
                           for county in MISSING_COUNTY_DISTRICTS if not MISSING_COUNTY_DISTRICTS[county][COUNTY_DISTRICT_INDEX[scope]])
            expected = input_totals[party] + sum(
                int(controls[county][{"DEM": "dem_votes", "REP": "rep_votes", "LIB": "other_votes"}[party]])
                for county in MISSING_COUNTY_DISTRICTS)
            if assigned + open_votes + excluded != expected:
                raise ValueError(f"{scope} {party}: assigned={assigned} open={open_votes} "
                                 f"excluded={excluded} expected={expected}")

    OUT.mkdir(parents=True, exist_ok=True)
    summary = {
        "source": "2026 official precinct CSV plus certified governor county totals for six whole-county fallbacks",
        "assignment_reference": "2026 contest labels, then 2024/2022 precinct labels, then unambiguous current VTD block memberships; 2022 PA district plan for six missing whole counties",
        "status": "partial_where_unresolved_votes_remain",
        "governor_districts": [
            {"scope": scope, "district": district, "votes": dict(sorted(votes.items())), "total_votes": sum(votes.values())}
            for (scope, district), votes in sorted(governor.items(), key=lambda item: (item[0][0], int(item[0][1])))
        ],
        "governor_fallbacks": [
            {"scope": scope, "district": district, "county": county, "party": party, "votes": votes}
            for (scope, district, county, party), votes in sorted(fallback_totals.items())
        ],
        "governor_unresolved": {
            scope: [{"county": county, "precinct": precinct, "votes": dict(votes)}
                    for (county, precinct), votes in sorted(items.items())]
            for scope, items in unresolved.items()
        },
        "governor_unresolved_votes": {
            scope: dict(sum((votes for votes in items.values()), Counter()))
            for scope, items in unresolved.items()
        },
        "assignment_votes_by_method": {scope: dict(counts) for scope, counts in assignment_counts.items()},
        "bradford_state_house_county_votes_unassigned": {
            party: int(controls["BRADFORD"][field]) for party, field in
            (("DEM", "dem_votes"), ("REP", "rep_votes"), ("LIB", "other_votes"))
        },
    }
    (OUT / "governor_allocation_audit.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    race_totals = defaultdict(int)
    for row in rows(BASE / "2026/20261103__pa__general__district_races_county_official.csv"):
        key = (SCOPES[row["office"]], row["district"], row["party"], row["candidate"])
        race_totals[key] += int(row["votes"])
    with (OUT / "district_race_precinct_totals.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("scope", "district", "party", "candidate", "votes", "coverage"))
        for (scope, district, party, candidate), votes in sorted(race_totals.items()):
            writer.writerow((scope, district, party, candidate, votes, "61_county_precinct_subset"))
    print(f"Governor districts: {len(governor)}; unresolved precincts: " +
          ", ".join(f"{scope}={len(items)}" for scope, items in unresolved.items()))
    print(f"District race candidate totals: {len(race_totals)} (61 county subset)")


if __name__ == "__main__":
    main()

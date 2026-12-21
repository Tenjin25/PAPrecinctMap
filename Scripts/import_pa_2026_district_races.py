#!/usr/bin/env python3
"""Extract certified 2026 congressional and legislative precinct vote rows.

This is a partial-county source table for district analysis. It is deliberately
not a statewide district result: uncovered counties and unmatched map precincts
must be resolved before publishing complete district aggregates.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pdfplumber
from pa_2026_philadelphia import load_philadelphia
from pa_2026_armstrong import read_armstrong
from pa_2026_dauphin import read_dauphin
from pa_2026_bucks import read_bucks
from pa_2026_beaver import read_beaver
from pa_2026_westmoreland import read_westmoreland
from pa_2026_venango import read_venango
from pa_2026_bedford import read_bedford
from pa_2026_blair import read_blair
from pa_2026_huntingdon import read_huntingdon
from pa_2026_cambria import read_cambria
from pa_2026_elk import read_elk
from pa_2026_centre import read_centre
from pa_2026_montour_juniata import read_juniata, read_montour
from pa_2026_tioga import read_tioga
from pa_2026_perry import read_perry
from pa_2026_warren import read_warren
from pa_2026_cumberland import read_cumberland
from pa_2026_lancaster import read_lancaster
from pa_2026_clinton import read_clinton
from pa_2026_jefferson import read_jefferson
from pa_2026_schuylkill import read_schuylkill
from pa_2026_lackawanna import read_lackawanna
from pa_2026_northumberland import read_northumberland
from pa_2026_wayne import read_wayne
from pa_2026_butler import read_butler
from pa_2026_cameron import read_cameron
from pa_2026_union import read_union
from pa_2026_fulton import read_fulton
from pa_2026_carbon import read_carbon
from pa_2026_forest import read_forest
from pa_2026_clearfield import read_clearfield
from pa_2026_greene import read_greene
from pa_2026_clarity import read_clarity
from pa_2026_crawford import read_crawford
from pa_2026_erie import read_erie
from pa_2026_lehigh import read_lehigh
from pa_2026_montgomery import read_montgomery
from pa_2026_washington import read_washington

from import_pa_2026_county_precincts import (
    CANDIDATE, FIELDNAMES, PDF_DIR, ROOT, SOURCES, detailed_norm,
    geometry_index, match_targets, monroe_table, source_norm,
)


OUT = ROOT / "data" / "Openelections" / "2026" / "20261103__pa__general__district_races_county_official.csv"
AUDIT = ROOT / "data" / "pa_2026_district_races_audit.json"
LYCOMING_PARTIES = {
    "Ray Bilger": "DEM", "Glenn GT Thompson": "REP",
    "Rachel Wallace": "DEM", "Dan Meuser": "REP",
    "Jamie L. Flick": "REP", "Joe Hamm": "REP",
}


def office_heading(line: str, county: str = "") -> tuple[str, str] | None:
    upper = line.upper()
    if "REPRESENTATIVE IN CONGRESS" in upper:
        match = re.search(r"(?:DISTRICT\s+)?(\d+)(?:ST|ND|RD|TH)?(?: CONGRESSIONAL)?(?: DISTRICT)?", upper)
        fallback = {"ADAMS": "13", "LAWRENCE": "16", "FRANKLIN": "13"}.get(county)
        return ("U.S. House", match[1] if match else fallback) if match or fallback else None
    if "SENATOR IN THE GENERAL ASSEMBLY" in upper:
        match = re.search(r"(?:DISTRICT\s+)?(\d+)(?:ST|ND|RD|TH)?(?: SENATORIAL)?(?: DISTRICT)?", upper)
        return ("State Senate", match[1]) if match else None
    if "REPRESENTATIVE IN THE GENERAL ASSEMBLY" in upper:
        match = re.search(r"(\d+)(?:ST|ND|RD|TH)?(?: LEGISLATIVE)?(?: DISTRICT)?", upper)
        return ("State House", match[1]) if match else None
    return None


def record(office: str, district: str, party: str, candidate: str, values: list[int]) -> dict:
    if values[0] != sum(values[1:]):
        raise ValueError(f"Vote-method totals differ: {office} {district} {candidate} {values}")
    return dict(office=office, district=district, party=party, candidate=candidate, votes=values[0],
                election_day=values[1], mail=values[2], provisional=values[3])


def electionware(path: Path, county: str) -> dict[str, list[dict]]:
    result = defaultdict(list)
    with pdfplumber.open(path) as pdf:
        if "OFFICIAL RESULTS" not in (pdf.pages[0].extract_text() or "").upper():
            raise ValueError(f"{county} report is not marked official")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if len(lines) < 4 or "November 3, 2026" not in lines[2]:
                raise ValueError(f"Unexpected {county} page {page.page_number}")
            precinct = lines[3].strip()
            current = None
            for line in lines[4:]:
                heading = office_heading(line, county)
                if heading:
                    current = heading
                    continue
                if not current:
                    continue
                match = CANDIDATE.match(line)
                if match:
                    party, candidate, *numeric = match.groups()
                    if party not in {"DEM", "REP", "LIB", "GRN"}:
                        continue
                    values = [int(value.replace(",", "")) for value in numeric]
                    result[precinct].append(record(*current, party, candidate.title(), values))
                    continue
                write_in = re.match(r"^Write-In Totals ([\d,]+)(?: [\d.]+%)? ([\d,]+) ([\d,]+) ([\d,]+)$", line, re.I)
                if write_in:
                    values = [int(value.replace(",", "")) for value in write_in.groups()]
                    result[precinct].append(record(*current, "WRI", "Write-in", values))
    return result


def lycoming(path: Path) -> dict[str, list[dict]]:
    result = defaultdict(list)
    with pdfplumber.open(path) as pdf:
        if "Official Results by Precinct" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Lycoming report is not marked official")
        precinct = ""
        current = None
        for page in pdf.pages:
            for line in (page.extract_text() or "").splitlines():
                if line.startswith("Precinct "):
                    precinct = line.removeprefix("Precinct ").strip()
                    current = None
                    continue
                heading = office_heading(line)
                if heading:
                    current = heading
                    continue
                if not precinct or not current:
                    continue
                match = re.match(r"^(.+?) ([\d,]+) [\d.]+% ([\d,]+) ([\d,]+) ([\d,]+)$", line)
                if not match:
                    continue
                candidate, *numeric = match.groups()
                party = LYCOMING_PARTIES.get(candidate)
                if candidate == "Write-in":
                    party = "WRI"
                if not party:
                    if candidate not in {"Total", "Yes", "No"}:
                        raise ValueError(f"Unknown Lycoming candidate party: {candidate}")
                    continue
                values = [int(value.replace(",", "")) for value in numeric]
                result[precinct].append(record(*current, party, candidate, values))
    return result


def susquehanna(path: Path) -> dict[str, list[dict]]:
    result = defaultdict(list)
    with pdfplumber.open(path) as pdf:
        if "FINAL CERTIFICATION" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Susquehanna report lacks certification")
        group_precinct = ""
        for offset, page in enumerate(pdf.pages[1:]):
            lines = (page.extract_text() or "").splitlines()
            if "OFFICIAL RESULTS" not in lines or len(lines) < 8:
                continue
            if offset % 3 == 0:
                group_precinct = lines[6].strip()
            precinct = group_precinct
            current = None
            for line in lines[7:]:
                heading = office_heading(line)
                if heading:
                    current = heading
                    continue
                if not current:
                    continue
                match = re.match(r"^(.+?) \((DEM|REP|LIB|GRN)\) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$", line)
                if match:
                    candidate, party, *numeric = match.groups()
                    values = [int(value.replace(",", "")) for value in numeric]
                    result[precinct].append(record(*current, party, candidate.title(), values))
                    continue
                write_in = re.match(r"^Write-in ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$", line, re.I)
                if write_in:
                    values = [int(value.replace(",", "")) for value in write_in.groups()]
                    result[precinct].append(record(*current, "WRI", "Write-in", values))
    return result


def monroe() -> dict[str, list[dict]]:
    result = defaultdict(list)
    if "Results are OFFICIAL" not in (PDF_DIR / "monroe_index.html").read_text(encoding="utf-8"):
        raise ValueError("Monroe election page is not marked official")
    for path in sorted(PDF_DIR.glob("monroe_*.html")):
        if path.name in {"monroe_index.html", "monroe_governor.html"}:
            continue
        heading = path.stem.removeprefix("monroe_").replace("_", " ")
        contest = office_heading(heading, "MONROE")
        if not contest:
            raise ValueError(f"Unknown Monroe district contest: {path.name}")
        source = path.read_text(encoding="utf-8")
        parties = {name.strip().upper(): {"DEMOCRATIC": "DEM", "REPUBLICAN": "REP", "LIBERTARIAN": "LIB"}[party.upper()]
                   for name, party in re.findall(r"<b>\s*([^<]+)</b>\s*<i[^>]*>\(([^)]+)\)</i>", source)}
        header, table = monroe_table(path)
        candidates = [name.strip().upper() for name in header[1:]]
        for precinct, *values in table:
            if len(values) != len(candidates):
                raise ValueError(f"Monroe table column mismatch: {path.name} {precinct}")
            for candidate, value in zip(candidates, values):
                party = "WRI" if candidate == "WRITE-IN" else parties.get(candidate)
                if not party:
                    raise ValueError(f"Monroe candidate party missing: {path.name} {candidate}")
                result[precinct].append(dict(office=contest[0], district=contest[1], party=party,
                    candidate=candidate.title(), votes=int(value.replace(",", "")), election_day="", mail="", provisional=""))
    return result


def philadelphia() -> dict[str, list[dict]]:
    headers, source_rows = load_philadelphia()
    columns = []
    for col in range(13, 85):
        header = " ".join(str(headers[col]).split()).upper()
        contest = office_heading(header, "PHILADELPHIA")
        candidate_match = re.search(r"\bDISTRICT\s+(.+)$", header)
        if not contest or not candidate_match:
            raise ValueError(f"Unknown Philadelphia office column: {col}: {header}")
        candidate = candidate_match[1]
        if candidate == "WRITE-IN":
            party, candidate = "WRI", "Write-in"
        else:
            party_match = re.search(r"\s(DEM|REP|LIB|TIP)$", candidate)
            if not party_match:
                raise ValueError(f"Unknown Philadelphia candidate party: {header}")
            party = party_match[1]
            candidate = candidate[:party_match.start()].title()
        columns.append((col, contest, party, candidate))
    result = defaultdict(list)
    for precinct, row, methods in source_rows:
        for col, contest, party, candidate in columns:
            votes = int(row[col] or 0)
            if not votes:
                continue
            values = [votes] + [int(method[col + 1] or 0) if method else 0 for method in methods]
            result[precinct].append(record(*contest, party, candidate, values))
    return result


def dauphin() -> dict[str, list[dict]]:
    contests = (
        ("representative_in_congress", "U.S. House", "10", {"JANELLE STELSON": "DEM", "SCOTT PERRY": "REP"}),
        ("state_sen_34", "State Senate", "34", {"NATHAN WOOD": "DEM", "GREG ROTHMAN": "REP"}),
        ("hd_103", "State House", "103", {"NATE DAVIDSON": "DEM", "CINDI WARD": "REP"}),
        ("hd_104", "State House", "104", {"DAVE MADSEN": "DEM"}),
        ("hd_105", "State House", "105", {"JUSTIN FLEMING": "DEM"}),
        ("hd_106", "State House", "106", {"ANJU SINGH": "DEM", "TOM MEHAFFIE": "REP"}),
        ("hd_125", "State House", "125", {"KATHRYN WATERS": "DEM", "JOE KERWIN": "REP"}),
    )
    result = defaultdict(list)
    for filename, office, district, parties in contests:
        raw = read_dauphin(PDF_DIR / f"dauphin_{filename}.html")
        if any(set(values) != set(parties) | {"WRITE-IN1"} for values in raw.values()):
            raise ValueError(f"Unexpected Dauphin candidates: {filename}")
        for precinct, candidates in raw.items():
            for candidate, party in (*parties.items(), ("WRITE-IN1", "WRI")):
                result[precinct].append(record(office, district, party,
                    "Write-in" if party == "WRI" else candidate.title(), list(candidates[candidate])))
    if len(result) != 158:
        raise ValueError(f"Expected 158 Dauphin district precincts, found {len(result)}")
    return result


def snyder() -> dict[str, list[dict]]:
    result = defaultdict(list)
    headings = {"REP. IN CONGRESS 15TH DISTRICT": ("U.S. House", "15"),
                "REP. IN GEN. ASSEMBLY 85TH DISTRICT": ("State House", "85")}
    with pdfplumber.open(PDF_DIR / "snyder.pdf") as pdf:
        if len(pdf.pages) != 25:
            raise ValueError("Unexpected Snyder page count")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if "OFFICIAL RESULTS" not in lines[0] or lines[2] != "November 3, 2026 SNYDER COUNTY":
                raise ValueError(f"Unexpected Snyder header: page {page.page_number}")
            precinct = lines[3].strip()
            current = None
            for line in lines[4:]:
                if line in headings:
                    current = headings[line]
                elif line.startswith("GOVERNOR / LT. GOVERNOR"):
                    current = None
                elif current:
                    match = CANDIDATE.match(line)
                    if match:
                        party, candidate, *numbers = match.groups()
                        result[precinct].append(record(*current, party, candidate.title(),
                            [int(value.replace(",", "")) for value in numbers]))
                    write_in = re.match(r"^Write-In Totals ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$", line)
                    if write_in:
                        result[precinct].append(record(*current, "WRI", "Write-in",
                            [int(value.replace(",", "")) for value in write_in.groups()]))
                        current = None
    if len(result) != 25 or any(len(rows) != 5 for rows in result.values()):
        raise ValueError("Unexpected Snyder district rows")
    return result


def washington() -> dict[str, list[dict]]:
    source = read_washington()
    result = {}
    for precinct, contests in source.items():
        rows = []
        for (office, district), candidates in contests.items():
            if office == "Governor":
                continue
            for candidate in candidates:
                rows.append(dict(office=office, district=district, **candidate))
        if rows:
            result[precinct] = rows
    return result


def bucks() -> dict[str, list[dict]]:
    parties = {
        "Bob Harvie": "DEM", "Brian Fitzpatrick": "REP",
        "Eileen Hartnett Albillar": "DEM", "Frank Farry": "REP",
        "Steve Santarsiero": "DEM", "Greg Bankos": "REP",
        "Mark Pinsley": "DEM", "Jarrett Coleman": "REP",
        "Bryan Allen": "DEM", "Kathleen KC Tomlinson": "REP",
        "Tim Brennan": "DEM", "Sean Duffy": "REP",
        "Perry Warren": "DEM", "Jim Prokopiak": "DEM", "Michael J Gettis": "REP",
        "Tina Davis": "DEM", "Ken Velez": "REP",
        "Kristin Egan": "DEM", "Joe Hogan": "REP",
        "Tim Hayes": "DEM", "Shelby Labs": "REP", "Chris Gambino": "IND",
        "Brian Munroe": "DEM", "Mike Murphy": "REP",
        "Craig Staats": "REP", "Rebecca Prendergast": "IND",
        "Monica Weninger": "DEM", "Kristin Marcell": "REP",
    }
    result = {}
    observed = set()
    for precinct, contests in read_bucks().items():
        rows = []
        for (office, district), candidates in contests.items():
            if office == "Governor":
                continue
            for row in candidates:
                name = row["candidate"]
                if name != "Write-in" and name not in parties:
                    raise ValueError(f"Bucks candidate missing from official candidate listing: {name}")
                observed.add(name)
                rows.append(dict(office=office, district=district,
                    party="WRI" if name == "Write-in" else parties[name], **row))
        if rows:
            result[precinct] = rows
    if observed != set(parties) | {"Write-in"}:
        raise ValueError(f"Unexpected Bucks candidate coverage: {observed ^ (set(parties) | {'Write-in'})}")
    return result


def erie() -> dict[str, list[dict]]:
    result = {}
    for precinct, contests in read_erie().items():
        rows = []
        for (office, district), candidates in contests.items():
            if office == "Governor":
                continue
            rows.extend(dict(office=office, district=district, **row) for row in candidates)
        if rows:
            result[precinct] = rows
    return result


def table_county(county: str) -> dict[str, list[dict]]:
    source = read_forest() if county == "FOREST" else read_carbon() if county == "CARBON" else read_fulton() if county == "FULTON" else read_union() if county == "UNION" else read_cameron() if county == "CAMERON" else read_butler() if county == "BUTLER" else read_wayne() if county == "WAYNE" else read_northumberland() if county == "NORTHUMBERLAND" else read_lackawanna() if county == "LACKAWANNA" else read_schuylkill() if county == "SCHUYLKILL" else read_jefferson() if county == "JEFFERSON" else read_clinton() if county == "CLINTON" else read_lancaster() if county == "LANCASTER" else read_cumberland() if county == "CUMBERLAND" else read_warren() if county == "WARREN" else read_clearfield() if county == "CLEARFIELD" else read_armstrong() if county == "ARMSTRONG" else read_clarity(county) if county in {"ALLEGHENY", "DELAWARE", "FAYETTE", "LUZERNE", "PIKE", "YORK"} else read_beaver() if county == "BEAVER" else read_bedford() if county == "BEDFORD" else read_blair() if county == "BLAIR" else read_cambria() if county == "CAMBRIA" else read_elk() if county == "ELK" else read_centre() if county == "CENTRE" else read_greene() if county == "GREENE" else read_juniata() if county == "JUNIATA" else read_montour() if county == "MONTOUR" else read_tioga() if county == "TIOGA" else read_perry() if county == "PERRY" else read_huntingdon() if county == "HUNTINGDON" else read_westmoreland() if county == "WESTMORELAND" else read_venango() if county == "VENANGO" else read_crawford() if county == "CRAWFORD" else read_lehigh() if county == "LEHIGH" else read_montgomery()
    return {precinct: [row for (office, _), candidates in contests.items() if office != "Governor" for row in candidates]
            for precinct, contests in source.items()}


def main() -> None:
    index = geometry_index()
    rows = []
    audit = {"status": "county_published_partial", "sources": SOURCES, "counties": {}}
    for county in SOURCES:
        path = PDF_DIR / f"{county.lower()}.pdf"
        precincts = table_county(county) if county in {"FOREST", "CARBON", "FULTON", "UNION", "CAMERON", "BUTLER", "WAYNE", "ALLEGHENY", "ARMSTRONG", "BEAVER", "BEDFORD", "BLAIR", "CAMBRIA", "CENTRE", "CLEARFIELD", "CLINTON", "CRAWFORD", "CUMBERLAND", "DELAWARE", "ELK", "FAYETTE", "GREENE", "HUNTINGDON", "JEFFERSON", "JUNIATA", "LACKAWANNA", "SCHUYLKILL", "LANCASTER", "LUZERNE", "PIKE", "LEHIGH", "MONTGOMERY", "MONTOUR", "NORTHUMBERLAND", "PERRY", "TIOGA", "VENANGO", "WARREN", "WESTMORELAND", "YORK"} else philadelphia() if county == "PHILADELPHIA" else bucks() if county == "BUCKS" else dauphin() if county == "DAUPHIN" else erie() if county == "ERIE" else snyder() if county == "SNYDER" else washington() if county == "WASHINGTON" else monroe() if county == "MONROE" else lycoming(path) if county == "LYCOMING" else susquehanna(path) if county == "SUSQUEHANNA" else electionware(path, county)
        target_by_name = {}
        for name in precincts:
            target_by_name[name] = match_targets(index, county, name)
        counts = Counter(targets[0] for targets in target_by_name.values() if len(targets) == 1)
        matches = 0
        contests = defaultdict(lambda: defaultdict(int))
        for name, candidates in precincts.items():
            targets = target_by_name[name]
            matched = len(targets) == 1 and counts[targets[0]] == 1
            output_name = targets[0] if matched else f"{county} - UNMATCHED {name}"
            matches += int(matched)
            for item in candidates:
                contests[f"{item['office']} {item['district']}"][item["party"]] += item["votes"]
                rows.append({"county": county, "precinct": output_name, **item})
        audit["counties"][county] = {"precincts_with_district_races": len(precincts), "matched_precincts": matches,
                                     "rows": sum(map(len, precincts.values())), "contests": contests,
                                     "source_status": "county_archive_without_explicit_certification_label" if county == "PHILADELPHIA" else "county_final_pdf_labeled_unofficial_state_reconciled" if county == "HUNTINGDON" else "county_clarity_export_state_county_total_reconciled" if county in {"DELAWARE", "PIKE"} else "county_marked_official"}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    AUDIT.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    manifest_path = ROOT / "data" / "precinct_returns_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = next((item for item in manifest["years"] if item["year"] == 2026), None)
    if entry is None:
        raise ValueError("Run import_pa_2026_county_precincts.py first")
    entry["district_race_output"] = OUT.relative_to(ROOT).as_posix()
    entry["district_race_rows"] = len(rows)
    entry["district_race_audit"] = AUDIT.relative_to(ROOT).as_posix()
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(rows), "counties": {name: {"precincts": value["precincts_with_district_races"],
        "matched": value["matched_precincts"], "contests": len(value["contests"])} for name, value in audit["counties"].items()}}, indent=2))


if __name__ == "__main__":
    main()

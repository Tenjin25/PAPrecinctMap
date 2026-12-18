"""Read Cumberland County's official 2026 general precinct result book."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
PRECINCT_PDF = BASE / "Cumberland_2026_Official_Precinct.pdf"
SUMMARY_PDF = BASE / "Cumberland_2026_Official_Summary.pdf"
PRECINCT_SHA256 = "40c606e1827efd23b1fd1ad8e2ff10b2f8f2f5aab1889a174732378afbf6c3b6"
SUMMARY_SHA256 = "6f1ef5dcd4e2f57894993fbd4628b7cedf620ceadb020a9d7aa81becf9e3de6a"
ROW = re.compile(r"^(DEM|REP|LIB|GRN) (.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
WRITE_IN = re.compile(r"^Write-In Totals ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
HOUSE = re.compile(r"^REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) DISTRICT$")
SENATE = re.compile(r"^SENATOR IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) DISTRICT$")
CONGRESS = re.compile(r"^REPRESENTATIVE IN CONGRESS (\d+)(?:ST|ND|RD|TH) DISTRICT$")


def read_cumberland() -> dict[str, list[dict]]:
    for path, digest in ((PRECINCT_PDF, PRECINCT_SHA256), (SUMMARY_PDF, SUMMARY_SHA256)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Cumberland source PDF changed: {path.name}")
    with pdfplumber.open(SUMMARY_PDF) as pdf:
        summary = "\n".join(page.extract_text() or "" for page in pdf.pages)
    for row in ("DEM JOSH SHAPIRO 64,917 44,153 20,442 322",
                "REP STACY GARRITY 47,976 41,006 6,887 83",
                "LIB KEN KRAWCHUK 2,102 1,778 316 8"):
        if row not in summary:
            raise ValueError(f"Cumberland official summary changed: {row}")

    result: dict[str, list[dict]] = defaultdict(list)
    with pdfplumber.open(PRECINCT_PDF) as pdf:
        if len(pdf.pages) != 214:
            raise ValueError("Unexpected Cumberland precinct page count")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if len(lines) < 5 or lines[0] != "Summary Results Report" or lines[1] != "2026 GENERAL ELECTION" or lines[2] != "November 3, 2026 Cumberland County":
                raise ValueError(f"Unexpected Cumberland page {page.page_number}")
            precinct = lines[3]
            office = district = None
            for line in lines[4:]:
                if line == "GOVERNOR AND LIEUTENANT GOVERNOR":
                    office, district = "Governor", ""
                elif (match := CONGRESS.match(line)):
                    office, district = "U.S. House", match[1]
                elif (match := SENATE.match(line)):
                    office, district = "State Senate", match[1]
                elif (match := HOUSE.match(line)):
                    office, district = "State House", match[1]
                elif office and (match := ROW.match(line)):
                    party, candidate, *raw = match.groups()
                    values = [int(value.replace(",", "")) for value in raw]
                    if values[0] != sum(values[1:]):
                        raise ValueError(f"Cumberland vote split differs: {precinct}: {line}")
                    result[precinct].append(dict(office=office, district=district, party=party,
                                                 candidate=candidate.title(), votes=values[0],
                                                 election_day=values[1], mail=values[2], provisional=values[3]))
                elif office and (match := WRITE_IN.match(line)):
                    values = [int(value.replace(",", "")) for value in match.groups()]
                    if values[0] != sum(values[1:]):
                        raise ValueError(f"Cumberland write-in split differs: {precinct}: {line}")
                    result[precinct].append(dict(office=office, district=district, party="WRI",
                                                 candidate="Write-in", votes=values[0],
                                                 election_day=values[1], mail=values[2], provisional=values[3]))
    if len(result) != 118 or any({r["party"] for r in rows if r["office"] == "Governor"} != {"DEM", "REP", "LIB", "WRI"} for rows in result.values()):
        raise ValueError("Cumberland governor precincts incomplete")
    return {precinct: {contest: [row for row in rows if (row["office"], row["district"]) == contest]
                       for contest in {(row["office"], row["district"]) for row in rows}}
            for precinct, rows in result.items()}

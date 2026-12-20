"""Read Clinton County's official 2026 general precinct PDFs."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
FILES = [BASE / "Clinton_2026_Official_Summary.pdf"] + [BASE / f"Clinton_2026_Official_Precinct_{i:02d}.pdf" for i in range(1, 34)]
BUNDLE_SHA256 = "8a66fe3c256f6682294bab4dffb97d25fe72285da4db9aab3d379d976f3565bf"
ROW = re.compile(r"^(DEM|REP|LIB|GRN) (.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
WRITE_IN = re.compile(r"^Write-In Totals ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
HOUSE = re.compile(r"^REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) DISTRICT$")
SENATE = re.compile(r"^SENATOR IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) DISTRICT$")
CONGRESS = re.compile(r"^REPRESENTATIVE IN CONGRESS (\d+)(?:ST|ND|RD|TH) DISTRICT$")


def read_clinton() -> dict[str, dict[tuple[str, str], list[dict]]]:
    if hashlib.sha256(b"".join(path.read_bytes() for path in FILES)).hexdigest() != BUNDLE_SHA256:
        raise ValueError("Clinton source PDFs changed")
    summary = "\n".join(page.extract_text() for page in PdfReader(FILES[0]).pages)
    for line in ("DEM JOSH SHAPIRO 5,127 3,673 1,440 14",
                 "REP STACY GARRITY 7,387 6,676 700 11",
                 "LIB KEN KRAWCHUK 173 156 17 0"):
        if line not in summary:
            raise ValueError(f"Clinton official summary changed: {line}")
    result = {}
    totals = defaultdict(int)
    for path in FILES[1:]:
        pdf = PdfReader(path)
        if len(pdf.pages) != 2:
            raise ValueError(f"Unexpected Clinton precinct page count: {path.name}")
        precinct = None
        contests = defaultdict(list)
        for page in pdf.pages:
            lines = page.extract_text().splitlines()
            if lines[:5] != ["Summary Results Report", "2026 OFFICIAL GENERAL ELECTION", "November 3, 2026", "OFFICIAL RESULTS ", "Clinton County"]:
                raise ValueError(f"Unexpected Clinton report header: {path.name}")
            if precinct is None:
                precinct = lines[5]
            elif precinct != lines[5]:
                raise ValueError(f"Clinton precinct changed between pages: {path.name}")
            office = district = None
            for line in lines[6:]:
                if line == "GOVERNOR AND LIEUTENANT GOVERNOR":
                    office, district = "Governor", ""
                elif match := CONGRESS.fullmatch(line):
                    office, district = "U.S. House", match[1]
                elif match := SENATE.fullmatch(line):
                    office, district = "State Senate", match[1]
                elif match := HOUSE.fullmatch(line):
                    office, district = "State House", match[1]
                elif office and (match := ROW.fullmatch(line)):
                    party, candidate, *raw = match.groups()
                    values = [int(v.replace(",", "")) for v in raw]
                    if values[0] != sum(values[1:]):
                        raise ValueError(f"Clinton vote split differs: {precinct} {line}")
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party] if office == "Governor" else candidate.title()
                    contests[(office, district)].append(dict(office=office, district=district, party=party,
                                                              candidate=candidate, votes=values[0], election_day=values[1], mail=values[2], provisional=values[3]))
                    totals[(office, district, party)] += values[0]
                elif office and (match := WRITE_IN.fullmatch(line)):
                    values = [int(v.replace(",", "")) for v in match.groups()]
                    if values[0] != sum(values[1:]):
                        raise ValueError(f"Clinton write-in split differs: {precinct} {line}")
                    contests[(office, district)].append(dict(office=office, district=district, party="WRI",
                                                              candidate="Write-in", votes=values[0], election_day=values[1], mail=values[2], provisional=values[3]))
                    totals[(office, district, "WRI")] += values[0]
        if precinct in result:
            raise ValueError(f"Duplicate Clinton precinct: {precinct}")
        result[precinct] = dict(contests)
    if len(result) != 33 or any({r["party"] for r in rows} != {"DEM", "REP", "LIB", "WRI"}
                                for contests in result.values() for contest, rows in contests.items() if contest == ("Governor", "")):
        raise ValueError("Clinton governor precincts incomplete")
    expected = {
        ("Governor", "", "DEM"): 5127, ("Governor", "", "REP"): 7387,
        ("Governor", "", "LIB"): 173, ("Governor", "", "WRI"): 11,
        ("U.S. House", "15", "DEM"): 4496, ("U.S. House", "15", "REP"): 8155,
        ("U.S. House", "15", "WRI"): 25,
        ("State House", "76", "DEM"): 4917, ("State House", "76", "REP"): 7735,
        ("State House", "76", "WRI"): 31,
    }
    if dict(totals) != expected:
        raise ValueError("Clinton contest totals differ from the official county summary")
    return result

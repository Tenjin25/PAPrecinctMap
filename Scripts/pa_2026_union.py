"""Read Union County's official 2026 general precinct returns."""

from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader


PDF = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/union.pdf"
CHOICES = {
    ("Governor", ""): {"JOSH SHAPIRO": "DEM", "STACY GARRITY": "REP", "KEN KRAWCHUK": "LIB"},
    ("U.S. House", "15"): {"RAY BILGER": "DEM", "GLENN GT THOMPSON": "REP"},
    ("State House", "76"): {"SARA EGGLER": "DEM", "STEPHANIE BOROWICZ": "REP"},
    ("State House", "83"): {"JAMIE L. FLICK": "REP"},
    ("State House", "85"): {"DAVID H. ROWE": "REP"},
}
ROW = re.compile(r"^(.+?)  \((DEM|REP|LIB)\) ([\d,]+) [\d.]+%$")
WRITE_IN = re.compile(r"^Write-in ([\d,]+) [\d.]+%$")


def read_union() -> dict[str, dict[tuple[str, str], list[dict]]]:
    pdf = PdfReader(PDF)
    if len(pdf.pages) != 26:
        raise ValueError("Expected 26 Union precinct pages")
    result = {}
    for page in pdf.pages:
        lines = page.extract_text().splitlines()
        if (lines[:4] != ["Precinct Summary Report ", " GENERAL ELECTION",
                           "UNION COUNTY, PENNSYLVANIA ", "NOVEMBER 3, 2026"]
                or lines[6] != "Official Count"):
            raise ValueError("Union precinct is not official 2026 general")
        precinct = lines[5]
        if precinct in result:
            raise ValueError(f"Duplicate Union precinct: {precinct}")
        contests = {}
        current = None
        for line in lines[7:]:
            if line == "GOVERNOR":
                current = "Governor", ""
            elif line == "REP IN CONGRESS 15TH":
                current = "U.S. House", "15"
            elif match := re.fullmatch(r"GENERAL ASSEMBLY (\d+)", line):
                current = "State House", match[1]
            elif match := ROW.fullmatch(line):
                if current is None or current not in CHOICES or match[1] not in CHOICES[current]:
                    raise ValueError(f"Unexpected Union choice: {precinct} {current} {line}")
                if CHOICES[current][match[1]] != match[2]:
                    raise ValueError(f"Union party mismatch: {precinct} {line}")
                candidate = ({"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[match[2]]
                             if current[0] == "Governor" else match[1].title())
                contests.setdefault(current, []).append(dict(
                    office=current[0], district=current[1], party=match[2], candidate=candidate,
                    votes=int(match[3].replace(",", "")), election_day="", mail="", provisional="",
                ))
            elif match := WRITE_IN.fullmatch(line):
                if current is None:
                    raise ValueError(f"Union write-in has no contest: {precinct}")
                contests.setdefault(current, []).append(dict(
                    office=current[0], district=current[1], party="WRI", candidate="Write-in",
                    votes=int(match[1].replace(",", "")), election_day="", mail="", provisional="",
                ))
        if ("Governor", "") not in contests or ("U.S. House", "15") not in contests:
            raise ValueError(f"Missing Union statewide contest: {precinct}")
        if sum(key[0] == "State House" for key in contests) != 1:
            raise ValueError(f"Missing Union House contest: {precinct}")
        for key, rows in contests.items():
            expected = set(CHOICES[key].values()) | {"WRI"}
            if len(rows) != len(expected) or {row["party"] for row in rows} != expected:
                raise ValueError(f"Missing Union choice: {precinct} {key}")
        result[precinct] = contests
    return result

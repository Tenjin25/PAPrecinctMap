"""Read Cameron County's official 2026 general precinct returns."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


PDF = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/cameron.pdf"
CHOICES = {
    ("Governor", ""): {"DEM SHAPIRO / DAVIS": ("DEM", "Josh Shapiro"),
                       "REP GARRITY / RICHEY": ("REP", "Stacy Garrity"),
                       "LIB KRAWCHUK / THOMAS": ("LIB", "Ken Krawchuk")},
    ("U.S. House", "15"): {"DEM RAY BILGER": ("DEM", "Ray Bilger"),
                            "REP GLENN GT THOMPSON": ("REP", "Glenn GT Thompson")},
    ("State House", "67"): {"DEM ZACHARY WARE": ("DEM", "Zachary Ware"),
                             "REP MARTIN T CAUSER": ("REP", "Martin T Causer")},
}
ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def read_cameron() -> dict[str, dict[tuple[str, str], list[dict]]]:
    pdf = PdfReader(PDF)
    if len(pdf.pages) != 10:
        raise ValueError("Expected 10 Cameron precinct pages")
    result = {}
    for page in pdf.pages:
        lines = page.extract_text().splitlines()
        if lines[:5] != ["Summary Results Report", "GENERAL ELECTION", "November 3, 2026",
                         "OFFICIAL RESULTS", "CAMERON COUNTY"]:
            raise ValueError("Cameron report is not marked official")
        precinct = lines[5]
        if precinct in result:
            raise ValueError(f"Duplicate Cameron precinct: {precinct}")
        contests = {}
        current = None
        for line in lines[6:]:
            key = {
                "GOVERNOR AND LIEUTENANT GOVERNOR": ("Governor", ""),
                "REPRESENTATIVE IN CONGRESS": ("U.S. House", "15"),
                "REPRESENTATIVE IN THE GENERAL ASSEMBLY": ("State House", "67"),
            }.get(line)
            if key:
                if key in contests:
                    raise ValueError(f"Duplicate Cameron contest: {precinct} {key}")
                current = key
                contests[key] = []
                continue
            if current is None:
                continue
            match = ROW.fullmatch(line)
            if not match:
                continue
            choice = match[1]
            if choice not in (*CHOICES[current], "Write-In Totals"):
                continue
            votes, day, mail, provisional = [int(x.replace(",", "")) for x in match.groups()[1:]]
            if votes != day + mail + provisional:
                raise ValueError(f"Cameron vote split mismatch: {precinct} {line}")
            party, candidate = ("WRI", "Write-in") if choice == "Write-In Totals" else CHOICES[current][choice]
            contests[current].append(dict(office=current[0], district=current[1], party=party,
                                          candidate=candidate, votes=votes, election_day=day,
                                          mail=mail, provisional=provisional))
        if set(contests) != set(CHOICES):
            raise ValueError(f"Missing Cameron contest: {precinct}")
        for key, rows in contests.items():
            expected = {party for party, _ in CHOICES[key].values()} | {"WRI"}
            if {row["party"] for row in rows} != expected or len(rows) != len(expected):
                raise ValueError(f"Missing Cameron choice: {precinct} {key}")
        result[precinct] = contests
    return result

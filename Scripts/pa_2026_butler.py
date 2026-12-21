"""Read Butler County's official 2026 general precinct returns."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
CHOICES = {
    ("Governor", ""): {"JOSH SHAPIRO": "DEM", "STACY GARRITY": "REP", "KEN KRAWCHUK": "LIB"},
    ("U.S. House", "16"): {"JUSTIN WAGNER": "DEM", "MIKE KELLY": "REP"},
    ("State House", "8"): {"RICK TELESZ": "DEM", "AARON BERNSTINE": "REP"},
    ("State House", "11"): {"MARCI MUSTELLO": "REP"},
    ("State House", "12"): {"BRANDON DUKES": "DEM", "SCOTT TIMKO": "REP"},
    ("State House", "17"): {"TIM BONNER": "REP"},
}
ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def heading(line: str) -> tuple[str, str] | None:
    if line == "GOVERNOR/LIEUTENANT GOVERNOR":
        return "Governor", ""
    match = re.fullmatch(r"REPRESENTATIVE IN CONGRESS (\d+)(?:ST|ND|RD|TH) CONGRESSIONAL DISTRICT", line)
    if match:
        return "U.S. House", match[1]
    match = re.fullmatch(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) LEGISLATIVE DISTRICT", line)
    if match:
        return "State House", match[1]
    return None


def parse(text: str) -> dict[tuple[str, str], list[dict]]:
    contests = {}
    current = None
    for line in text.splitlines():
        if key := heading(line):
            if key not in CHOICES or key in contests:
                raise ValueError(f"Unexpected Butler contest: {key}")
            current = key
            contests[key] = []
            continue
        if line == "REFERENDUM":
            current = None
            continue
        if current is None:
            continue
        match = ROW.fullmatch(line)
        if not match:
            continue
        candidate = match[1]
        if candidate not in (*CHOICES[current], "Write-In Totals"):
            continue
        votes, day, mail, provisional = (int(value.replace(",", "")) for value in match.groups()[1:])
        if votes != day + mail + provisional:
            raise ValueError(f"Butler vote split mismatch: {current} {line}")
        party = "WRI" if candidate == "Write-In Totals" else CHOICES[current][candidate]
        contests[current].append(dict(
            office=current[0], district=current[1], party=party,
            candidate="Write-in" if party == "WRI" else candidate.title(),
            votes=votes, election_day=day, mail=mail, provisional=provisional,
        ))
    for key, rows in contests.items():
        expected = set(CHOICES[key].values()) | {"WRI"}
        if len(rows) != len(expected) or {row["party"] for row in rows} != expected:
            raise ValueError(f"Missing Butler candidate: {key}")
    return contests


def read_butler() -> dict[str, dict[tuple[str, str], list[dict]]]:
    precinct_pdf = PdfReader(BASE / "butler.pdf")
    if len(precinct_pdf.pages) != 190:
        raise ValueError("Expected 190 Butler precinct pages")
    result = {}
    for i in range(0, 190, 2):
        pages = [precinct_pdf.pages[j].extract_text().splitlines() for j in (i, i + 1)]
        if any(lines[:5] != ["Precinct Summary Results Report", "2026 Federal General",
                             "November 3, 2026", "OFFICIAL RESULTS", "Butler County"] for lines in pages):
            raise ValueError(f"Butler report is not official: page {i + 1}")
        precinct = pages[0][5]
        if pages[1][5] != precinct or precinct in result:
            raise ValueError(f"Duplicate or split Butler precinct: {precinct}")
        contests = parse("\n".join("\n".join(lines[6:]) for lines in pages))
        if ("Governor", "") not in contests or ("U.S. House", "16") not in contests:
            raise ValueError(f"Missing Butler statewide contest: {precinct}")
        if sum(key[0] == "State House" for key in contests) != 1:
            raise ValueError(f"Missing Butler House contest: {precinct}")
        result[precinct] = contests
    if len(result) != 95:
        raise ValueError(f"Expected 95 Butler precincts, found {len(result)}")
    summary_pdf = PdfReader(BASE / "butler_summary.pdf")
    if len(summary_pdf.pages) != 4:
        raise ValueError("Unexpected Butler summary page count")
    summary = parse("\n".join(page.extract_text() for page in summary_pdf.pages))
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for contests in result.values():
        for key, rows in contests.items():
            for row in rows:
                for i, field in enumerate(("votes", "election_day", "mail", "provisional")):
                    totals[key][row["party"]][i] += row[field]
    if set(totals) != set(summary):
        raise ValueError("Butler precinct and summary contests differ")
    for key, rows in summary.items():
        expected = {row["party"]: (row["votes"], row["election_day"], row["mail"], row["provisional"])
                    for row in rows}
        if {party: tuple(values) for party, values in totals[key].items()} != expected:
            raise ValueError(f"Butler precinct totals differ from official summary: {key}")
    return result

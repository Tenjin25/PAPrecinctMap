"""Read Northumberland County's official 2026 general precinct returns."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
CHOICE = re.compile(r"^(DEM|REP|LIB) (.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
WRITE_IN = re.compile(r"^Write-In Totals ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def contest_key(line: str) -> tuple[str, str] | None:
    if line == "Governor & Lieutenant Governor":
        return "Governor", ""
    match = re.fullmatch(r"Representative in Congress (\d+)(?:st|nd|rd|th) District", line)
    if match:
        return "U.S. House", match[1]
    match = re.fullmatch(r"Representative in (?:the )?General Assembly (\d+)(?:st|nd|rd|th) District", line)
    if match:
        return "State House", match[1]
    return None


def parse_contests(text: str) -> dict[tuple[str, str], dict[str, tuple[str, tuple[int, int, int, int]]]]:
    contests = {}
    current = None
    for line in text.splitlines():
        key = contest_key(line)
        if key:
            if key in contests:
                raise ValueError(f"Duplicate Northumberland contest: {key}")
            current = key
            contests[key] = {}
            continue
        if line.startswith(("City of Shamokin Home Rule", "Commission Member Shamokin")):
            current = None
            continue
        if current is None:
            continue
        match = CHOICE.match(line)
        if match:
            party, candidate = match[1], match[2].title()
            numbers = match.groups()[2:]
        else:
            match = WRITE_IN.match(line)
            if not match:
                continue
            party, candidate = "WRI", "Write-in"
            numbers = match.groups()
        values = tuple(int(number.replace(",", "")) for number in numbers)
        if values[0] != sum(values[1:]) or party in contests[current]:
            raise ValueError(f"Invalid Northumberland vote split: {current} {party}")
        contests[current][party] = candidate, values
    return contests


def read_northumberland() -> dict[str, dict[tuple[str, str], list[dict]]]:
    precinct_pdf = PdfReader(BASE / "northumberland.pdf")
    if len(precinct_pdf.pages) != 156:
        raise ValueError("Unexpected Northumberland precinct page count")
    summary_pdf = PdfReader(BASE / "northumberland_summary.pdf")
    summary = parse_contests("\n".join(page.extract_text() for page in summary_pdf.pages))
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    result = defaultdict(dict)
    for page in precinct_pdf.pages:
        lines = page.extract_text().splitlines()
        if lines[3] != "OFFICIAL RESULTS" or lines[4] != "Northumberland County":
            raise ValueError("Northumberland precinct report is not labeled official")
        precinct = lines[5]
        for contest, parties in parse_contests("\n".join(lines[6:])).items():
            if contest in result[precinct]:
                raise ValueError(f"Duplicate Northumberland precinct contest: {precinct} {contest}")
            result[precinct][contest] = []
            for party, (candidate, values) in parties.items():
                if contest[0] == "Governor" and party != "WRI":
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                for i, value in enumerate(values):
                    totals[contest][party][i] += value
                result[precinct][contest].append(dict(office=contest[0], district=contest[1], party=party,
                    candidate=candidate, votes=values[0], election_day=values[1], mail=values[2], provisional=values[3]))
    if len(result) != 74 or set(totals) != set(summary):
        raise ValueError("Northumberland precinct or contest coverage differs from summary")
    for precinct, contests in result.items():
        if ("Governor", "") not in contests or ("U.S. House", "9") not in contests:
            raise ValueError(f"Missing Northumberland statewide contest: {precinct}")
        if sum(key[0] == "State House" for key in contests) != 1:
            raise ValueError(f"Missing Northumberland House contest: {precinct}")
    for contest, parties in summary.items():
        if {party: tuple(values) for party, values in totals[contest].items()} != {
            party: values for party, (_, values) in parties.items()
        }:
            raise ValueError(f"Northumberland precinct totals differ from official summary: {contest}")
    return dict(result)

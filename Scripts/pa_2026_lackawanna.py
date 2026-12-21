"""Read Lackawanna County's certified 2026 precinct report."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader

from pa_2026_clarity import contest_key


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
CHOICE = re.compile(r"^(DEM|REP|LIB) (.+?) ([\d,]+) \d+\.\d+% ([\d,]+) ([\d,]+) ([\d,]+)$")
WRITE_IN = re.compile(r"^Write-In Totals ([\d,]+) \d+\.\d+% ([\d,]+) ([\d,]+) ([\d,]+)$")


def parse_contests(text: str) -> dict[tuple[str, str], dict[str, tuple[str, tuple[int, int, int, int]]]]:
    contests = {}
    current = None
    for line in text.splitlines():
        if line == "GOVERNOR AND LIEUTENANT GOVERNOR" or line.startswith((
            "REPRESENTATIVE IN CONGRESS ", "SENATOR IN THE GENERAL ASSEMBLY ",
            "REPRESENTATIVE IN THE GENERAL ASSEMBLY ",
        )):
            current = contest_key(line + " (Vote For 1)")
            if current is None or current in contests:
                raise ValueError(f"Unexpected Lackawanna contest: {line}")
            contests[current] = {}
            continue
        if current is None:
            continue
        match = CHOICE.match(line)
        if match:
            party = match[1]
            candidate = match[2].title()
            numbers = tuple(int(value.replace(",", "")) for value in (match[3], match[4], match[5], match[6]))
        else:
            match = WRITE_IN.match(line)
            if not match:
                continue
            party = "WRI"
            candidate = "Write-in"
            numbers = tuple(int(value.replace(",", "")) for value in match.groups())
        if numbers[0] != sum(numbers[1:]) or party in contests[current]:
            raise ValueError(f"Invalid Lackawanna vote split: {current} {party}")
        contests[current][party] = candidate, numbers
    return contests


def read_lackawanna() -> dict[str, dict[tuple[str, str], list[dict]]]:
    precinct_pdf = PdfReader(BASE / "lackawanna.pdf")
    if len(precinct_pdf.pages) != 326:
        raise ValueError("Expected two pages for each of 163 Lackawanna precincts")
    summary_pdf = PdfReader(BASE / "lackawanna_summary.pdf")
    summary = parse_contests("\n".join(page.extract_text() for page in summary_pdf.pages))
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    result = {}
    for pos in range(0, 326, 2):
        first = precinct_pdf.pages[pos].extract_text()
        second = precinct_pdf.pages[pos + 1].extract_text()
        name = first.splitlines()[0]
        if second.splitlines()[0] != name or name in result:
            raise ValueError(f"Unexpected Lackawanna precinct pages: {name}")
        contests = parse_contests(first)
        if ("Governor", "") not in contests or ("U.S. House", "8") not in contests:
            raise ValueError(f"Missing Lackawanna statewide contest: {name}")
        result[name] = {}
        for contest, parties in contests.items():
            if not {"DEM", "REP"} <= parties.keys() or "WRI" not in parties:
                raise ValueError(f"Missing Lackawanna party: {name} {contest}")
            result[name][contest] = []
            for party, (candidate, values) in parties.items():
                for i, value in enumerate(values):
                    totals[contest][party][i] += value
                if contest[0] == "Governor" and party != "WRI":
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                result[name][contest].append(dict(office=contest[0], district=contest[1], party=party,
                    candidate=candidate, votes=values[0], election_day=values[1], mail=values[2], provisional=values[3]))
    if len(result) != 163 or set(totals) != set(summary):
        raise ValueError("Lackawanna precinct or contest coverage differs from summary")
    for contest, parties in summary.items():
        if {party: tuple(values) for party, values in totals[contest].items()} != {
            party: values for party, (_, values) in parties.items()
        }:
            raise ValueError(f"Lackawanna precinct totals differ from certified summary: {contest}")
    return result

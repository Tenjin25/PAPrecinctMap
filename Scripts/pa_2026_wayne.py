"""Read Wayne County's official 2026 general precinct returns."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
CHOICES = {
    ("Governor", ""): {"JOSH SHAPIRO": "DEM", "STACY GARRITY": "REP", "KEN KRAWCHUK": "LIB"},
    ("U.S. House", "8"): {"PAIGE COGNETTI": "DEM", "ROB BRESNAHAN JR": "REP"},
    ("State Senate", "20"): {"JACKIE BAKER": "DEM", "LISA BAKER": "REP"},
    ("State Senate", "40"): {"BRIAN WRIGHTSON": "DEM", "ROSEMARY BROWN": "REP"},
    ("State House", "111"): {"KYLE DEVLIN": "DEM", "JONATHAN FRITZ": "REP"},
    ("State House", "139"): {"DOMINIQUE AZZOLLINI": "DEM", "JEFF OLSOMMER": "REP"},
}


def heading(line: str) -> tuple[str, str] | None:
    if line == "GOVERNOR AND LIEUTENANT GOVERNOR (Vote for 1)":
        return "Governor", ""
    for prefix, office in (
        ("REPRESENTATIVE IN CONGRESS", "U.S. House"),
        ("SENATOR IN THE GENERAL ASSEMBLY", "State Senate"),
        ("REPRESENTATIVE IN THE GENERAL ASSEMBLY", "State House"),
    ):
        match = re.fullmatch(rf"{prefix} (\d+)(?:ST|ND|RD|TH) DISTRICT \(Vote for 1\)", line)
        if match:
            return office, match[1]
    return None


def parse(lines: list[str]) -> dict[str, dict[tuple[str, str], list[dict]]]:
    result: dict[str, dict[tuple[str, str], list[dict]]] = defaultdict(dict)
    precinct = None
    contest = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("Precinct "):
            precinct = line.removeprefix("Precinct ")
            contest = None
        elif line == "All Precincts":
            break
        elif key := heading(line):
            if precinct is None or key not in CHOICES or key in result[precinct]:
                raise ValueError(f"Unexpected Wayne contest: {precinct} {key}")
            contest = key
            result[precinct][key] = []
        elif contest is not None and line in (*CHOICES[contest], "Write-in"):
            if i + 5 >= len(lines) or not re.fullmatch(r"[\d,]+", lines[i + 1]):
                raise ValueError(f"Incomplete Wayne vote row: {precinct} {contest} {line}")
            votes, day, mail, provisional = (
                int(lines[i + offset].replace(",", "")) for offset in (1, 3, 4, 5)
            )
            if votes != day + mail + provisional:
                raise ValueError(f"Wayne vote split mismatch: {precinct} {contest} {line}")
            party = "WRI" if line == "Write-in" else CHOICES[contest][line]
            candidate = "Write-in" if party == "WRI" else (
                {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                if contest[0] == "Governor" else line.title()
            )
            result[precinct][contest].append(dict(
                office=contest[0], district=contest[1], party=party, candidate=candidate,
                votes=votes, election_day=day, mail=mail, provisional=provisional,
            ))
            i += 5
        i += 1
    return dict(result)


def read_wayne() -> dict[str, dict[tuple[str, str], list[dict]]]:
    precinct_pdf = PdfReader(BASE / "wayne.pdf")
    if len(precinct_pdf.pages) != 24:
        raise ValueError("Unexpected Wayne precinct page count")
    lines = []
    for number, page in enumerate(precinct_pdf.pages, 1):
        page_lines = page.extract_text().splitlines()
        if ("WAYNE COUNTY, NOVEMBER 3, 2026 GENERAL ELECTION" not in page_lines[1]
                or "35 precincts reported out of 35 total" != page_lines[4]
                or page_lines[-1] != f"Page: {number} of 24"):
            raise ValueError(f"Unexpected Wayne precinct page header: {number}")
        lines.extend(page_lines[13:-1])
    result = parse(lines)
    if len(result) != 35:
        raise ValueError(f"Expected 35 Wayne precincts, found {len(result)}")
    for precinct, contests in result.items():
        if (("Governor", "") not in contests or ("U.S. House", "8") not in contests
                or sum(key[0] == "State Senate" for key in contests) != 1
                or sum(key[0] == "State House" for key in contests) != 1):
            raise ValueError(f"Missing Wayne contest: {precinct}")
        for key, rows in contests.items():
            expected = set(CHOICES[key].values()) | {"WRI"}
            if {row["party"] for row in rows} != expected or len(rows) != len(expected):
                raise ValueError(f"Missing Wayne candidate: {precinct} {key}")
    summary_pdf = PdfReader(BASE / "wayne_summary.pdf")
    if len(summary_pdf.pages) != 1:
        raise ValueError("Unexpected Wayne summary page count")
    summary_lines = summary_pdf.pages[0].extract_text().splitlines()
    if "35 precincts reported out of 35 total" != summary_lines[4]:
        raise ValueError("Wayne summary has incomplete precinct coverage")
    summary = parse(["Precinct SUMMARY", *summary_lines[14:]])["SUMMARY"]
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for contests in result.values():
        for key, rows in contests.items():
            for row in rows:
                for offset, field in enumerate(("votes", "election_day", "mail", "provisional")):
                    totals[key][row["party"]][offset] += row[field]
    for key, rows in summary.items():
        expected = {row["party"]: tuple(row[field] for field in
                    ("votes", "election_day", "mail", "provisional")) for row in rows}
        if {party: tuple(values) for party, values in totals[key].items()} != expected:
            raise ValueError(f"Wayne precinct totals differ from summary: {key}")
    if set(totals) != set(summary):
        raise ValueError("Wayne contest coverage differs from summary")
    return result

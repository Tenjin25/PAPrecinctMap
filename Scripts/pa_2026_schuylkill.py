"""Read Schuylkill County's official 2026 general precinct summary."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
PRECINCT = BASE / "schuylkill_precinct.pdf"
SUMMARY = BASE / "schuylkill_summary.pdf"
HASHES = {
    PRECINCT: "1294891d2cf677a767cde2010c8c9ef3b4864d3e6ab894663adf61a78432e2b0",
    SUMMARY: "de4f5af3c91d97ff49895c51cf2612ed2e1221bccbdc8cb62b7e9a0647c6127f",
}
ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
HOUSE = re.compile(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:st|nd|rd|th) District")
EXPECTED = {
    ("Governor", ""): {"DEM": 20311, "REP": 26848, "LIB": 878, "WRI": 71},
    ("U.S. House", "9"): {"DEM": 18934, "REP": 29281, "WRI": 79},
    ("State House", "107"): {"DEM": 1888, "REP": 6173, "WRI": 14},
    ("State House", "116"): {"REP": 4062, "WRI": 239},
    ("State House", "123"): {"DEM": 8397, "REP": 13601, "WRI": 35},
    ("State House", "124"): {"DEM": 4101, "REP": 8987, "WRI": 15},
}


def heading(line: str) -> tuple[str, str] | None:
    if line == "GOVERNOR AND LIEUTENANT GOVERNOR":
        return "Governor", ""
    if line == "REPRESENTATIVE IN CONGRESS":
        return "U.S. House", "9"
    match = HOUSE.fullmatch(line)
    return ("State House", match[1]) if match else None


def parse_pages(pages: list[str], precinct: str) -> dict[tuple[str, str], list[dict]]:
    contests = {}
    current = None
    for page in pages:
        for line in page.splitlines():
            contest = heading(line)
            if contest:
                if contest in contests or contest not in EXPECTED:
                    raise ValueError(f"Unexpected Schuylkill contest: {precinct} {contest}")
                current = contest
                contests[current] = []
                continue
            if current is None:
                continue
            match = ROW.fullmatch(line)
            if not match:
                continue
            title, *numbers = match.groups()
            if title == "Write-In Totals":
                party, name = "WRI", "Write-in"
            elif title.startswith(("DEM ", "REP ", "LIB ")):
                party, name = title.split(" ", 1)
            else:
                continue
            values = [int(x.replace(",", "")) for x in numbers]
            if values[0] != sum(values[1:]):
                raise ValueError(f"Schuylkill vote method mismatch: {precinct} {current} {line}")
            if current == ("Governor", "") and party != "WRI":
                name = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
            row = dict(office=current[0], district=current[1], party=party, candidate=name,
                       votes=values[0], election_day=values[1], mail=values[2], provisional=values[3])
            contests[current].append(row)
    if not {("Governor", ""), ("U.S. House", "9")} <= set(contests):
        raise ValueError(f"Missing Schuylkill major contest: {precinct}")
    if len(contests) != 3 or len(contests[("Governor", "")]) != 4:
        raise ValueError(f"Unexpected Schuylkill contest coverage: {precinct}")
    for contest, rows in contests.items():
        if {row["party"] for row in rows} != set(EXPECTED[contest]):
            raise ValueError(f"Unexpected Schuylkill candidates: {precinct} {contest}")
    return contests


def read_schuylkill() -> dict[str, dict[tuple[str, str], list[dict]]]:
    for path, expected_hash in HASHES.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"Schuylkill official report changed: {path.name}")
    reader = PdfReader(PRECINCT)
    if len(reader.pages) != 250:
        raise ValueError("Unexpected Schuylkill precinct report page count")
    result = {}
    totals = defaultdict(lambda: defaultdict(int))
    for i in range(0, 250, 2):
        pages = [reader.pages[i].extract_text() or "", reader.pages[i + 1].extract_text() or ""]
        for offset, text in enumerate(pages):
            if "OFFICIAL RESULTS\nSchuylkill County" not in text or f"Page {i + offset + 1} of 250" not in text:
                raise ValueError(f"Unexpected Schuylkill report page {i + offset + 1}")
        names = [re.search(r"Schuylkill County\n([^\n]+)", text).group(1) for text in pages]
        if names[0] != names[1] or names[0] in result:
            raise ValueError(f"Schuylkill precinct pages differ or duplicate: {names}")
        contests = parse_pages(pages, names[0])
        result[names[0]] = contests
        for contest, rows in contests.items():
            for row in rows:
                totals[contest][row["party"]] += row["votes"]
    if len(result) != 125 or {key: dict(values) for key, values in totals.items()} != EXPECTED:
        raise ValueError(f"Schuylkill precinct totals differ: {dict(totals)}")
    summary = "\n".join(page.extract_text() or "" for page in PdfReader(SUMMARY).pages)
    if "OFFICIAL RESULTS\nSchuylkill County" not in summary or "125 of 125Election Day Precincts Reporting" not in summary:
        raise ValueError("Unexpected Schuylkill official summary")
    for contest, parties in EXPECTED.items():
        for party, votes in parties.items():
            if party != "WRI" and f"{votes:,}" not in summary:
                raise ValueError(f"Schuylkill summary missing {contest} {party} total")
    return result

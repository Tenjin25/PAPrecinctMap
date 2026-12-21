"""Read Fulton County's certified 2026 general precinct returns."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
CHOICES = {
    ("Governor", ""): {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LBR": "Ken Krawchuk"},
    ("U.S. House", "13"): {"DEM": "Beth Farnham", "REP": "John Joyce"},
    ("State Senate", "30"): {"DEM": "Sean Steeg", "REP": "Judy Ward"},
    ("State House", "78"): {"REP": "Jesse Topper"},
}


def heading(line: str) -> tuple[str, str] | None:
    if line.startswith("GOVERNOR AND LIEUTENANT GOVERNOR -"):
        return "Governor", ""
    if line.startswith("REPRESENTATIVE IN CONGRESS 13TH DISTRICT -"):
        return "U.S. House", "13"
    if line.startswith("SENATOR IN THE GENERAL ASSEMBLY 30TH DISTRICT -"):
        return "State Senate", "30"
    if line.startswith("REPRESENTATIVE IN THE GENERAL ASSEMBLY 78TH DISTRICT -"):
        return "State House", "78"
    return None


def parse(lines: list[str]) -> dict[tuple[str, str], list[dict]]:
    contests: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
    current = None
    for i, line in enumerate(lines):
        if key := heading(line):
            current = key
            continue
        if current is None:
            continue
        if line in CHOICES[current]:
            candidate = CHOICES[current][line]
            party = "LIB" if line == "LBR" else line
            if not any(candidate.upper() in item.upper() for item in lines[max(0, i - 5):i]):
                raise ValueError(f"Fulton candidate name mismatch: {current} {candidate}")
        elif line.endswith("(W)"):
            candidate, party = "Write-in", "WRI"
        else:
            continue
        try:
            mail, day, provisional, votes = (int(lines[i + offset].replace(",", "")) for offset in (1, 3, 5, 7))
        except (IndexError, ValueError) as exc:
            raise ValueError(f"Incomplete Fulton vote row: {current} {line}") from exc
        if votes != mail + day + provisional:
            raise ValueError(f"Fulton vote split mismatch: {current} {line}")
        row = contests[current].get(party)
        if row is None:
            contests[current][party] = dict(
                office=current[0], district=current[1], party=party, candidate=candidate,
                votes=votes, election_day=day, mail=mail, provisional=provisional,
            )
        elif party == "WRI":
            for field, value in (("votes", votes), ("election_day", day), ("mail", mail), ("provisional", provisional)):
                row[field] += value
        else:
            raise ValueError(f"Duplicate Fulton candidate: {current} {party}")
    result = {key: list(rows.values()) for key, rows in contests.items()}
    for key, rows in result.items():
        expected = {"LIB" if x == "LBR" else x for x in CHOICES[key]} | {"WRI"}
        if {row["party"] for row in rows} != expected:
            raise ValueError(f"Missing Fulton candidate: {key}")
    return result


def read_fulton() -> dict[str, dict[tuple[str, str], list[dict]]]:
    pdf = PdfReader(BASE / "fulton.pdf")
    if len(pdf.pages) != 59:
        raise ValueError("Unexpected Fulton precinct page count")
    result = {}
    for i in range(7, 59, 4):
        pages = [pdf.pages[j].extract_text().splitlines() for j in range(i, i + 4)]
        precinct = pages[0][0]
        if any(lines[0] != precinct or "Official Results" not in lines[:4] for lines in pages):
            raise ValueError(f"Unexpected Fulton precinct page group: {i + 1}")
        if precinct in result:
            raise ValueError(f"Duplicate Fulton precinct: {precinct}")
        result[precinct] = parse([line for lines in pages for line in lines])
        if set(result[precinct]) != set(CHOICES):
            raise ValueError(f"Missing Fulton contest: {precinct}")
    if len(result) != 13:
        raise ValueError("Expected 13 Fulton precincts")
    summary = PdfReader(BASE / "fulton_summary.pdf")
    if len(summary.pages) != 11:
        raise ValueError("Unexpected Fulton summary page count")
    summary_contests = parse([line for page in summary.pages[8:] for line in page.extract_text().splitlines()])
    if set(summary_contests) != set(CHOICES):
        raise ValueError("Fulton summary contest coverage mismatch")
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for contests in result.values():
        for key, rows in contests.items():
            for row in rows:
                for i, field in enumerate(("votes", "election_day", "mail", "provisional")):
                    totals[key][row["party"]][i] += row[field]
    for key, rows in summary_contests.items():
        expected = {row["party"]: (row["votes"], row["election_day"], row["mail"], row["provisional"])
                    for row in rows}
        if {party: tuple(values) for party, values in totals[key].items()} != expected:
            raise ValueError(f"Fulton precinct totals differ from certified summary: {key}")
    return result

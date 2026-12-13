"""Read Huntingdon County's final 2026 precinct report and summary.

The county calls these files FINAL, although their Electionware template still
prints UNOFFICIAL RESULTS. Every candidate and vote-method total is checked
against the county final summary, including the state-certified governor total.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/huntingdon.pdf"
SUMMARY = SOURCE.with_name("huntingdon_summary.pdf")
CANDIDATES = {
    ("Governor", ""): {
        "DEM JOSH SHAPIRO": ("DEM", "Josh Shapiro"),
        "REP STACY GARRITY": ("REP", "Stacy Garrity"),
        "LIB KEN KRAWCHUK": ("LIB", "Ken Krawchuk"),
    },
    ("U.S. House", "13"): {
        "DEM BETH FARNHAM": ("DEM", "Beth Farnham"),
        "REP JOHN JOYCE": ("REP", "John Joyce"),
    },
    ("State Senate", "30"): {
        "DEM SEAN STEEG": ("DEM", "Sean Steeg"),
        "REP JUDY WARD": ("REP", "Judy Ward"),
    },
    ("State House", "80"): {
        "DEM SARAH HOLLAND": ("DEM", "Sarah Holland"),
        "REP SCOTT BARGER": ("REP", "Scott Barger"),
    },
    ("State House", "81"): {
        "DEM CALEB J DONAHUE": ("DEM", "Caleb J Donahue"),
        "REP RICH IRVIN": ("REP", "Rich Irvin"),
    },
}
ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def heading(line: str) -> tuple[str, str] | None:
    if line == "GOVERNOR AND LIEUTENANT GOVERNOR":
        return "Governor", ""
    if line == "REPRESENTATIVE IN CONGRESS":
        return "U.S. House", "13"
    if line == "SENATOR 30TH DISTRICT":
        return "State Senate", "30"
    match = re.fullmatch(r"REPRESENTATIVE (80TH|81ST) DISTRICT", line)
    return ("State House", match[1][:2]) if match else None


def numbers(match: re.Match) -> tuple[int, int, int, int]:
    return tuple(int(value.replace(",", "")) for value in match.groups()[1:])


def read_huntingdon() -> dict[str, dict[tuple[str, str], list[dict]]]:
    result = defaultdict(dict)
    ballots = {}
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 59:
            raise ValueError(f"Unexpected Huntingdon precinct report length: {len(pdf.pages)}")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if (len(lines) < 10 or "UNOFFICIAL RESULTS" not in lines[0]
                    or lines[1] != "General Election" or lines[2] != "November 3, 2026 Huntingdon County"):
                raise ValueError(f"Unexpected Huntingdon final report page {page.page_number}")
            precinct = lines[3]
            ballot_line = next((ROW.fullmatch(line) for line in lines if line.startswith("Ballots Cast - Total ")), None)
            if ballot_line:
                ballots[precinct] = numbers(ballot_line)
            elif precinct not in ballots:
                raise ValueError(f"Huntingdon continuation lacks turnout: {precinct}")
            contest = None
            entries = []
            remainder = {}

            def finish() -> None:
                if contest is None:
                    return
                if contest in result[precinct]:
                    raise ValueError(f"Duplicate Huntingdon contest: {precinct} {contest}")
                if {row["candidate"] for row in entries} != {candidate for _, candidate in CANDIDATES[contest].values()}:
                    raise ValueError(f"Missing Huntingdon candidate: {precinct} {contest}")
                if set(remainder) != {"Write-In Totals", "Overvotes", "Undervotes"}:
                    raise ValueError(f"Missing Huntingdon ballot accounting: {precinct} {contest}")
                candidate_values = [tuple(row[key] for key in ("votes", "election_day", "mail", "provisional")) for row in entries]
                for index, ballot_total in enumerate(ballots[precinct]):
                    total = sum(values[index] for values in candidate_values)
                    total += sum(values[index] for values in remainder.values())
                    if total != ballot_total:
                        raise ValueError(f"Huntingdon ballot accounting differs: {precinct} {contest} {index}")
                if contest[0] != "Governor":
                    total, day, mail, provisional = remainder["Write-In Totals"]
                    entries.append({"office": contest[0], "district": contest[1], "party": "WRI",
                                    "candidate": "Write-in", "votes": total,
                                    "election_day": day, "mail": mail, "provisional": provisional})
                result[precinct][contest] = entries.copy()

            for line in lines[4:]:
                new_contest = heading(line)
                if new_contest:
                    finish()
                    contest = new_contest
                    entries = []
                    remainder = {}
                    continue
                if line.startswith("REDUCTION DUDLEY"):
                    finish()
                    contest = None
                    continue
                if contest is None:
                    continue
                match = ROW.fullmatch(line)
                if not match:
                    continue
                label = match[1]
                total, day, mail, provisional = numbers(match)
                if total != day + mail + provisional:
                    raise ValueError(f"Huntingdon vote methods differ: {precinct} {contest} {label}")
                if label in CANDIDATES[contest]:
                    party, candidate = CANDIDATES[contest][label]
                    entries.append({"office": contest[0], "district": contest[1], "party": party,
                                    "candidate": candidate, "votes": total,
                                    "election_day": day, "mail": mail, "provisional": provisional})
                elif label in {"Write-In Totals", "Overvotes", "Undervotes"}:
                    remainder[label] = (total, day, mail, provisional)
            finish()
    if len(result) != 58 or sum(len(contests) for contests in result.values()) != 232:
        raise ValueError(f"Huntingdon precinct/contest count differs: {len(result)}")
    official = defaultdict(dict)
    with pdfplumber.open(SUMMARY) as pdf:
        if len(pdf.pages) != 3 or "UNOFFICIAL RESULTS" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Unexpected Huntingdon final county summary")
        contest = None
        for page in pdf.pages[1:]:
            for line in (page.extract_text() or "").splitlines():
                new_contest = heading(line)
                if new_contest:
                    contest = new_contest
                match = ROW.fullmatch(line)
                if contest and match:
                    label = match[1]
                    if label in CANDIDATES[contest]:
                        official[contest][CANDIDATES[contest][label][1]] = numbers(match)
                    elif label == "Write-In Totals" and contest[0] != "Governor":
                        official[contest]["Write-in"] = numbers(match)
    if set(official) != set(CANDIDATES):
        raise ValueError("Huntingdon final summary lacks a contest")
    for contest, expected in official.items():
        actual = defaultdict(lambda: [0, 0, 0, 0])
        for contests in result.values():
            for row in contests.get(contest, []):
                for index, key in enumerate(("votes", "election_day", "mail", "provisional")):
                    actual[row["candidate"]][index] += row[key]
        if {name: tuple(counts) for name, counts in actual.items()} != expected:
            raise ValueError(f"Huntingdon precincts differ from final county summary: {contest}")
    governor = official[("Governor", "")]
    if {name: governor[name][0] for name in ("Josh Shapiro", "Stacy Garrity", "Ken Krawchuk")} != {
            "Josh Shapiro": 5102, "Stacy Garrity": 10632, "Ken Krawchuk": 247}:
        raise ValueError("Huntingdon final governor result differs from certified state totals")
    return result

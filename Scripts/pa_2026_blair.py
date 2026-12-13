"""Read Blair County's official 2026 general election precinct summary."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/blair.pdf"
SUMMARY = SOURCE.with_name("blair_summary.pdf")
CANDIDATES = {
    ("Governor", ""): {
        "DEM SHAPIRO / DAVIS": ("DEM", "Josh Shapiro"),
        "REP GARRITY / RICHEY": ("REP", "Stacy Garrity"),
        "LIB KRAWCHUK / THOMAS": ("LIB", "Ken Krawchuk"),
    },
    ("U.S. House", "13"): {
        "DEM BETH FARNHAM": ("DEM", "Beth Farnham"),
        "REP JOHN JOYCE": ("REP", "John Joyce"),
    },
    ("State Senate", "30"): {
        "DEM SEAN STEEG": ("DEM", "Sean Steeg"),
        "REP JUDY WARD": ("REP", "Judy Ward"),
    },
    ("State House", "79"): {
        "DEM CALEB MCCOY": ("DEM", "Caleb McCoy"),
        "REP ANDREA C VEROBISH": ("REP", "Andrea C Verobish"),
    },
    ("State House", "80"): {
        "DEM SARAH HOLLAND": ("DEM", "Sarah Holland"),
        "REP SCOTT BARGER": ("REP", "Scott Barger"),
    },
}
VOTE_ROW = re.compile(r"^(.+?) ([\d,]+)$")
SUMMARY_ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def read_blair() -> dict[str, dict[tuple[str, str], list[dict]]]:
    result = defaultdict(dict)
    ballot_counts = {}
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 186:
            raise ValueError(f"Unexpected Blair report length: {len(pdf.pages)}")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if (len(lines) < 10 or "OFFICIAL RESULTS" not in lines[0]
                    or lines[1] != "General Election" or "November 3, 2026" not in lines[2]
                    or "BLAIR COUNTY, PENNSYLVANIA" not in lines[2]):
                raise ValueError(f"Blair page lacks official general election label: {page.page_number}")
            precinct = lines[3].strip()
            if page.page_number % 2 == 1:
                ballot_line = next((line for line in lines if line.startswith("Ballots Cast - Total ")), None)
                if ballot_line is None:
                    raise ValueError(f"Missing Blair turnout: {precinct}")
                ballot_counts[precinct] = int(ballot_line.rsplit(" ", 1)[1].replace(",", ""))
            elif precinct not in ballot_counts:
                raise ValueError(f"Blair continuation page lacks first page: {precinct}")
            contest = None
            entries = []
            write_in = overvotes = undervotes = None

            def finish() -> None:
                if contest is None:
                    return
                if contest in result[precinct]:
                    raise ValueError(f"Duplicate Blair contest: {precinct} {contest}")
                if {row["candidate"] for row in entries} != {name for _, name in CANDIDATES[contest].values()}:
                    raise ValueError(f"Missing Blair candidate: {precinct} {contest}")
                if None in (write_in, overvotes, undervotes):
                    raise ValueError(f"Missing Blair contest total: {precinct} {contest}")
                if sum(row["votes"] for row in entries) + write_in + overvotes + undervotes != ballot_counts[precinct]:
                    raise ValueError(f"Blair ballot total differs: {precinct} {contest}")
                if contest[0] != "Governor":
                    entries.append({"office": contest[0], "district": contest[1], "party": "WRI",
                                    "candidate": "Write-in", "votes": write_in,
                                    "election_day": "", "mail": "", "provisional": ""})
                result[precinct][contest] = entries.copy()

            for line in lines[4:]:
                heading = None
                if line == "GOVERNOR / LIEUTENANT GOVERNOR":
                    heading = ("Governor", "")
                elif line == "REPRESENTATIVE IN CONGRESS":
                    heading = ("U.S. House", "13")
                elif line == "SENATOR IN THE GENERAL ASSEMBLY":
                    heading = ("State Senate", "30")
                else:
                    match = re.fullmatch(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)TH DISTRICT", line)
                    if match:
                        heading = ("State House", match[1])
                if heading:
                    finish()
                    contest = heading
                    entries = []
                    write_in = overvotes = undervotes = None
                    continue
                if contest is None:
                    continue
                match = VOTE_ROW.fullmatch(line)
                if not match:
                    continue
                label, raw = match.groups()
                votes = int(raw.replace(",", ""))
                if label in CANDIDATES[contest]:
                    party, candidate = CANDIDATES[contest][label]
                    entries.append({"office": contest[0], "district": contest[1], "party": party,
                                    "candidate": candidate, "votes": votes,
                                    "election_day": "", "mail": "", "provisional": ""})
                elif label == "Write-In Totals":
                    write_in = votes
                elif label == "Overvotes":
                    overvotes = votes
                elif label == "Undervotes":
                    undervotes = votes
            finish()
    if len(result) != 93 or sum(len(contests) for contests in result.values()) != 372:
        raise ValueError(f"Blair precinct/contest count differs: {len(result)}")
    if sum(ballot_counts.values()) != 44206:
        raise ValueError("Blair precinct turnout differs from official county summary")
    official = defaultdict(dict)
    with pdfplumber.open(SUMMARY) as pdf:
        if len(pdf.pages) != 3 or "OFFICIAL RESULTS" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Unexpected Blair official county summary")
        contest = None
        for page in pdf.pages[1:]:
            for line in (page.extract_text() or "").splitlines():
                if line == "GOVERNOR / LIEUTENANT GOVERNOR":
                    contest = ("Governor", "")
                elif line == "REPRESENTATIVE IN CONGRESS":
                    contest = ("U.S. House", "13")
                elif line == "SENATOR IN THE GENERAL ASSEMBLY":
                    contest = ("State Senate", "30")
                else:
                    match = re.fullmatch(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)TH DISTRICT", line)
                    if match:
                        contest = ("State House", match[1])
                match = SUMMARY_ROW.fullmatch(line)
                if contest and match:
                    label, total, *_ = match.groups()
                    if label in CANDIDATES[contest]:
                        official[contest][CANDIDATES[contest][label][1]] = int(total.replace(",", ""))
                    elif label == "Write-In Totals" and contest[0] != "Governor":
                        official[contest]["Write-in"] = int(total.replace(",", ""))
    if set(official) != set(CANDIDATES):
        raise ValueError("Blair official county summary lacks a contest")
    for contest, expected in official.items():
        actual = defaultdict(int)
        for contests in result.values():
            for row in contests.get(contest, []):
                actual[row["candidate"]] += row["votes"]
        if dict(actual) != expected:
            raise ValueError(f"Blair precinct totals differ from official county summary: {contest} {dict(actual)} != {expected}")
    return result

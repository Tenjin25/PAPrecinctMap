"""Read Montgomery County's certified, horizontally paginated statement of votes."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/montgomery.pdf"

# The PDF rotates and reverses candidate labels in its narrow column headers.
# Names here follow the county's certified report rather than its OCR order.
CANDIDATES = {
    ("Governor", ""): {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"},
    ("U.S. House", "1"): {"DEM": "Bob Harvie", "REP": "Brian Fitzpatrick"},
    ("U.S. House", "4"): {"DEM": "Madeleine Dean", "REP": "Aurora Stuski"},
    ("U.S. House", "5"): {"DEM": "Mary Gay Scanlon", "REP": "Nick Manganaro"},
    ("State Senate", "4"): {"DEM": "Art Haywood", "REP": "Todd Johnson"},
    ("State Senate", "12"): {"DEM": "Maria Collett", "REP": "Robert F Costello III"},
    ("State Senate", "24"): {"DEM": "Chris Thomas", "REP": "Tracy E Pennycuick"},
    ("State Senate", "44"): {"DEM": "Katie Muth", "REP": "Melissa DiCranian"},
    ("State House", "53"): {"DEM": "Steve Malagari", "REP": "Yanni Lambros"},
    ("State House", "54"): {"DEM": "Greg Scott"},
    ("State House", "61"): {"DEM": "Liz Hanbidge", "REP": "Angela Illingworth"},
    ("State House", "70"): {"DEM": "Matt Bradford"},
    ("State House", "131"): {"DEM": "Meriam Sabih", "REP": "Milou Mackenzie"},
    ("State House", "146"): {"DEM": "Joe Ciresi", "REP": "Jeffrey T Fartro"},
    ("State House", "147"): {"DEM": "Margaret Burke", "REP": "Donna M Scheuren"},
    ("State House", "148"): {"DEM": "Megan Griffin-Shelley"},
    ("State House", "149"): {"DEM": "Tim Briggs"},
    ("State House", "150"): {"DEM": "Joe Webster", "REP": "Frank J Pastella"},
    ("State House", "151"): {"DEM": "Melissa Cerrato", "REP": "Allen Arthur Anderson"},
    ("State House", "152"): {"DEM": "Nancy Guenst", "REP": "Eric Maier"},
    ("State House", "153"): {"DEM": "Ben Sanchez", "REP": "Cory L Toner"},
    ("State House", "154"): {"DEM": "Napoleon Nelson"},
}


def contest_heading(line: str) -> tuple[str, str] | None:
    if "(Vote for 1)" not in line:
        return None
    if line.startswith("Governor and Lieutenant Governor"):
        return "Governor", ""
    match = re.search(r"(\d+)(?:st|nd|rd|th) District", line)
    if not match:
        return None
    if line.startswith("Representative in Congress"):
        return "U.S. House", match[1]
    if line.startswith("Senator in the General Assembly"):
        return "State Senate", match[1]
    if line.startswith("Representative in the General Assembly"):
        return "State House", match[1]
    return None


def read_montgomery() -> dict[str, dict[tuple[str, str], list[dict]]]:
    rows = defaultdict(lambda: defaultdict(list))
    totals = defaultdict(dict)
    contest = None
    with pdfplumber.open(SOURCE) as pdf:
        cover = pdf.pages[0].extract_text() or ""
        if "CERTIFIED RESULTS" not in cover or len(pdf.pages) != 140:
            raise ValueError("Montgomery source is not the certified 140-page report")
        for page in pdf.pages[13:135]:
            lines = (page.extract_text() or "").splitlines()
            heading = contest_heading(lines[1]) if len(lines) > 1 else None
            if heading:
                contest = heading
            if contest not in CANDIDATES:
                raise ValueError(f"Unexpected Montgomery contest on page {page.page_number}: {contest}")
            for table in page.extract_tables():
                header = table[0]
                columns = []
                for index, label in enumerate(header):
                    if not label:
                        continue
                    reverse = " ".join(label[::-1].split()).upper()
                    party = next((p for p in ("DEM", "REP", "LIB") if f"({p})" in reverse), None)
                    if party:
                        if party not in CANDIDATES[contest]:
                            raise ValueError(f"Unexpected Montgomery party: {contest} {party}")
                        candidate = CANDIDATES[contest][party]
                        if any(token not in re.findall(r"[A-Z]+", reverse) for token in re.findall(r"[A-Z]+", candidate.upper()) if len(token) > 1):
                            raise ValueError(f"Montgomery candidate label differs: {contest} {candidate} {reverse}")
                        columns.append((index, party, candidate))
                    elif "WRITE-IN" in reverse and "UNRESOLVED" in reverse and contest[0] != "Governor":
                        columns.append((index, "WRI", "Write-in"))
                for row in table[1:]:
                    if not row or not row[0]:
                        continue
                    precinct = " ".join(row[0].split())
                    if precinct in {"County", "Montgomery County", "Cumulative", "Cumulative - Total"}:
                        continue
                    is_total = precinct in {"Montgomery County - Total", "County - Total"}
                    for index, party, candidate in columns:
                        raw = row[index] if index < len(row) else None
                        if not raw or not re.fullmatch(r"[\d,]+", raw):
                            continue
                        votes = int(raw.replace(",", ""))
                        key = (party, candidate)
                        if is_total:
                            prior = totals[contest].get(key)
                            if prior is not None and prior != votes:
                                raise ValueError(f"Conflicting Montgomery total: {contest} {key}")
                            totals[contest][key] = votes
                        else:
                            if any(r["party"] == party and r["candidate"] == candidate for r in rows[precinct][contest]):
                                raise ValueError(f"Duplicate Montgomery precinct result: {contest} {precinct} {candidate}")
                            rows[precinct][contest].append({"office": contest[0], "district": contest[1],
                                "party": party, "candidate": candidate, "votes": votes,
                                "election_day": "", "mail": "", "provisional": ""})
    if set(totals) != set(CANDIDATES):
        raise ValueError(f"Missing Montgomery contests: {set(CANDIDATES) - set(totals)}")
    for contest, candidates in totals.items():
        for (party, candidate), expected in candidates.items():
            actual = sum(r["votes"] for contests in rows.values() for r in contests.get(contest, [])
                         if r["party"] == party and r["candidate"] == candidate)
            if actual != expected:
                raise ValueError(f"Montgomery total mismatch: {contest} {candidate} {actual} != {expected}")
    governor = totals[("Governor", "")]
    if {party: governor.get((party, name)) for party, name in CANDIDATES[("Governor", "")].items()} != {
        "DEM": 286437, "REP": 103829, "LIB": 3645}:
        raise ValueError("Montgomery governor totals differ from certified county results")
    return rows

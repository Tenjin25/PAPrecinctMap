"""Read county Clarity precinct exports and reconcile their county totals."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
EXPECTED_PRECINCTS = {"ALLEGHENY": 1327, "DELAWARE": 383, "FAYETTE": 66, "LUZERNE": 186, "PIKE": 17, "YORK": 162}


def contest_key(label: str) -> tuple[str, str] | None:
    label = re.sub(r"\s*\((?:Vote For )?\s*1\s*\)$", "", label.strip(), flags=re.I)
    upper = " ".join(label.upper().split())
    if upper in {"GOVERNOR AND LIEUTENANT GOVERNOR", "GOVERNOR/LIEUTENANT GOVERNOR"}:
        return "Governor", ""
    match = re.search(r"\b(\d+)(?:ST|ND|RD|TH)?\b", upper)
    if not match:
        return None
    if upper.startswith("REPRESENTATIVE IN CONGRESS"):
        return "U.S. House", match[1]
    if upper.startswith("SENATOR IN THE GENERAL ASSEMBLY"):
        return "State Senate", match[1]
    if upper.startswith("REPRESENTATIVE IN THE GENERAL ASSEMBLY"):
        return "State House", match[1]
    return None


def cells(line: str) -> list[str]:
    if len(line) % 30:
        first_width = 30 + len(line) % 30
        if not line[first_width:first_width + 30].strip().replace(",", "").isdigit():
            raise ValueError(f"Clarity report has unexpected row width: {len(line)}")
        return [line[:first_width].strip()] + cells(line[first_width:])
    return [line[i:i + 30].strip() for i in range(0, len(line), 30)]


def read_clarity(county: str) -> dict[str, dict[tuple[str, str], list[dict]]]:
    if county not in EXPECTED_PRECINCTS:
        raise ValueError(f"Unsupported Clarity county: {county}")
    stem = county.lower()
    with ZipFile(BASE / f"{stem}_summary.zip") as archive:
        summary = list(csv.DictReader(io.StringIO(archive.read("summary.csv").decode("utf-8-sig"))))
    with ZipFile(BASE / f"{stem}_detailtxt.zip" if county in {"DELAWARE", "LUZERNE", "PIKE"} else BASE / f"{stem}_detail.zip") as archive:
        lines = archive.read("detail.txt").decode("utf-8-sig").splitlines()
    expected = defaultdict(list)
    for row in summary:
        contest = contest_key(row["contest name"])
        if contest:
            name = row["choice name"].strip()
            expected[contest].append((name, row["party name"].strip().upper(), int(row["total votes"].replace(",", ""))))
    result = defaultdict(lambda: defaultdict(list))
    seen = set()
    for pos, line in enumerate(lines):
        heading = line.strip()
        if not (heading.endswith("(Vote For 1)") or heading.endswith("( 1)")):
            continue
        contest = contest_key(heading)
        if contest is None:
            continue
        if contest in seen:
            raise ValueError(f"Duplicate {county} contest: {contest}")
        seen.add(contest)
        names = [lines[pos + 1][i:i + 120].strip() for i in range(60, len(lines[pos + 1]), 120)]
        if not names or any(not name for name in names):
            raise ValueError(f"Missing {county} candidate header: {contest}")
        header = cells(lines[pos + 2])
        if header[:2] != ["Precinct", "Registered Voters"] or len(header) != 2 + 4 * len(names) + 1:
            raise ValueError(f"Unexpected {county} column header: {contest}")
        if names != [name for name, _, _ in expected[contest]]:
            raise ValueError(f"{county} candidate names differ from summary: {contest}")
        county_totals = [0] * len(names)
        has_totals_row = False
        for data_line in lines[pos + 3:]:
            if not data_line.strip():
                break
            data = cells(data_line)
            precinct = data[0]
            values = [int(value.replace(",", "")) for value in data[2:]]
            if len(values) != 4 * len(names) + 1:
                raise ValueError(f"{county} candidate value count differs: {contest} {precinct}")
            if values[-1] != sum(values[3:-1:4]):
                raise ValueError(f"{county} contest total differs: {contest} {precinct}")
            if precinct == "Totals:":
                has_totals_row = True
                for i, name in enumerate(names):
                    if values[4 * i + 3] != expected[contest][i][2]:
                        raise ValueError(f"{county} detail and summary totals differ: {contest} {name}")
                continue
            if contest in result[precinct]:
                raise ValueError(f"Duplicate {county} precinct contest: {contest} {precinct}")
            write_in = [0, 0, 0, 0]
            for i, name in enumerate(names):
                election_day, second, third, votes = values[4 * i:4 * i + 4]
                mail, provisional = (third, second) if county == "LUZERNE" else (second, third)
                if votes != election_day + mail + provisional:
                    raise ValueError(f"{county} vote split differs: {contest} {precinct} {name}")
                party = expected[contest][i][1]
                county_totals[i] += votes
                if party in {"DEM", "REP", "LIB", "GRN"}:
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party] if contest[0] == "Governor" else name.title()
                    result[precinct][contest].append(dict(office=contest[0], district=contest[1], party=party,
                        candidate=candidate, votes=votes, election_day=election_day, mail=mail, provisional=provisional))
                else:
                    for j, number in enumerate((election_day, mail, provisional, votes)):
                        write_in[j] += number
            if write_in[3]:
                result[precinct][contest].append(dict(office=contest[0], district=contest[1], party="WRI",
                    candidate="Write-in", votes=write_in[3], election_day=write_in[0], mail=write_in[1], provisional=write_in[2]))
        differences = [(name, county_totals[i], votes) for i, (name, _, votes) in enumerate(expected[contest])
                       if county_totals[i] != votes]
        if not has_totals_row or differences:
            raise ValueError(f"{county} county totals differ: {contest} {differences[:5]}")
    if set(expected) != seen:
        raise ValueError(f"{county} contest list differs from summary")
    governor_precincts = sum(("Governor", "") in contests for contests in result.values())
    if governor_precincts != EXPECTED_PRECINCTS[county]:
        raise ValueError(f"Expected {EXPECTED_PRECINCTS[county]} {county} precincts, found {governor_precincts}")
    return result

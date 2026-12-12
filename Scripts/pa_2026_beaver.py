"""Read Beaver County's official certified Clarity precinct detail export."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from pa_2026_clarity import cells, contest_key


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/beaver_detail.zip"


def read_beaver() -> dict[str, dict[tuple[str, str], list[dict]]]:
    with ZipFile(SOURCE) as archive:
        lines = archive.read("detail.txt").decode("utf-8-sig").splitlines()
    result = defaultdict(lambda: defaultdict(list))
    seen = set()
    for pos, line in enumerate(lines):
        heading = line.strip()
        if not heading.endswith("( 1)"):
            continue
        contest = contest_key(heading)
        if contest is None:
            continue
        if contest in seen:
            raise ValueError(f"Duplicate Beaver contest: {contest}")
        seen.add(contest)
        names = [lines[pos + 1][i:i + 120].strip() for i in range(60, len(lines[pos + 1]), 120)]
        if not names or not all(names):
            raise ValueError(f"Missing Beaver candidate headers: {contest}")
        choices = []
        for name in names:
            if name == "Write-in":
                choices.append(("WRI", "Write-in"))
                continue
            match = re.fullmatch(r"(DEM|REP|LIB|IND) (.+)", name)
            if not match:
                raise ValueError(f"Unknown Beaver candidate party: {contest} {name}")
            choices.append((match[1], match[2]))
        header = cells(lines[pos + 2])
        if header[:2] != ["Precinct", "Registered Voters"] or len(header) != 2 + 4 * len(names) + 1:
            raise ValueError(f"Unexpected Beaver column header: {contest}")
        county_totals = [0] * len(names)
        expected_totals = None
        for data_line in lines[pos + 3:]:
            if not data_line.strip():
                break
            data = cells(data_line)
            precinct = data[0]
            values = [int(value.replace(",", "")) for value in data[2:]]
            if len(values) != 4 * len(names) + 1 or values[-1] != sum(values[3:-1:4]):
                raise ValueError(f"Beaver contest total differs: {contest} {precinct}")
            if precinct == "Totals:":
                expected_totals = [values[4 * i + 3] for i in range(len(names))]
                continue
            if contest in result[precinct]:
                raise ValueError(f"Duplicate Beaver precinct contest: {contest} {precinct}")
            for i, (party, candidate) in enumerate(choices):
                election_day, mail, provisional, votes = values[4 * i:4 * i + 4]
                if votes != election_day + mail + provisional:
                    raise ValueError(f"Beaver vote split differs: {contest} {precinct} {candidate}")
                county_totals[i] += votes
                if party == "WRI" and not votes:
                    continue
                if contest[0] == "Governor":
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party] if party != "WRI" else "Write-in"
                result[precinct][contest].append(dict(office=contest[0], district=contest[1], party=party,
                    candidate=candidate, votes=votes, election_day=election_day, mail=mail, provisional=provisional))
        if expected_totals is None or county_totals != expected_totals:
            raise ValueError(f"Beaver candidate county totals differ: {contest} {county_totals} {expected_totals}")
    if len(result) != 129 or len(seen) != 6:
        raise ValueError(f"Unexpected Beaver precinct or contest count: {len(result)} {len(seen)}")
    governor = {party: sum(row["votes"] for contests in result.values()
                           for row in contests[("Governor", "")] if row["party"] == party)
                for party in ("DEM", "REP", "LIB")}
    if governor != {"DEM": 33979, "REP": 29907, "LIB": 1116}:
        # State county-feed reconciliation is also enforced by the main importer.
        raise ValueError(f"Beaver governor totals differ from certified report: {governor}")
    return result

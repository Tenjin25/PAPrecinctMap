"""Read Cambria County's official 2026 Clarity precinct detail export."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from pa_2026_clarity import cells, contest_key


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"


def read_cambria() -> dict[str, dict[tuple[str, str], list[dict]]]:
    with ZipFile(BASE / "cambria_summary.zip") as archive:
        summary = list(csv.DictReader(io.StringIO(archive.read("summary.csv").decode("utf-8-sig"))))
    with ZipFile(BASE / "cambria_detail.zip") as archive:
        lines = archive.read("detail.txt").decode("utf-8-sig").splitlines()
    expected = defaultdict(list)
    for row in summary:
        contest = contest_key(row["contest name"])
        if contest:
            expected[contest].append((row["choice name"].strip(), row["party name"].strip().upper(),
                                      int(row["total votes"].replace(",", ""))))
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
            raise ValueError(f"Duplicate Cambria contest: {contest}")
        seen.add(contest)
        names = [lines[pos + 1][i:i + 120].strip() for i in range(60, len(lines[pos + 1]), 120)]
        if names != [name for name, _, _ in expected[contest]]:
            raise ValueError(f"Cambria candidate headers differ from official summary: {contest}")
        header = cells(lines[pos + 2])
        if header[:2] != ["Precinct", "Registered Voters"] or len(header) != 2 + 4 * len(names) + 1:
            raise ValueError(f"Unexpected Cambria column header: {contest}")
        county_totals = [0] * len(names)
        reported_totals = None
        for data_line in lines[pos + 3:]:
            if not data_line.strip():
                break
            expected_width = 30 * (2 + 4 * len(names) + 1)
            extra = len(data_line) - expected_width
            if extra < 0:
                raise ValueError(f"Short Cambria detail row: {contest} {data_line[:70]}")
            data = [data_line[:30 + extra].strip(), *cells(data_line[30 + extra:])]
            precinct = data[0]
            values = [int(value.replace(",", "")) for value in data[2:]]
            if len(values) != 4 * len(names) + 1 or values[-1] != sum(values[3:-1:4]):
                raise ValueError(f"Cambria contest total differs: {contest} {precinct}")
            if precinct == "Totals:":
                reported_totals = [values[4 * i + 3] for i in range(len(names))]
                continue
            if contest in result[precinct]:
                raise ValueError(f"Duplicate Cambria precinct contest: {contest} {precinct}")
            for index, (name, party, _) in enumerate(expected[contest]):
                day, mail, provisional, votes = values[4 * index:4 * index + 4]
                if votes != day + mail + provisional:
                    raise ValueError(f"Cambria vote methods differ: {contest} {precinct} {name}")
                county_totals[index] += votes
                if party not in {"DEM", "REP", "LIB", "NON"}:
                    raise ValueError(f"Unexpected Cambria party: {contest} {party}")
                if party == "NON":
                    party, candidate = "WRI", "Write-in"
                    if not votes:
                        continue
                elif contest[0] == "Governor":
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                else:
                    if not name.upper().startswith(f"{party} "):
                        raise ValueError(f"Cambria candidate lacks party prefix: {contest} {name}")
                    candidate = name[len(party) + 1:].title()
                result[precinct][contest].append({"office": contest[0], "district": contest[1],
                    "party": party, "candidate": candidate, "votes": votes,
                    "election_day": day, "mail": mail, "provisional": provisional})
        if reported_totals != county_totals or county_totals != [votes for _, _, votes in expected[contest]]:
            raise ValueError(f"Cambria detail and official county summary differ: {contest}")
    if seen != set(expected) or len(result) != 125:
        raise ValueError(f"Unexpected Cambria contests or precincts: {seen} {len(result)}")
    governor = {party: sum(row["votes"] for contests in result.values()
                           for row in contests[("Governor", "")] if row["party"] == party)
                for party in ("DEM", "REP", "LIB")}
    if governor != {"DEM": 20582, "REP": 27082, "LIB": 806}:
        raise ValueError(f"Cambria governor totals differ from certified state totals: {governor}")
    return result

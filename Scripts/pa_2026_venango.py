"""Read Venango County's official 2026 general election precinct report."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/venango.pdf"
PARTIES = {
    ("Governor", ""): {
        "JOSH SHAPIRO": ("DEM", "Josh Shapiro"),
        "STACY GARRITY": ("REP", "Stacy Garrity"),
        "KEN KRAWCHUK": ("LIB", "Ken Krawchuk"),
    },
    ("U.S. House", "15"): {
        "RAY BILGER": ("DEM", "Ray Bilger"),
        "GLENN GT THOMPSON": ("REP", "Glenn GT Thompson"),
    },
    ("U.S. House", "16"): {
        "JUSTIN WAGNER": ("DEM", "Justin Wagner"),
        "MIKE KELLY": ("REP", "Mike Kelly"),
    },
    ("State House", "64"): {
        "AMANDA SHAFFER": ("DEM", "Amanda Shaffer"),
        "R LEE JAMES": ("REP", "R Lee James"),
    },
}
VOTE_ROW = re.compile(r"^(.+?) ([\d,]+) [\d.]+% ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
TOTAL_ROW = re.compile(r"^Total Votes Cast ([\d,]+) [\d.]+% ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def contest_key(lines: list[str]) -> tuple[str, str] | None:
    if "Governor" in lines:
        return "Governor", ""
    for line in lines:
        match = re.fullmatch(r"Representative in Congress (\d+)(?:st|nd|rd|th) Congressional District", line)
        if match:
            return "U.S. House", match[1]
    if "Representative in the General Assembly" in lines:
        return "State House", "64"
    return None


def read_venango() -> dict[str, dict[tuple[str, str], list[dict]]]:
    rows = defaultdict(lambda: defaultdict(dict))
    totals = {}
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 176:
            raise ValueError(f"Unexpected Venango report length: {len(pdf.pages)}")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if len(lines) < 8 or "OFFICIAL RESULTS" not in lines[0] or "November 3, 2026" not in lines[2]:
                raise ValueError(f"Venango page lacks official general-election label: {page.page_number}")
            precinct = lines[3].strip()
            contest = None
            for line in lines[4:]:
                heading = contest_key([line])
                if heading:
                    contest = heading
                    continue
                if contest is None:
                    continue
                total_match = TOTAL_ROW.fullmatch(line)
                if total_match:
                    values = [int(x.replace(",", "")) for x in total_match.groups()]
                    if values[0] != sum(values[1:]) or values[-1] != 0:
                        raise ValueError(f"Venango contest vote methods differ: {precinct} {contest}")
                    if (precinct, contest) in totals:
                        raise ValueError(f"Duplicate Venango contest total: {precinct} {contest}")
                    totals[precinct, contest] = values[0]
                    continue
                match = VOTE_ROW.fullmatch(line)
                if not match:
                    continue
                label, *number_text = match.groups()
                if label == "Write-In Totals":
                    party, candidate = "WRI", "Write-in"
                elif label in PARTIES[contest]:
                    party, candidate = PARTIES[contest][label]
                else:
                    continue  # Named write-ins and statistics are not separate candidates.
                values = [int(x.replace(",", "")) for x in number_text]
                if values[0] != sum(values[1:]) or values[-1] != 0:
                    raise ValueError(f"Venango candidate vote methods differ: {precinct} {contest} {label}")
                record = dict(
                    office=contest[0], district=contest[1], party=party, candidate=candidate,
                    votes=values[0], election_day=values[1], mail=values[2], provisional=values[3],
                )
                if party in rows[precinct][contest]:
                    if party == "WRI" and rows[precinct][contest][party] == record:
                        continue  # The source repeats one zero write-in total.
                    raise ValueError(f"Duplicate Venango candidate: {precinct} {contest} {party}")
                rows[precinct][contest][party] = record
    result = defaultdict(dict)
    if len(rows) != 44:
        raise ValueError(f"Expected 44 Venango precincts, found {len(rows)}")
    for precinct, contests in rows.items():
        required = {("Governor", ""), ("State House", "64")}
        if not required.issubset(contests) or not ({("U.S. House", "15"), ("U.S. House", "16")} & set(contests)) or len(contests) not in {3, 4}:
            raise ValueError(f"Unexpected Venango contests: {precinct} {set(contests)}")
        for contest, by_party in contests.items():
            expected = {party for party, _ in PARTIES[contest].values()}
            if not expected.issubset(by_party) or (precinct, contest) not in totals:
                raise ValueError(f"Missing Venango candidates or total: {precinct} {contest}")
            if sum(row["votes"] for row in by_party.values()) != totals[precinct, contest]:
                raise ValueError(f"Venango contest total differs: {precinct} {contest}")
            result[precinct][contest] = list(by_party.values())
    governor = {party: sum(contests[("Governor", "")][i]["votes"]
                           for contests in result.values()
                           for i in range(len(contests[("Governor", "")]))
                           if contests[("Governor", "")][i]["party"] == party)
                for party in ("DEM", "REP", "LIB")}
    if governor != {"DEM": 6941, "REP": 10895, "LIB": 311}:
        raise ValueError(f"Venango governor total differs from certified county feed: {governor}")
    return result

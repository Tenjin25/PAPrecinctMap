"""Read Crawford County's official Clarity precinct detail export."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/crawford_detail.zip"
CONTESTS = {
    "GOVERNOR and LIEUTENANT GOVERNOR": ("Governor", "", 3),
    "REPRESENTATIVE IN GONGRESS, 16TH CONGRESSSIONAL DISTRICT": ("U.S. House", "16", 2),
    "SENATOR IN THE GENERAL ASSEMBLY, 50TH SENATORIAL DISTRICT": ("State Senate", "50", 2),
    "REPRESENTATIVE IN THE GENERAL ASSEMBLY, 6TH LEGISLATIVE DISTRICT": ("State House", "6", 2),
    "REPRESENTATIVE IN THE GENERAL ASSEMBLY, 64TH LEGISLATIVE DISTRICT": ("State House", "64", 2),
    "REPRESENTATIVE IN THE GENERAL ASSEMBLY, 65TH LEGISLATIVE DISTRICT": ("State House", "65", 2),
}


def cells(line: str) -> list[str]:
    if len(line) % 30:
        raise ValueError(f"Crawford row width is not divisible by 30: {len(line)}")
    return [line[i:i + 30].strip() for i in range(0, len(line), 30)]


def read_crawford() -> dict[str, dict[tuple[str, str], list[dict]]]:
    with ZipFile(SOURCE) as archive:
        lines = archive.read("detail.txt").decode("utf-8-sig").splitlines()
    result = defaultdict(lambda: defaultdict(list))
    headings = [(i, line.strip().removesuffix(" ( 1)")) for i, line in enumerate(lines)
                if line.strip().endswith("( 1)")]
    if [heading for _, heading in headings] != list(CONTESTS):
        raise ValueError("Crawford contest list differs from the verified official export")
    for pos, heading in headings:
        office, district, major_count = CONTESTS[heading]
        names = [lines[pos + 1][i:i + 120].strip() for i in range(60, len(lines[pos + 1]), 120)]
        if not all(names) or len(names) < major_count:
            raise ValueError(f"Missing Crawford candidate names: {heading}")
        header = cells(lines[pos + 2])
        if header[:2] != ["Precinct", "Registered Voters"] or header[-1] != "Total":
            raise ValueError(f"Unexpected Crawford column header: {heading}")
        if len(header) != 2 + 4 * len(names) + 1:
            raise ValueError(f"Crawford candidate column count differs: {heading}")
        expected = {}
        for line in lines[pos + 3:]:
            if not line.strip():
                break
            data = cells(line)
            precinct = data[0]
            if precinct == "Totals:":
                expected = {names[i]: int(data[2 + 4 * i + 3].replace(",", ""))
                            for i in range(len(names))}
                continue
            values = [int(value.replace(",", "")) for value in data[2:]]
            if len(values) != 4 * len(names) + 1:
                raise ValueError(f"Crawford value count differs: {heading} {precinct}")
            if values[-1] != sum(values[3:-1:4]):
                raise ValueError(f"Crawford contest total differs: {heading} {precinct}")
            for i, name in enumerate(names):
                election_day, mail, provisional, votes = values[4 * i:4 * i + 4]
                if votes != election_day + mail + provisional:
                    raise ValueError(f"Crawford vote split differs: {heading} {precinct} {name}")
                if i < major_count:
                    party = ("DEM", "REP", "LIB")[i]
                    candidate = ("Josh Shapiro", "Stacy Garrity", "Ken Krawchuk")[i] if office == "Governor" else name.title()
                    result[precinct][(office, district)].append(dict(
                        office=office, district=district, party=party, candidate=candidate,
                        votes=votes, election_day=election_day, mail=mail, provisional=provisional))
            write_ins = [sum(values[4 * i + j] for i in range(major_count, len(names))) for j in range(4)]
            if write_ins[3]:
                result[precinct][(office, district)].append(dict(
                    office=office, district=district, party="WRI", candidate="Write-in",
                    votes=write_ins[3], election_day=write_ins[0], mail=write_ins[1],
                    provisional=write_ins[2]))
        if not expected:
            raise ValueError(f"Missing Crawford county totals: {heading}")
        for i in range(major_count):
            party = ("DEM", "REP", "LIB")[i]
            actual = sum(row["votes"] for contests in result.values()
                         for row in contests[(office, district)] if row["party"] == party)
            if actual != expected[names[i]]:
                raise ValueError(f"Crawford county total differs: {heading} {party}: {actual} vs {expected[names[i]]}")
        actual_wri = sum(row["votes"] for contests in result.values()
                         for row in contests[(office, district)] if row["party"] == "WRI")
        if actual_wri != sum(expected[name] for name in names[major_count:]):
            raise ValueError(f"Crawford write-in county total differs: {heading}")
    if len(result) != 61:
        raise ValueError(f"Expected 61 Crawford precincts, found {len(result)}")
    governor = {party: sum(row["votes"] for contests in result.values()
                           for row in contests[("Governor", "")] if row["party"] == party)
                for party in ("DEM", "REP", "LIB")}
    if governor != {"DEM": 11374, "REP": 17186, "LIB": 476}:
        raise ValueError(f"Crawford governor totals differ from official portal: {governor}")
    return result

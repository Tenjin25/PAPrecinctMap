"""Read Jefferson County's official 2026 general statement of votes cast."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

import pdfplumber
from pypdf import PdfReader


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
PRECINCT = BASE / "Jefferson_2026_Official_Precinct.pdf"
SUMMARY = BASE / "Jefferson_2026_Official_Summary.pdf"
HASHES = {
    PRECINCT: "da90b63f6a630a7b307453b1c1caf9b57ff962635773b341a38b3a3610adc9da",
    SUMMARY: "ce84b1cae997d3464937949ed3c78c806f4bd3e67332af7b09d006aaef96bb85",
}
GROUPS = {
    ("Governor", ""): (7, 28, 3, {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}),
    ("U.S. House", "15"): (28, 63, 5, {"DEM": "Ray Bilger", "REP": "Glenn GT Thompson"}),
    ("State House", "66"): (63, 91, 4, {"DEM": "Lisa Gourley", "REP": "Brian Smith"}),
    ("State House", "75"): (91, 93, 2, {"DEM": "Kim Kohlhepp", "REP": "Mike Armanini"}),
}


def table_rows(table: list[list[str | None]], columns: dict[str, int]) -> dict[str, dict[str, dict]]:
    result = {}
    current = None
    split = {}
    for index, row in enumerate(table[1:], 1):
        label = (row[0] or "").strip()
        if label not in {"Election Day", "Mail-In", "Provisional", "Total"}:
            if (index + 1 < len(table) and (table[index + 1][0] or "").strip() == "Election Day"
                    and label not in {"Jefferson County", "Cumulative"}):
                current = label
                split = {}
            else:
                current = None
            continue
        if current is None:
            continue
        if label == "Total":
            if current in result:
                raise ValueError(f"Duplicate Jefferson precinct on page: {current}")
            result[current] = {}
            for party, col in columns.items():
                raw = row[col]
                if not raw or not raw.replace(",", "").isdigit():
                    raise ValueError(f"Missing Jefferson total: {current} {party} {raw}")
                parts = [split.get(kind, {}).get(party, "") for kind in ("Election Day", "Mail-In", "Provisional")]
                votes = int(raw.replace(",", ""))
                if all(isinstance(value, int) for value in parts) and sum(parts) != votes:
                    raise ValueError(f"Jefferson vote split differs: {current} {party}")
                if any(value == "" for value in parts):
                    parts = ["", "", ""]
                result[current][party] = dict(votes=votes, election_day=parts[0], mail=parts[1], provisional=parts[2])
            current = None
        else:
            split[label] = {}
            for party, col in columns.items():
                raw = row[col]
                split[label][party] = int(raw.replace(",", "")) if raw and raw.replace(",", "").isdigit() else ""
    return result


def read_jefferson() -> dict[str, dict[tuple[str, str], list[dict]]]:
    for path, expected_hash in HASHES.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"Jefferson official PDF changed: {path.name}")
    summary = "\n".join(page.extract_text() or "" for page in PdfReader(SUMMARY).pages)
    if "Official Results" not in summary or "November 03, 2026" not in summary:
        raise ValueError("Unexpected Jefferson official summary")
    result = defaultdict(dict)
    with pdfplumber.open(PRECINCT) as pdf:
        if len(pdf.pages) != 93:
            raise ValueError("Unexpected Jefferson precinct report page count")
        for contest, (start, stop, step, candidates) in GROUPS.items():
            for page_number in range(start, stop, step):
                page = pdf.pages[page_number]
                page_text = page.extract_text() or ""
                if f"Page: {page_number + 1} of 93" not in page_text:
                    raise ValueError(f"Unexpected Jefferson report page: {page_number + 1}")
                first = table_rows(page.extract_tables()[-1], {"DEM": 1, "REP": 3, **({"TOTAL": 5} if contest[0] != "Governor" else {})})
                if contest[0] == "Governor":
                    second = table_rows(pdf.pages[page_number + 1].extract_tables()[-1], {"LIB": 1, "TOTAL": 3})
                    if set(first) != set(second):
                        raise ValueError(f"Jefferson governor page pair differs: {page_number + 1}")
                    for precinct, values in second.items():
                        first[precinct].update(values)
                for precinct, values in first.items():
                    if contest in result[precinct]:
                        raise ValueError(f"Duplicate Jefferson contest: {precinct} {contest}")
                    total = values.pop("TOTAL")["votes"]
                    write_in = total - sum(values[party]["votes"] for party in candidates)
                    if write_in < 0:
                        raise ValueError(f"Jefferson contest total below candidates: {precinct} {contest}")
                    rows = [dict(office=contest[0], district=contest[1], party=party, candidate=name, **values[party])
                            for party, name in candidates.items()]
                    if contest[0] != "Governor":
                        rows.append(dict(office=contest[0], district=contest[1], party="WRI", candidate="Write-in",
                                         votes=write_in, election_day="", mail="", provisional=""))
                    result[precinct][contest] = rows
    if len(result) != 38 or sum(("Governor", "") in contests for contests in result.values()) != 38:
        raise ValueError(f"Expected 38 Jefferson governor precincts, found {len(result)}")
    expected = {"DEM": 4722, "REP": 10073, "LIB": 287}
    observed = {party: sum(row["votes"] for contests in result.values() for row in contests[("Governor", "")]
                           if row["party"] == party) for party in expected}
    if observed != expected:
        raise ValueError(f"Jefferson governor totals differ: {observed}")
    district_expected = {
        ("U.S. House", "15"): {"DEM": 3782, "REP": 11322, "WRI": 29},
        ("State House", "66"): {"DEM": 3792, "REP": 11293, "WRI": 15},
        ("State House", "75"): {"DEM": 4, "REP": 9, "WRI": 0},
    }
    for contest, parties in district_expected.items():
        observed = {party: sum(row["votes"] for contests in result.values()
                               for row in contests.get(contest, []) if row["party"] == party)
                    for party in parties}
        if observed != parties:
            raise ValueError(f"Jefferson {contest} totals differ: {observed}")
    if len([1 for contests in result.values() if ("State House", "75") in contests]) != 1:
        raise ValueError("Jefferson 75th District precinct coverage changed")
    return dict(result)

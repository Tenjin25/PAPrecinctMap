"""Read Erie County's official 2026 precinct workbook."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import openpyxl


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/erie.xlsx"
CONTESTS = {
    "2": (("Governor", ""), (("JOSH SHAPIRO", "DEM"), ("STACY GARRITY", "REP"), ("KEN KRAWCHUK", "LIB"))),
    "3": (("U.S. House", "16"), (("JUSTIN WAGNER", "DEM"), ("MIKE KELLY", "REP"))),
    "4": (("State House", "1"), (("PATRICK J HARKINS", "DEM"),)),
    "5": (("State House", "2"), (("BOB MERSKI", "DEM"),)),  # County summary labels him DEM/REP.
    "6": (("State House", "3"), (("RYAN A BIZZARRO", "DEM"), ("DONNA REESE", "REP"))),
    "7": (("State House", "4"), (("KATHRYN DIVITTORIO", "DEM"), ("JAKE BANTA", "REP"))),
    "8": (("State House", "6"), (("MICHAEL WALKER", "DEM"), ("BRAD ROAE", "REP"))),
}


def read_erie() -> dict[str, dict[tuple[str, str], list[dict]]]:
    workbook = openpyxl.load_workbook(SOURCE, read_only=True, data_only=True)
    result = defaultdict(dict)
    try:
        if set(CONTESTS) - set(workbook.sheetnames):
            raise ValueError("Missing Erie contest sheets")
        for sheet_name, (contest, ballot_names) in CONTESTS.items():
            sheet = workbook[sheet_name]
            rows = iter(sheet.values)
            title, candidates, header = (next(rows) for _ in range(3))
            if not title[0] or header[:6] != ("Precinct", "Registered Voters", "Election Day", "Mail-in", "Provisional", "Total Votes"):
                raise ValueError(f"Unexpected Erie sheet header: {sheet_name}")
            expected_names = tuple(name for name, _ in ballot_names) + ("Write-in",)
            actual_names = tuple(candidates[2 + 4 * i] for i in range(len(expected_names)))
            if actual_names != expected_names:
                raise ValueError(f"Unexpected Erie candidates: {sheet_name} {actual_names}")
            count = 0
            for row in rows:
                precinct = row[0]
                if precinct == "Total:":
                    break
                if not isinstance(precinct, str) or not precinct.strip() or contest in result[precinct]:
                    raise ValueError(f"Unexpected Erie precinct: {sheet_name} {precinct}")
                items = []
                for i, (candidate, party) in enumerate((*ballot_names, ("Write-in", "WRI"))):
                    values = [int(row[2 + 4 * i + j] or 0) for j in range(4)]
                    if values[3] != sum(values[:3]):
                        raise ValueError(f"Erie vote split mismatch: {sheet_name} {precinct} {candidate}")
                    items.append(dict(party=party, candidate="Write-in" if party == "WRI" else candidate.title(),
                                      votes=values[3], election_day=values[0], mail=values[1], provisional=values[2]))
                result[precinct][contest] = items
                count += 1
            if sheet_name == "2" and count != 149:
                raise ValueError(f"Expected 149 Erie governor precincts, found {count}")
        return result
    finally:
        workbook.close()

"""Read Lehigh County's official precinct CSV export."""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/lehigh.csv"


def contest_key(label: str) -> tuple[str, str] | None:
    upper = label.upper()
    if upper == "GOVERNOR AND LIEUTENANT GOVERNOR":
        return "Governor", ""
    match = re.search(r"\b(\d+)(?:ST|ND|RD|TH)\b", upper)
    if not match:
        return None
    if upper.startswith("REPRESENTATIVE IN CONGRESS"):
        return "U.S. House", match[1]
    if upper.startswith("SENATOR IN THE GENERAL ASSEMBLY"):
        return "State Senate", match[1]
    if upper.startswith("REPRESENTATIVE IN THE GENERAL ASSEMBLY"):
        return "State House", match[1]
    return None


def read_lehigh() -> dict[str, dict[tuple[str, str], list[dict]]]:
    result = defaultdict(lambda: defaultdict(list))
    with SOURCE.open(encoding="utf-8-sig", newline="") as handle:
        if handle.readline().strip() != "Official Election Results" or handle.readline().strip() != "LEHIGH":
            raise ValueError("Lehigh export is not marked official")
        for source in csv.DictReader(handle):
            contest = contest_key(source["Contest Name"])
            if not contest:
                continue
            label = source["Candidate Name"]
            if label == "Write-in":
                party, candidate = "WRI", "Write-in"
            else:
                match = re.fullmatch(r"(DEM|REP|LIB) (.+)", label)
                if not match:
                    raise ValueError(f"Unknown Lehigh candidate: {label}")
                party, candidate = match.groups()
                if contest == ("Governor", ""):
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
            precinct = source["Precinct"].strip()
            votes = int(source["Votes"].replace(",", ""))
            if any(r["party"] == party and r["candidate"] == candidate for r in result[precinct][contest]):
                raise ValueError(f"Duplicate Lehigh precinct result: {precinct} {contest} {candidate}")
            result[precinct][contest].append(dict(office=contest[0], district=contest[1], party=party,
                candidate=candidate, votes=votes, election_day="", mail="", provisional=""))
    if len(result) != 158:
        raise ValueError(f"Expected 158 Lehigh precincts, found {len(result)}")
    totals = {party: sum(r["votes"] for contests in result.values() for r in contests[("Governor", "")]
                         if r["party"] == party) for party in ("DEM", "REP", "LIB")}
    if totals != {"DEM": 88485, "REP": 47762, "LIB": 1912}:
        raise ValueError(f"Lehigh totals differ from the official county summary: {totals}")
    return result

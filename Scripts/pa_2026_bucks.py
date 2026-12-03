"""Read Bucks County's certified statement of votes cast by precinct."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/bucks.pdf"
VOTE_ROW = re.compile(r"^(.+?) ([\d,]+) ([\d.]+)% ([\d,]+) ([\d,]+) ([\d,]+)$")
HOUSE = re.compile(r"^REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) \(Vote for 1\)$")
SENATE = re.compile(r"^SENATOR IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) \(Vote for 1\)$")


def heading(line: str) -> tuple[str, str] | None:
    if line == "GOVERNOR AND LIEUTENANT GOVERNOR (Vote for 1)":
        return "Governor", ""
    if line == "REPRESENTATIVE IN CONGRESS (Vote for 1)":
        return "U.S. House", "1"
    match = SENATE.fullmatch(line)
    if match:
        return "State Senate", match[1]
    match = HOUSE.fullmatch(line)
    if match:
        return "State House", match[1]
    return None


def read_bucks() -> dict[str, dict[tuple[str, str], list[dict]]]:
    result = defaultdict(lambda: defaultdict(list))
    seen = set()
    precinct = None
    current = None
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 205:
            raise ValueError("Unexpected Bucks page count")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if len(lines) < 7 or "Gen Elec 11/26 Final" not in lines[1] or "304 precincts reported out of 304 total" not in lines:
                raise ValueError(f"Unexpected Bucks header: page {page.page_number}")
            for line in lines[7:]:
                if line == "All Precincts":
                    precinct = None
                    current = None
                    continue
                if line.startswith("Precinct "):
                    precinct = line.removeprefix("Precinct ").strip()
                    current = None
                    continue
                if not precinct:
                    continue
                contest = heading(line)
                if contest:
                    current = contest
                    continue
                if not current:
                    continue
                match = VOTE_ROW.fullmatch(line)
                if not match or match[1] == "Total":
                    continue
                candidate = match[1]
                values = [int(value.replace(",", "")) for value in (match[2], match[4], match[5], match[6])]
                if values[0] != sum(values[1:]):
                    raise ValueError(f"Bucks vote split mismatch: {precinct} {current} {candidate}")
                key = (precinct, *current, candidate)
                if key in seen:
                    raise ValueError(f"Duplicate Bucks candidate row: {key}")
                seen.add(key)
                result[precinct][current].append(dict(candidate=candidate, votes=values[0],
                    election_day=values[1], mail=values[2], provisional=values[3]))
    if len(result) != 304 or any(("Governor", "") not in contests for contests in result.values()):
        raise ValueError(f"Unexpected Bucks precinct coverage: {len(result)}")
    return result

"""Read Lancaster County's official 2026 precinct results table."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path

from pypdf import PdfReader


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/lancaster_official_precinct.pdf"
SHA256 = "73f61eb79e435f426274310e8bd3973f7feca4bac4d6f08d46ed724ee5a1d721"
OFFICES = {
    "GOVERNOR AND LIEUTENANT GOVERNOR": ("Governor", ""),
}
CONGRESS = re.compile(r"REPRESENTATIVE IN CONGRESS (\d+)(?:ST|ND|RD|TH) DISTRICT")
SENATE = re.compile(r"SENATOR IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) DISTRICT")
HOUSE = re.compile(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) DISTRICT")
ROW = re.compile(r"^(\S+) (.+)$")


def read_lancaster() -> dict[str, dict[tuple[str, str], list[dict]]]:
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Lancaster official source PDF changed")
    pdf = PdfReader(SOURCE)
    if len(pdf.pages) != 59:
        raise ValueError("Unexpected Lancaster report page count")
    result = defaultdict(dict)
    counts = defaultdict(int)
    observed = defaultdict(int)
    for page_number, page in enumerate(pdf.pages, 1):
        lines = page.extract_text().splitlines()
        if lines[0].split(" Last Updated:")[0].split()[-1] != str(page_number) or lines[1:5] != ["Lancaster County ", "2026 General Election ", "November 03, 2026", "Detailed Results by Contest "]:
            raise ValueError(f"Unexpected Lancaster page header: {page_number}")
        heading = lines[5].strip()
        if heading == "COUNTYWIDE REFERENDUM":
            continue
        if heading in OFFICES:
            office, district = OFFICES[heading]
        elif match := CONGRESS.fullmatch(heading):
            office, district = "U.S. House", match[1]
        elif match := SENATE.fullmatch(heading):
            office, district = "State Senate", match[1]
        elif match := HOUSE.fullmatch(heading):
            office, district = "State House", match[1]
        else:
            raise ValueError(f"Unexpected Lancaster contest: {heading}")
        header_end = next(i for i, line in enumerate(lines) if "Total Registered Voters Total Votes Cast" in line)
        candidate_lines = lines[7:header_end + 1]
        candidates = []
        for i, line in enumerate(candidate_lines):
            if line in {"DEM", "REP", "LIB", "INT"} or line.startswith(("DEM ", "REP ", "LIB ", "INT ")):
                party = line.split()[0]
                if not i:
                    raise ValueError(f"Missing Lancaster candidate name: {heading}")
                candidates.append((party, candidate_lines[i - 1].strip()))
        if not candidates:
            raise ValueError(f"Missing Lancaster candidates: {heading}")
        for line in lines[header_end + 1:]:
            if line.startswith("Contest Total"):
                totals = [int(x.replace(",", "")) for x in line.removeprefix("Contest Total ").split()]
                if len(totals) != len(candidates) + 6:
                    raise ValueError(f"Unexpected Lancaster contest total: {heading}")
                for (party, _), votes in zip(candidates, totals):
                    counts[(office, district, party)] += votes
                continue
            match = ROW.fullmatch(line)
            if not match:
                raise ValueError(f"Unexpected Lancaster row: {line}")
            code, remainder = match.groups()
            parts = remainder.split()
            name = " ".join(parts[:-(len(candidates) + 6)])
            values = [int(x.replace(",", "")) for x in parts[-(len(candidates) + 6):]]
            if len(values) != len(candidates) + 6 or sum(values[:-2]) != values[-1]:
                raise ValueError(f"Lancaster row totals differ: {line}; candidates={candidates}; values={values}")
            precinct = f"{code} {name}"
            contest = (office, district)
            if contest in result[precinct]:
                raise ValueError(f"Duplicate Lancaster contest: {precinct} {contest}")
            result[precinct][contest] = [dict(office=office, district=district, party=party,
                                             candidate={"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party] if office == "Governor" else name,
                                             votes=values[i], election_day="", mail="", provisional="")
                                         for i, (party, name) in enumerate(candidates)]
            for i, (party, _) in enumerate(candidates):
                observed[(office, district, party)] += values[i]
            result[precinct][contest].append(dict(office=office, district=district, party="WRI", candidate="Write-in", votes=values[len(candidates)] + values[len(candidates) + 1], election_day="", mail="", provisional=""))
    if counts != observed or len(result) != 241 or counts[("Governor", "", "DEM")] != 111637 or counts[("Governor", "", "REP")] != 101640 or counts[("Governor", "", "LIB")] != 2979:
        raise ValueError("Lancaster governor controls differ")
    return dict(result)

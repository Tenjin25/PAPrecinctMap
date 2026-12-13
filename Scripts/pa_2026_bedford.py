"""Read Bedford County's certified 2026 statement of votes cast."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/bedford.pdf"
CANDIDATES = {
    ("Governor", ""): {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"},
    ("U.S. House", "13"): {"DEM": "Beth Farnham", "REP": "John Joyce"},
    ("State Senate", "32"): {"DEM": "Cecil Jacob", "REP": "Pat Stefano"},
    ("State House", "78"): {"REP": "Jesse Topper"},
}
# Pages are numbered from zero. The House race spans 56 pages because the
# report lists each qualified write-in separately; its contest total is on 19/47.
PAGES = {
    ("Governor", ""): (2, 3, 4, 5),
    ("U.S. House", "13"): (6, 10),
    ("State Senate", "32"): (14, 16),
    ("State House", "78"): (18, 46),
}
EXPECTED_GOVERNOR = {"DEM": 4570, "REP": 14075, "LIB": 266}


def read_bedford() -> dict[str, dict[tuple[str, str], list[dict]]]:
    values = defaultdict(lambda: defaultdict(dict))
    contest_totals = defaultdict(lambda: defaultdict(dict))
    county_totals = defaultdict(dict)
    precinct_names = {}
    with pdfplumber.open(SOURCE) as pdf:
        cover = pdf.pages[0].extract_text() or ""
        if len(pdf.pages) != 74 or "Statement of Votes Cast" not in cover or "November 03, 2026" not in cover:
            raise ValueError("Unexpected Bedford certified statement of votes")
        for contest, page_numbers in PAGES.items():
            for page_number in page_numbers:
                tables = pdf.pages[page_number].extract_tables()
                table = tables[-1]
                header = table[0]
                columns = {}
                total_column = None
                for index, label in enumerate(header):
                    if not label:
                        continue
                    reversed_label = " ".join(label[::-1].split()).upper()
                    party = next((party for party in CANDIDATES[contest] if f"({party})" in reversed_label), None)
                    if party:
                        candidate = CANDIDATES[contest][party]
                        if not all(token in reversed_label for token in candidate.upper().split() if len(token) > 2):
                            raise ValueError(f"Bedford candidate header changed: {contest} {label}")
                        columns[index] = party
                    elif "TOTAL VOTES" in reversed_label:
                        total_column = index
                if not columns:
                    raise ValueError(f"No Bedford candidates on page {page_number + 1}")
                for row in table[1:]:
                    if not row or not row[0]:
                        continue
                    raw_name = " ".join(row[0].split())
                    is_county_total = raw_name == "Bedford County - Total"
                    match = re.fullmatch(r"(\d{4}) (.+)", raw_name)
                    if not match and not is_county_total:
                        continue
                    if match:
                        code, name = match.groups()
                        if code in precinct_names and precinct_names[code] != name:
                            raise ValueError(f"Bedford precinct name changed: {code}")
                        precinct_names[code] = name
                    target = county_totals[contest] if is_county_total else values[code][contest]
                    for index, party in columns.items():
                        raw = row[index]
                        if not raw or not re.fullmatch(r"[\d,]+", raw):
                            raise ValueError(f"Missing Bedford vote: {contest} {raw_name} {party}")
                        vote = int(raw.replace(",", ""))
                        if party in target:
                            raise ValueError(f"Duplicate Bedford vote: {contest} {raw_name} {party}")
                        target[party] = vote
                    if total_column is not None:
                        raw = row[total_column]
                        if not raw or not re.fullmatch(r"[\d,]+", raw):
                            raise ValueError(f"Missing Bedford contest total: {contest} {raw_name}")
                        total = int(raw.replace(",", ""))
                        totals_target = county_totals[contest] if is_county_total else contest_totals[contest][code]
                        if "TOTAL" in totals_target:
                            raise ValueError(f"Duplicate Bedford contest total: {contest} {raw_name}")
                        totals_target["TOTAL"] = total
    if len(precinct_names) != 40:
        raise ValueError(f"Expected 40 Bedford precincts; found {len(precinct_names)}")
    if {party: county_totals[("Governor", "")][party] for party in EXPECTED_GOVERNOR} != EXPECTED_GOVERNOR:
        raise ValueError("Bedford governor totals differ from state results")
    result = defaultdict(dict)
    for contest in CANDIDATES:
        county_sum = defaultdict(int)
        for code, name in precinct_names.items():
            votes = values[code][contest]
            if set(votes) != set(CANDIDATES[contest]):
                raise ValueError(f"Missing Bedford candidate: {contest} {name}")
            rows = []
            for party, candidate in CANDIDATES[contest].items():
                count = votes[party]
                county_sum[party] += count
                rows.append({"office": contest[0], "district": contest[1], "party": party,
                             "candidate": candidate, "votes": count,
                             "election_day": "", "mail": "", "provisional": ""})
            total = contest_totals[contest][code]["TOTAL"]
            write_in = total - sum(votes.values())
            if write_in < 0:
                raise ValueError(f"Bedford contest total below candidates: {contest} {name}")
            if contest[0] != "Governor":
                county_sum["WRI"] += write_in
                rows.append({"office": contest[0], "district": contest[1], "party": "WRI",
                             "candidate": "Write-in", "votes": write_in,
                             "election_day": "", "mail": "", "provisional": ""})
            result[name][contest] = rows
        for party in CANDIDATES[contest]:
            if county_sum[party] != county_totals[contest][party]:
                raise ValueError(f"Bedford county candidate sum differs: {contest} {party}")
        expected_total = county_totals[contest]["TOTAL"]
        if sum(contest_totals[contest][code]["TOTAL"] for code in precinct_names) != expected_total:
            raise ValueError(f"Bedford county contest sum differs: {contest}")
        if contest[0] != "Governor" and sum(county_sum.values()) != expected_total:
            raise ValueError(f"Bedford county write-in sum differs: {contest}")
    return result

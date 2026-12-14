"""Read Elk County's official 2026 general election precinct report."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/elk.pdf"
SUMMARY = SOURCE.with_name("elk_summary.pdf")
CANDIDATES = {
    ("Governor", ""): {
        "DEM JOSH SHAPIRO/AUSTIN DAVIS": ("DEM", "Josh Shapiro"),
        "REP STACY GARRITY/JASON RICHEY": ("REP", "Stacy Garrity"),
        "LIB KEN KRAWCHUK/JOHN THOMAS": ("LIB", "Ken Krawchuk"),
    },
    ("U.S. House", "15"): {
        "DEM RAY BILGER": ("DEM", "Ray Bilger"),
        "REP GLENN GT THOMPSON": ("REP", "Glenn GT Thompson"),
    },
    ("State House", "75"): {
        "DEM KIM KOHLHEPP": ("DEM", "Kim Kohlhepp"),
        "REP MIKE ARMANINI": ("REP", "Mike Armanini"),
    },
}
HEADINGS = {"GOVERNOR and LIEUTENANT GOVERNOR": ("Governor", ""),
            "REP CONGRESS 15TH DISTRICT": ("U.S. House", "15"),
            "REP GEN ASSEMBLY 75TH DISTRICT": ("State House", "75")}
ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")


def counts(match: re.Match) -> tuple[int, int, int, int]:
    return tuple(int(value.replace(",", "")) for value in match.groups()[1:])


def read_elk() -> dict[str, dict[tuple[str, str], list[dict]]]:
    result = defaultdict(dict)
    county_votes = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 116:
            raise ValueError(f"Unexpected Elk report length: {len(pdf.pages)}")
        for index, page in enumerate(pdf.pages):
            lines = (page.extract_text() or "").splitlines()
            if (len(lines) < 10 or "OFFICIAL RESULTS" not in lines[0]
                    or lines[1] != "General 2026" or not lines[2].startswith("November 3, 2026 Elk")):
                raise ValueError(f"Elk page lacks official general-election label: {page.page_number}")
            precinct = lines[3]
            contest = ("Governor", "") if index % 4 in (0, 1) else ("U.S. House", "15") if index % 4 == 2 else ("State House", "75")
            if HEADINGS.get(next((line for line in lines if line in HEADINGS), None)) != contest:
                raise ValueError(f"Unexpected Elk contest page: {page.page_number}")
            if index % 4 == 1:
                continue  # Governor overvote/undervote continuation page.
            if contest in result[precinct]:
                raise ValueError(f"Duplicate Elk contest: {precinct} {contest}")
            rows = []
            vote_total = None
            write_in = None
            for line in lines:
                match = ROW.fullmatch(line)
                if not match:
                    continue
                label = match[1]
                total, day, mail, provisional = counts(match)
                if total != day + mail + provisional:
                    raise ValueError(f"Elk vote methods differ: {precinct} {contest} {label}")
                if label in CANDIDATES[contest]:
                    party, candidate = CANDIDATES[contest][label]
                elif label == "Write-In Totals":
                    write_in = (total, day, mail, provisional)
                    party, candidate = "WRI", "Write-in"
                elif label == "Total Votes Cast":
                    vote_total = (total, day, mail, provisional)
                    continue
                else:
                    continue
                if party == "WRI" and contest[0] == "Governor":
                    continue
                rows.append({"office": contest[0], "district": contest[1], "party": party,
                             "candidate": candidate, "votes": total,
                             "election_day": day, "mail": mail, "provisional": provisional})
            if {row["candidate"] for row in rows if row["party"] != "WRI"} != {
                    name for _, name in CANDIDATES[contest].values()} or write_in is None or vote_total is None:
                raise ValueError(f"Missing Elk candidate or contest total: {precinct} {contest}")
            all_values = [tuple(row[key] for key in ("votes", "election_day", "mail", "provisional"))
                          for row in rows if row["party"] != "WRI"]
            for position in range(4):
                if sum(values[position] for values in all_values) + write_in[position] != vote_total[position]:
                    raise ValueError(f"Elk precinct contest total differs: {precinct} {contest}")
            for row in rows:
                values = county_votes[contest][row["candidate"]]
                for position, key in enumerate(("votes", "election_day", "mail", "provisional")):
                    values[position] += row[key]
            result[precinct][contest] = rows
    if len(result) != 29 or any(set(contests) != set(CANDIDATES) for contests in result.values()):
        raise ValueError(f"Unexpected Elk precinct or contest count: {len(result)}")
    official = defaultdict(dict)
    with pdfplumber.open(SUMMARY) as pdf:
        if len(pdf.pages) != 4 or "OFFICIAL RESULTS" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Elk county summary is not the official four-page report")
        for page in pdf.pages[1:]:
            lines = (page.extract_text() or "").splitlines()
            contest = next((HEADINGS[line] for line in lines if line in HEADINGS), None)
            if contest is None:
                raise ValueError("Elk summary lacks a contest heading")
            for line in lines:
                match = ROW.fullmatch(line)
                if match and match[1] in CANDIDATES[contest]:
                    official[contest][CANDIDATES[contest][match[1]][1]] = counts(match)
                elif match and match[1] == "Write-In Totals" and contest[0] != "Governor":
                    official[contest]["Write-in"] = counts(match)
    if {contest: {name: tuple(values) for name, values in candidates.items()}
            for contest, candidates in county_votes.items()} != official:
        raise ValueError("Elk precinct sums differ from official county summary")
    governor = official[("Governor", "")]
    if {name: governor[name][0] for name in ("Josh Shapiro", "Stacy Garrity", "Ken Krawchuk")} != {
            "Josh Shapiro": 4291, "Stacy Garrity": 7184, "Ken Krawchuk": 210}:
        raise ValueError("Elk governor totals differ from certified state results")
    return result

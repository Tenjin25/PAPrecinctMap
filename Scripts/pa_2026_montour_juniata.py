"""Read Montour and Juniata official 2026 precinct reports and reconcile summaries."""

from collections import defaultdict
from pathlib import Path
import re

import pdfplumber

ROOT = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
ROW = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
CONFIG = {"MONTOUR": (15, 45, "9", "108"), "JUNIATA": (18, 74, "13", None)}
FIELDS = ("votes", "election_day", "mail", "provisional")


def heading(line, county):
    if line == "GOVERNOR and LIEUTENANT GOVERNOR":
        return "Governor", ""
    if line == "REPRESENTATIVE IN CONGRESS":
        return "U.S. House", CONFIG[county][2]
    match = re.fullmatch(r"SENATOR IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) SENATORIAL DISTRICT", line)
    if match:
        return "State Senate", match[1]
    match = re.fullmatch(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (\d+)(?:ST|ND|RD|TH) LEGISLATIVE DISTRICT", line)
    if match:
        return "State House", match[1]
    if county == "MONTOUR" and line == "REPRESENTATIVE IN THE GENERAL ASSEMBLY":
        return "State House", "108"
    return None


def extract(pdf, county, summary=False):
    result = defaultdict(lambda: defaultdict(lambda: {"rows": [], "write_in": None, "total": None}))
    count = 0
    for page in pdf.pages:
        lines = (page.extract_text() or "").splitlines()
        if lines[:3] != ["Summary Results Report OFFICIAL RESULTS", "General Election", f"November 3, 2026 {county.title()} County"]:
            raise ValueError(f"{county} official header missing: page {page.page_number}")
        precinct = "SUMMARY" if summary else lines[3]
        if not summary:
            count += 1
        contest = None
        for line in lines:
            found = heading(line, county)
            if found:
                contest = found
                continue
            if contest is None:
                continue
            match = ROW.fullmatch(line)
            if not match:
                continue
            title = match[1]
            values = [int(x.replace(",", "")) for x in match.groups()[1:]]
            if values[0] != sum(values[1:]):
                raise ValueError(f"{county} vote methods differ: {precinct} {contest} {title}")
            block = result[precinct][contest]
            if title.startswith(("DEM ", "REP ", "LIB ")):
                party, candidate = title.split(" ", 1)
                if contest == ("Governor", ""):
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                else:
                    candidate = candidate.title()
                block["rows"].append(dict(office=contest[0], district=contest[1], party=party,
                                          candidate=candidate, **dict(zip(FIELDS, values))))
            elif title == "Write-In Totals":
                if block["write_in"] is not None:
                    raise ValueError(f"Duplicate {county} write-in total: {precinct} {contest}")
                block["write_in"] = values
                if contest != ("Governor", ""):
                    block["rows"].append(dict(office=contest[0], district=contest[1], party="WRI",
                                              candidate="Write-in", **dict(zip(FIELDS, values))))
            elif title == "Total Votes Cast":
                if block["total"] is not None:
                    raise ValueError(f"Duplicate {county} contest total: {precinct} {contest}")
                block["total"] = values
    if not summary and count != CONFIG[county][1]:
        raise ValueError(f"Unexpected {county} precinct page count: {count}")
    for precinct, contests in result.items():
        for contest, block in contests.items():
            if block["write_in"] is None or block["total"] is None or not block["rows"]:
                raise ValueError(f"Incomplete {county} contest: {precinct} {contest}")
            for position, field in enumerate(FIELDS):
                if sum(row[field] for row in block["rows"] if row["party"] != "WRI") + block["write_in"][position] != block["total"][position]:
                    raise ValueError(f"{county} contest total differs: {precinct} {contest} {field}")
    return result


def read_county(county):
    county = county.upper()
    if county not in CONFIG:
        raise ValueError(county)
    with pdfplumber.open(ROOT / f"{county.lower()}.pdf") as pdf:
        precincts = extract(pdf, county)
    if len(precincts) != CONFIG[county][0]:
        raise ValueError(f"Unexpected {county} precinct count: {len(precincts)}")
    with pdfplumber.open(ROOT / f"{county.lower()}_summary.pdf") as pdf:
        official = extract(pdf, county, summary=True)["SUMMARY"]
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for contests in precincts.values():
        for contest, block in contests.items():
            for row in block["rows"]:
                values = totals[contest][(row["party"], row["candidate"])]
                for position, field in enumerate(FIELDS):
                    values[position] += row[field]
    if set(totals) != set(official):
        raise ValueError(f"{county} summary contests differ: {set(totals)} {set(official)}")
    for contest, block in official.items():
        expected = {(row["party"], row["candidate"]): [row[field] for field in FIELDS] for row in block["rows"]}
        if dict(totals[contest]) != expected:
            raise ValueError(f"{county} precinct totals differ from official summary: {contest} {dict(totals[contest])} != {expected}")
    return {precinct: {contest: block["rows"] for contest, block in contests.items()}
            for precinct, contests in precincts.items()}


def read_montour():
    return read_county("MONTOUR")


def read_juniata():
    return read_county("JUNIATA")

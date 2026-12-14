"""Read and reconcile Centre County's official 2026 general precinct report."""

from collections import defaultdict
from pathlib import Path
import re

import pdfplumber

SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/centre.pdf"
SUMMARY = SOURCE.with_name("centre_summary.pdf")
NUMBERS = re.compile(r"^(.+?) ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$")
CONTESTS = {("Governor", ""), ("U.S. House", "15"), ("State House", "77"),
            ("State House", "82"), ("State House", "171")}


def contest_heading(line):
    if line == "GOVERNOR AND LIEUTENANT GOVERNOR":
        return "Governor", ""
    if line == "REPRESENTATIVE IN CONGRESS":
        return "U.S. House", "15"
    match = re.fullmatch(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (77|82|171)(?:ST|ND|RD|TH) LEGISLATIVE DISTRICT", line)
    return ("State House", match[1]) if match else None


def parse(lines, label):
    if "Summary Results Report OFFICIAL RESULTS" not in lines or "2026 General Gubernatorial Election Centre County" not in lines:
        raise ValueError(f"Centre official report label missing: {label}")
    result = {}
    current = None
    written_total = None
    for line in lines:
        heading = contest_heading(line)
        if heading:
            if heading in result or heading not in CONTESTS:
                raise ValueError(f"Duplicate or unexpected Centre contest: {label} {heading}")
            current = heading
            result[current] = []
            written_total = None
            continue
        if current is None:
            continue
        match = NUMBERS.fullmatch(line)
        if not match:
            continue
        title = match[1]
        values = [int(x.replace(",", "")) for x in match.groups()[1:]]
        if values[0] != sum(values[1:]):
            raise ValueError(f"Centre vote methods differ: {label} {current} {title}")
        if title.startswith(("DEM ", "REP ", "LIB ")):
            party, name = title.split(" ", 1)
            if current == ("Governor", ""):
                name = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
            else:
                name = name.title().replace("Gt ", "GT ")
            result[current].append(dict(office=current[0], district=current[1], party=party, candidate=name,
                                        votes=values[0], election_day=values[1], mail=values[2], provisional=values[3]))
        elif title == "Write-In Totals":
            written_total = values
            if current != ("Governor", ""):
                result[current].append(dict(office=current[0], district=current[1], party="WRI", candidate="Write-in",
                                            votes=values[0], election_day=values[1], mail=values[2], provisional=values[3]))
        elif title == "Total Votes Cast":
            if written_total is None:
                raise ValueError(f"Missing Centre write-in total: {label} {current}")
            for position, field in enumerate(("votes", "election_day", "mail", "provisional")):
                candidate_sum = sum(row[field] for row in result[current] if row["party"] != "WRI")
                if candidate_sum + written_total[position] != values[position]:
                    raise ValueError(f"Centre contest total differs: {label} {current} {field}")
    return result


def read_centre():
    precincts = {}
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 87:
            raise ValueError(f"Unexpected Centre precinct page count: {len(pdf.pages)}")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            match = re.fullmatch(r"\d+ (.+)", lines[3]) if len(lines) > 3 else None
            if not match:
                raise ValueError(f"Missing Centre precinct: page {page.page_number}")
            precinct = match[1]
            contests = parse(lines, precinct)
            if ("Governor", "") not in contests or ("U.S. House", "15") not in contests or len(contests) != 3:
                raise ValueError(f"Missing Centre precinct contest: {precinct}")
            if {row["party"] for row in contests[("Governor", "")]} != {"DEM", "REP", "LIB"}:
                raise ValueError(f"Missing Centre governor candidate: {precinct}")
            if precinct in precincts:
                raise ValueError(f"Duplicate Centre precinct: {precinct}")
            precincts[precinct] = contests
            for contest, rows in contests.items():
                for row in rows:
                    values = totals[contest][(row["party"], row["candidate"])]
                    for index, field in enumerate(("votes", "election_day", "mail", "provisional")):
                        values[index] += row[field]
    with pdfplumber.open(SUMMARY) as pdf:
        if len(pdf.pages) != 2:
            raise ValueError(f"Unexpected Centre summary page count: {len(pdf.pages)}")
        summary = {}
        for page in pdf.pages:
            summary.update(parse((page.extract_text() or "").splitlines(), f"summary page {page.page_number}"))
    if set(summary) != CONTESTS or set(totals) != CONTESTS:
        raise ValueError(f"Centre county contests differ: {set(summary)} {set(totals)}")
    for contest, rows in summary.items():
        expected = {(row["party"], row["candidate"]): [row[field] for field in ("votes", "election_day", "mail", "provisional")] for row in rows}
        if dict(totals[contest]) != expected:
            raise ValueError(f"Centre precinct and county totals differ: {contest} {dict(totals[contest])} != {expected}")
    return precincts

"""Read Clearfield County's official 2026 precinct and election summaries."""

from collections import defaultdict
from pathlib import Path
import re

import pdfplumber

SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/clearfield.pdf"
SUMMARY = SOURCE.with_name("clearfield_summary.pdf")
FIELDS = ("votes", "election_day", "mail", "provisional")
ROW = re.compile(r"^(.+?) ([\d,]+) [\d.]+% ([\d,]+) ([\d,]+) ([\d,]+)$")
CONTESTS = {("Governor", ""), ("U.S. House", "15"),
            ("State House", "73"), ("State House", "75")}


def heading(line):
    if line == "GOVERNOR and LIEUTENANT GOVERNOR":
        return "Governor", ""
    if line == "REPRESENTATIVE IN CONGRESS":
        return "U.S. House", "15"
    match = re.fullmatch(r"REPRESENTATIVE IN THE GENERAL ASSEMBLY (73|75)(?:RD|TH) DISTRICT", line)
    return ("State House", match[1]) if match else None


def parse(pdf, summary):
    result = defaultdict(lambda: defaultdict(lambda: {"rows": [], "write_in": None, "total": None}))
    for page in pdf.pages:
        lines = (page.extract_text() or "").splitlines()
        if lines[:3] != ["Summary Results Report OFFICIAL RESULTS", "2026 General Election", "November 3, 2026 Clearfield County"]:
            raise ValueError(f"Clearfield official header missing: page {page.page_number}")
        precinct = "SUMMARY" if summary else lines[3]
        contest = None
        for line in lines[3:]:
            found = heading(line)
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
                raise ValueError(f"Clearfield vote methods differ: {precinct} {contest} {title}")
            block = result[precinct][contest]
            if title.startswith(("DEM ", "REP ", "LIB ")):
                party, candidate = title.split(" ", 1)
                if contest == ("Governor", ""):
                    candidate = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                else:
                    candidate = candidate.title().replace("Gt ", "GT ")
                block["rows"].append(dict(office=contest[0], district=contest[1], party=party,
                                          candidate=candidate, **dict(zip(FIELDS, values))))
            elif title == "Write-In Totals":
                if block["write_in"] is not None:
                    raise ValueError(f"Duplicate Clearfield write-in: {precinct} {contest}")
                block["write_in"] = values
                if contest[0] != "Governor":
                    block["rows"].append(dict(office=contest[0], district=contest[1], party="WRI",
                                              candidate="Write-in", **dict(zip(FIELDS, values))))
            elif title == "Total Votes Cast":
                if block["total"] is not None:
                    raise ValueError(f"Duplicate Clearfield total: {precinct} {contest}")
                block["total"] = values
    for precinct, contests in result.items():
        for contest, block in contests.items():
            if block["write_in"] is None or block["total"] is None or not block["rows"]:
                raise ValueError(f"Incomplete Clearfield contest: {precinct} {contest}")
            for position, field in enumerate(FIELDS):
                candidate_votes = sum(row[field] for row in block["rows"] if row["party"] != "WRI")
                if candidate_votes + block["write_in"][position] != block["total"][position]:
                    raise ValueError(f"Clearfield contest total differs: {precinct} {contest} {field}")
    return result


def read_clearfield():
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 126:
            raise ValueError(f"Unexpected Clearfield report length: {len(pdf.pages)}")
        precincts = parse(pdf, summary=False)
    if len(precincts) != 63:
        raise ValueError(f"Unexpected Clearfield precinct count: {len(precincts)}")
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for precinct, contests in precincts.items():
        if (len(contests) != 3 or ("Governor", "") not in contests or ("U.S. House", "15") not in contests
                or {row["party"] for row in contests[("Governor", "")]["rows"]} != {"DEM", "REP", "LIB"}):
            raise ValueError(f"Missing Clearfield precinct contest: {precinct}")
        for contest, block in contests.items():
            for row in block["rows"]:
                values = totals[contest][(row["party"], row["candidate"])]
                for position, field in enumerate(FIELDS):
                    values[position] += row[field]
    with pdfplumber.open(SUMMARY) as pdf:
        if len(pdf.pages) != 2:
            raise ValueError(f"Unexpected Clearfield summary length: {len(pdf.pages)}")
        official = parse(pdf, summary=True)["SUMMARY"]
    if set(official) != CONTESTS or set(totals) != CONTESTS:
        raise ValueError(f"Clearfield contests differ: {set(official)} {set(totals)}")
    for contest, block in official.items():
        expected = {(row["party"], row["candidate"]): [row[field] for field in FIELDS] for row in block["rows"]}
        if dict(totals[contest]) != expected:
            raise ValueError(f"Clearfield precincts differ from official summary: {contest} {dict(totals[contest])} != {expected}")
    return {precinct: {contest: block["rows"] for contest, block in contests.items()}
            for precinct, contests in precincts.items()}

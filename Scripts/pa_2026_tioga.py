"""Read Tioga County's official 2026 precinct results and county summary."""

from collections import defaultdict
from pathlib import Path
import re

import pdfplumber

SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/tioga.pdf"
ROW = re.compile(r"^(.+?) ([\d,]+) [\d.]+% ([\d,]+) ([\d,]+) ([\d,]+)$")
FIELDS = ("votes", "election_day", "mail", "provisional")
CONTESTS = {"GOVERNOR AND LIEUTENANT GOVERNOR": ("Governor", ""),
            "REP IN CONGRESS 15TH DISTRICT": ("U.S. House", "15"),
            "REP IN GEN ASSEM 68TH DISTRICT": ("State House", "68")}


def parse(pages, summary):
    result = defaultdict(lambda: defaultdict(lambda: {"rows": [], "write_in": None, "total": None}))
    for page in pages:
        lines = (page.extract_text() or "").splitlines()
        if (len(lines) < 4 or lines[0] != "Summary Results Report OFFICIAL RESULTS"
                or lines[1] != "General November 3 2026"
                or "Tioga County" not in lines[2]):
            raise ValueError(f"Tioga official header missing: page {page.page_number}")
        precinct = "SUMMARY" if summary else lines[3]
        contest = None
        for line in lines[3:]:
            if line in CONTESTS:
                contest = CONTESTS[line]
                continue
            if contest is None:
                continue
            match = ROW.fullmatch(line)
            if not match:
                continue
            title = match[1]
            values = [int(x.replace(",", "")) for x in match.groups()[1:]]
            if values[0] != sum(values[1:]):
                raise ValueError(f"Tioga vote methods differ: {precinct} {contest} {title}")
            block = result[precinct][contest]
            if title.startswith(("DEM ", "REP ", "LIB ")):
                party, candidate = title.split(" ", 1)
                block["rows"].append(dict(office=contest[0], district=contest[1], party=party,
                                          candidate=candidate, **dict(zip(FIELDS, values))))
            elif title == "Write-In Totals":
                if block["write_in"] is not None:
                    raise ValueError(f"Duplicate Tioga write-in: {precinct} {contest}")
                block["write_in"] = values
                if contest[0] != "Governor":
                    block["rows"].append(dict(office=contest[0], district=contest[1], party="WRI",
                                              candidate="Write-in", **dict(zip(FIELDS, values))))
            elif title == "Total Votes Cast":
                if block["total"] is not None:
                    raise ValueError(f"Duplicate Tioga total: {precinct} {contest}")
                block["total"] = values
    for precinct, contests in result.items():
        if set(contests) != set(CONTESTS.values()):
            raise ValueError(f"Missing Tioga contests: {precinct} {set(contests)}")
        for contest, block in contests.items():
            if block["write_in"] is None or block["total"] is None:
                raise ValueError(f"Incomplete Tioga contest: {precinct} {contest}")
            for position, field in enumerate(FIELDS):
                candidate_votes = sum(row[field] for row in block["rows"] if row["party"] != "WRI")
                if candidate_votes + block["write_in"][position] != block["total"][position]:
                    raise ValueError(f"Tioga contest total differs: {precinct} {contest} {field}")
    return result


def read_tioga():
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 84:
            raise ValueError(f"Unexpected Tioga report length: {len(pdf.pages)}")
        precincts = parse(pdf.pages[2:], summary=False)
        summary = parse(pdf.pages[1:2], summary=True)["SUMMARY"]
    if len(precincts) != 41:
        raise ValueError(f"Unexpected Tioga precinct count: {len(precincts)}")
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for contests in precincts.values():
        for contest, block in contests.items():
            for row in block["rows"]:
                values = totals[contest][(row["party"], row["candidate"])]
                for position, field in enumerate(FIELDS):
                    values[position] += row[field]
    for contest, block in summary.items():
        expected = {(row["party"], row["candidate"]): [row[field] for field in FIELDS] for row in block["rows"]}
        if dict(totals[contest]) != expected:
            raise ValueError(f"Tioga precinct and county totals differ: {contest} {dict(totals[contest])} != {expected}")
    return {precinct: {contest: block["rows"] for contest, block in contests.items()}
            for precinct, contests in precincts.items()}

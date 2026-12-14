"""Read Perry County's official precinct report and grand total for 2026."""

from collections import defaultdict
from pathlib import Path
import re

import pdfplumber

SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/perry.pdf"
SUMMARY = SOURCE.with_name("perry_summary.pdf")
FIELDS = ("votes", "election_day", "mail", "provisional")
ROW = re.compile(r"^(.+?) (\d+) (\d+) (\d+) (\d+)$")
CONTESTS = {
    "Governor/Lieutenant Governor (Vote for 1)": ("Governor", ""),
    "Representative In Congress `13 Dist (Vote for 1)": ("U.S. House", "13"),
    "Senator In The General Assembly 34 Dist (Vote for 1)": ("State Senate", "34"),
    "Representative In The General Assembly 86 Dist (Vote for 1)": ("State House", "86"),
}
CANDIDATES = {
    ("Governor", ""): {"JOSH SHAPIRO / AUSTIN DAVIS": ("DEM", "Josh Shapiro"),
                       "STACY GARRITY / JASON RICHEY": ("REP", "Stacy Garrity"),
                       "KEN KRAWCHUK / JOHN THOMAS": ("LIB", "Ken Krawchuk")},
    ("U.S. House", "13"): {"BETH FARNHAM": ("DEM", "Beth Farnham"),
                           "JOHN JOYCE": ("REP", "John Joyce")},
    ("State Senate", "34"): {"NATHAN WOOD": ("DEM", "Nathan Wood"),
                             "GREG ROTHMAN": ("REP", "Greg Rothman")},
    ("State House", "86"): {"WENDY MORGAN": ("DEM", "Wendy Morgan"),
                            "PERRY STAMBAUGH": ("REP", "Perry Stambaugh")},
}


def parse(pdf, summary):
    result = defaultdict(lambda: defaultdict(lambda: {"rows": [], "write_in": None, "total": None}))
    precinct = "SUMMARY" if summary else None
    contest = None
    for page in pdf.pages:
        lines = (page.extract_text() or "").splitlines()
        if (len(lines) < 7 or not lines[0].startswith("Statement of Votes Cast by Geography")
                or "Perry County, PA" not in lines[1] or "Nov 03, 2026" not in lines[1]
                or not any("Choice Votes ED MI PR" == line for line in lines[:7])):
            raise ValueError(f"Perry official report header missing: page {page.page_number}")
        for line in lines[5:]:
            if line.startswith("Precinct "):
                precinct = line.removeprefix("Precinct ").strip()
                contest = None
                continue
            if summary and line == "All Precincts":
                continue
            if line in CONTESTS:
                contest = CONTESTS[line]
                continue
            if precinct is None or contest is None:
                continue
            match = ROW.fullmatch(line)
            if not match:
                continue
            title = match[1]
            values = [int(x) for x in match.groups()[1:]]
            if values[0] != sum(values[1:]):
                raise ValueError(f"Perry vote methods differ: {precinct} {contest} {title}")
            block = result[precinct][contest]
            if title in CANDIDATES[contest]:
                party, candidate = CANDIDATES[contest][title]
                block["rows"].append(dict(office=contest[0], district=contest[1], party=party,
                                          candidate=candidate, **dict(zip(FIELDS, values))))
            elif title == "Write-in":
                if block["write_in"] is not None:
                    raise ValueError(f"Duplicate Perry write-in: {precinct} {contest}")
                block["write_in"] = values
                if contest[0] != "Governor":
                    block["rows"].append(dict(office=contest[0], district=contest[1], party="WRI",
                                              candidate="Write-in", **dict(zip(FIELDS, values))))
            elif title == "Total":
                if block["total"] is not None:
                    raise ValueError(f"Duplicate Perry total: {precinct} {contest}")
                block["total"] = values
    for precinct, contests in result.items():
        if set(contests) != set(CONTESTS.values()):
            raise ValueError(f"Missing Perry contests: {precinct} {set(contests)}")
        for contest, block in contests.items():
            if (block["write_in"] is None or block["total"] is None
                    or {row["candidate"] for row in block["rows"] if row["party"] != "WRI"}
                    != {candidate for _, candidate in CANDIDATES[contest].values()}):
                raise ValueError(f"Incomplete Perry contest: {precinct} {contest}")
            for position, field in enumerate(FIELDS):
                if sum(row[field] for row in block["rows"] if row["party"] != "WRI") + block["write_in"][position] != block["total"][position]:
                    raise ValueError(f"Perry contest total differs: {precinct} {contest} {field}")
    return result


def read_perry():
    with pdfplumber.open(SOURCE) as pdf:
        if len(pdf.pages) != 23:
            raise ValueError(f"Unexpected Perry precinct page count: {len(pdf.pages)}")
        precincts = parse(pdf, summary=False)
    if len(precincts) != 31:
        raise ValueError(f"Unexpected Perry precinct count: {len(precincts)}")
    with pdfplumber.open(SUMMARY) as pdf:
        if len(pdf.pages) != 1:
            raise ValueError(f"Unexpected Perry summary page count: {len(pdf.pages)}")
        official = parse(pdf, summary=True)["SUMMARY"]
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    for contests in precincts.values():
        for contest, block in contests.items():
            for row in block["rows"]:
                values = totals[contest][(row["party"], row["candidate"])]
                for position, field in enumerate(FIELDS):
                    values[position] += row[field]
    for contest, block in official.items():
        expected = {(row["party"], row["candidate"]): [row[field] for field in FIELDS] for row in block["rows"]}
        if dict(totals[contest]) != expected:
            raise ValueError(f"Perry precincts differ from official grand total: {contest} {dict(totals[contest])} != {expected}")
    return {precinct: {contest: block["rows"] for contest, block in contests.items()}
            for precinct, contests in precincts.items()}

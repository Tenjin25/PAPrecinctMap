"""Read Greene County's archived official 2026 general election portal pages."""

from collections import defaultdict
from pathlib import Path
import html
import re
import zipfile

SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/greene.zip"
SECTION = re.compile(r"<h1>([^<]+)</h1><h2></h2><div id=results_module>(.*?)</div>", re.S)
ROW = re.compile(r'title="[^"]*received by ([^"]+)".*?</td><td width=15% align=left>([\d,]+)</td>', re.S)
OFFICES = {
    "Governor And Lieutenant Governor": ("Governor", ""),
    "Representative In Congress 14th Congressional District": ("U.S. House", "14"),
    "Senator In The General Assembly 46th Senatorial District": ("State Senate", "46"),
    "Representative In The General Assembly 50th Legislative": ("State House", "50"),
}
PARTIES = {"Dem": "DEM", "Rep": "REP", "Lib": "LIB", "Ind": "IND"}


def parse_page(page):
    if "2026 General Election" not in page or "Official Results" not in page:
        raise ValueError("Greene archived page lacks official 2026 label")
    contests = {}
    for heading, body in SECTION.findall(page):
        if heading.startswith("Ballots Cast"):
            continue
        if heading not in OFFICES:
            raise ValueError(f"Unexpected Greene contest: {heading}")
        rows = []
        for label, raw_votes in ROW.findall(body):
            label = html.unescape(label).strip()
            if label.upper() == "WRITE-IN":
                party, candidate = "WRI", "Write-in"
            else:
                prefix, candidate = label.split(" ", 1)
                if prefix not in PARTIES:
                    raise ValueError(f"Unexpected Greene candidate: {label}")
                party = PARTIES[prefix]
            if OFFICES[heading] == ("Governor", "") and party != "WRI":
                candidate = {"Josh Shapiro": "Josh Shapiro", "Stacy Garrity": "Stacy Garrity",
                             "Ken Krawchuk": "Ken Krawchuk"}[candidate]
            rows.append(dict(office=OFFICES[heading][0], district=OFFICES[heading][1], party=party,
                             candidate=candidate, votes=int(raw_votes.replace(",", "")),
                             election_day="", mail="", provisional=""))
        if not rows:
            raise ValueError(f"Empty Greene contest: {heading}")
        contests[OFFICES[heading]] = rows
    if set(contests) != set(OFFICES.values()):
        raise ValueError(f"Missing Greene contests: {set(OFFICES.values()) - set(contests)}")
    return contests


def read_greene():
    with zipfile.ZipFile(SOURCE) as archive:
        files = [name for name in archive.namelist() if name.startswith("precinct_") and name.endswith(".html") and name != "precincts.html"]
        if len(files) != 42:
            raise ValueError(f"Expected 42 Greene precinct pages, found {len(files)}")
        result = {}
        totals = defaultdict(lambda: defaultdict(int))
        for filename in files:
            page = archive.read(filename).decode("utf-8", "replace")
            match = re.search(r"<h3>([^<]+) Voting Precinct</h3>", page)
            if not match:
                raise ValueError(f"Missing Greene precinct name: {filename}")
            name = html.unescape(match[1]).strip()
            if name in result:
                raise ValueError(f"Duplicate Greene precinct: {name}")
            result[name] = parse_page(page)
            for contest, rows in result[name].items():
                for row in rows:
                    totals[contest][(row["party"], row["candidate"])] += row["votes"]
        summary = parse_page(archive.read("summary.html").decode("utf-8", "replace"))
        for contest, rows in summary.items():
            expected = {(row["party"], row["candidate"]): row["votes"] for row in rows}
            if dict(totals[contest]) != expected:
                raise ValueError(f"Greene precincts differ from county summary: {contest} {dict(totals[contest])} != {expected}")
    return result

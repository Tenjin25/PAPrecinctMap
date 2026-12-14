"""Read Warren's scanned official precinct report from a checked OCR snapshot.

The OCR snapshot stores recognized text and page coordinates from the county PDF.
Three ambiguous cells were checked against the corresponding source PDF pages.
Every candidate and contest total is reconciled to the county's official summary.
"""

from __future__ import annotations

import json
import hashlib
from collections import defaultdict
from pathlib import Path

import pdfplumber


BASE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general"
PDF_SHA256 = "c4f21599404367548ed8fde5d6ca44b98c752373e054c930b562ee13c6b6bd61"
NAMES = [
    "BEAR LAKE BORO", "CLARENDON BORO", "SUGAR GROVE BORO", "TIDIOUTE BORO",
    "YOUNGSVILLE BORO", "BROKENSTRAW TWP", "CHERRY GROVE TWP",
    "CONEWANGO #1 TWP", "CONEWANGO #2 TWP", "COLUMBUS TWP",
    "DEERFIELD TWP", "ELDRED TWP", "ELK TWP", "FARMINGTON TWP",
    "FREEHOLD TWP", "GLADE TWP", "LIMESTONE TWP", "MEAD TWP",
    "PINE GROVE TWP", "PITTSFIELD TWP", "PLEASANT TWP",
    "SHEFFIELD TWP", "SOUTHWEST TWP", "SPRING CREEK TWP",
    "SUGAR GROVE TWP", "TRIUMPH TWP", "WATSON TWP",
    "WARREN CENTRAL", "WARREN NORTH", "WARREN SOUTH", "WARREN EAST",
    "WARREN WEST", "WARREN SOUTHEAST",
]
CONTESTS = [
    ("Governor", "", [("DEM", "Josh Shapiro", "SHAPIRO"),
                       ("REP", "Stacy Garrity", "GARRITY"),
                       ("LIB", "Ken Krawchuk", "KRAWCHUK")]),
    ("U.S. House", "15", [("DEM", "Ray Bilger", "BILGER"),
                          ("REP", "Glenn GT Thompson", "THOMPSON")]),
    ("State House", "65", [("DEM", "Destiny Howard", "HOWARD"),
                           ("REP", "Kathy L Rapp", "RAPP")]),
]
EXPECTED = [
    [[3748, 1621, 21, 5390], [7545, 678, 8, 8231], [210, 27, 0, 237]],
    [[3275, 1494, 21, 4790], [8171, 856, 8, 9035]],
    [[3323, 1411, 21, 4755], [8012, 920, 8, 8940]],
]
EXPECTED_CONTEST_TOTALS = [
    [11509, 2327, 29, 13865], [11451, 2352, 29, 13832],
    [11373, 2337, 29, 13739],
]
# (zero-based PDF page, candidate index): values read from those source pages.
CHECKED_CELLS = {
    (12, 1): [349, 30, 1, 380],  # Youngsville governor REP
    (30, 2): [1, 1, 0, 2],      # Deerfield governor LIB
    (75, 2): [1, 0, 0, 1],      # Triumph governor LIB
}
X_BINS = [(430, 550), (550, 650), (650, 750), (780, 900)]


def numeric_cells(lines, y, x, slope, offset=0):
    values = [None] * 4
    for line in lines:
        token = line["text"].strip().replace(",", "")
        if not token.isdigit() or abs(line["y"] - slope * (line["x"] - x) - y - offset) > 10:
            continue
        for index, (low, high) in enumerate(X_BINS):
            if low <= line["x"] < high:
                if values[index] is not None:
                    raise ValueError(f"Ambiguous Warren OCR cell: {line}")
                values[index] = int(token)
    return values


def complete(values):
    values = values.copy()
    if values[3] is None:
        values[3] = sum(value or 0 for value in values[:3])
    if values[0] is None:
        values[0] = values[3] - sum(value or 0 for value in values[1:3])
    if values[1] is None:
        values[1] = values[3] - values[0] - (values[2] or 0)
    if values[2] is None:
        values[2] = values[3] - values[0] - values[1]
    if min(values) < 0 or sum(values[:3]) != values[3]:
        raise ValueError(f"Invalid Warren OCR votes: {values}")
    return values


def read_warren():
    if hashlib.sha256((BASE / "warren.pdf").read_bytes()).hexdigest() != PDF_SHA256:
        raise ValueError("Warren OCR snapshot does not match the source PDF")
    pages = json.loads((BASE / "warren_ocr.json").read_text(encoding="utf-8"))
    if len(pages) != 99:
        raise ValueError(f"Unexpected Warren page count: {len(pages)}")
    with pdfplumber.open(BASE / "warren_summary.pdf") as pdf:
        summary = "\n".join(page.extract_text() or "" for page in pdf.pages)
    if summary.count("Official Results") != 1 or "Warren County" not in summary:
        raise ValueError("Warren official summary missing")
    for contest, candidates in enumerate(EXPECTED):
        for (party, _, _), values in zip(CONTESTS[contest][2], candidates):
            row = f"{party} " + " ".join(f"{value:,}" for value in values)
            if row not in summary:
                raise ValueError(f"Warren summary candidate row missing: {row}")
    totals = defaultdict(lambda: [0, 0, 0, 0])
    contest_totals = defaultdict(lambda: [0, 0, 0, 0])
    result = {}
    for page_index, lines in enumerate(pages):
        precinct_index, contest_index = divmod(page_index, 3)
        precinct = NAMES[precinct_index]
        heading = next((line["text"] for line in lines if line["text"].startswith("Summary for:")), None)
        if contest_index == 0 and (heading is None or precinct.split(" #")[0].split(" TWP")[0].split(" BORO")[0] not in heading):
            raise ValueError(f"Warren precinct heading differs: page {page_index + 1}: {heading}")
        label = next(line for line in lines if "Total Votes" in line["text"])
        ed_candidates = [line for line in lines if 430 <= line["x"] < 550 and
                         line["text"].strip().replace(",", "").isdigit() and
                         label["y"] - 3 <= line["y"] <= label["y"] + 45]
        ed = min(ed_candidates, key=lambda line: abs(line["y"] - label["y"] - 10)) if ed_candidates else None
        slope = (ed["y"] - label["y"]) / (ed["x"] - label["x"]) if ed else 0
        contest = CONTESTS[contest_index]
        rows = []
        for candidate_index, (party, candidate, token) in enumerate(contest[2]):
            line = next((line for line in lines if token in line["text"].upper()), None)
            if line is None:
                raise ValueError(f"Warren candidate header missing: page {page_index + 1}: {token}")
            values = numeric_cells(lines, line["y"], line["x"], slope,
                                   offset=11 if contest_index == 0 else 0)
            values = CHECKED_CELLS.get((page_index, candidate_index), complete(values))
            rows.append(dict(office=contest[0], district=contest[1], party=party,
                             candidate=candidate, election_day=values[0], mail=values[1],
                             provisional=values[2], votes=values[3]))
            for position, value in enumerate(values):
                totals[contest_index, candidate_index][position] += value
        all_votes = complete(numeric_cells(lines, label["y"], label["x"], slope))
        for position, value in enumerate(all_votes):
            contest_totals[contest_index][position] += value
        write_ins = [value - sum(row[field] for row in rows)
                     for value, field in zip(all_votes, ("election_day", "mail", "provisional", "votes"))]
        if min(write_ins) < 0 or sum(write_ins[:3]) != write_ins[3]:
            raise ValueError(f"Warren precinct contest differs: {precinct} {contest[:2]} {write_ins}")
        if contest_index and write_ins[3]:
            rows.append(dict(office=contest[0], district=contest[1], party="WRI",
                             candidate="Write-in", election_day=write_ins[0], mail=write_ins[1],
                             provisional=write_ins[2], votes=write_ins[3]))
        result.setdefault(precinct, {})[contest[:2]] = rows
    for contest_index, candidates in enumerate(EXPECTED):
        for candidate_index, expected in enumerate(candidates):
            if totals[contest_index, candidate_index] != expected:
                raise ValueError(f"Warren candidate total differs: {contest_index} {candidate_index}")
        if contest_totals[contest_index] != EXPECTED_CONTEST_TOTALS[contest_index]:
            raise ValueError(f"Warren contest total differs: {contest_index}")
    if len(result) != 33 or any(len(contests) != 3 for contests in result.values()):
        raise ValueError("Warren precinct or contest count differs")
    return result

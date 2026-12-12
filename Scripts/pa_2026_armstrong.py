"""Read Armstrong County's 62 official precinct summary PDFs."""

from __future__ import annotations

import io
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import pdfplumber


SOURCE = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/armstrong_precincts.zip"
VALUES = r"(\d[\d,]*) (\d[\d,]*) (\d[\d,]*) (\d[\d,]*)"
BALLOT = re.compile(rf"^(?:(.+?) )?(DEM|REP|LIB|IND) {VALUES}$")
WRITE_IN = re.compile(rf"^(.+?) WRITE-IN {VALUES}$", re.I)
UNRESOLVED = re.compile(rf"^Unresolved Write-In {VALUES}$", re.I)
TOTAL = re.compile(rf"^Total Votes {VALUES}$")


def numbers(groups: tuple[str, ...]) -> tuple[int, int, int, int]:
    result = tuple(int(value.replace(",", "")) for value in groups)
    if result[3] != sum(result[:3]):
        raise ValueError(f"Armstrong vote-method total differs: {result}")
    return result


def office_heading(line: str) -> tuple[str, str] | None:
    upper = line.upper()
    if upper.startswith("GOVERNOR/LIEUTENANT GOVERNOR"):
        return "Governor", ""
    if upper.startswith("REPRESENTATIVE IN CONGRESS"):
        match = re.search(r"(\d+)(?:ST|ND|RD|TH)?", upper)
        return ("U.S. House", match[1]) if match else None
    if upper.startswith("REPRESENTATIVE IN THE GENERAL ASSEMBLY"):
        match = re.search(r"(\d+)(?:ST|ND|RD|TH)?", upper)
        return ("State House", match[1]) if match else None
    return None


def read_armstrong() -> dict[str, dict[tuple[str, str], list[dict]]]:
    result = defaultdict(lambda: defaultdict(list))
    with ZipFile(SOURCE) as archive:
        if set(archive.namelist()) != {f"{i}.pdf" for i in range(1, 63)}:
            raise ValueError("Armstrong archive is missing a published precinct PDF")
        for number in range(1, 63):
            with pdfplumber.open(io.BytesIO(archive.read(f"{number}.pdf"))) as pdf:
                lines = "\n".join((page.extract_text() or "") for page in pdf.pages).splitlines()
            if "2026 General Election Official Results" not in lines or "November 03, 2026" not in lines:
                raise ValueError(f"Armstrong PDF {number} is not the 2026 official report")
            precinct_line = next((line for line in lines if line.startswith("Summary for: All Contests, ")), None)
            if not precinct_line:
                raise ValueError(f"Missing Armstrong precinct name in PDF {number}")
            precinct = precinct_line.removeprefix("Summary for: All Contests, ").split(", All Tabulators", 1)[0].strip()
            if precinct in result:
                raise ValueError(f"Duplicate Armstrong precinct: {precinct}")
            contests = result[precinct]
            current = None
            expected = None
            seen = set()
            def check_total() -> None:
                if current is not None and expected is not None:
                    actual = tuple(sum(row[key] for row in contests[current])
                                   for key in ("election_day", "mail", "provisional", "votes"))
                    if actual != expected:
                        raise ValueError(f"Armstrong contest total differs: {precinct} {current} {actual} {expected}")
            for line in lines:
                heading = office_heading(line)
                if heading:
                    check_total()
                    if heading in seen:
                        raise ValueError(f"Duplicate Armstrong contest: {precinct} {heading}")
                    current = heading
                    seen.add(heading)
                    expected = None
                    continue
                if current is None:
                    continue
                total = TOTAL.fullmatch(line)
                if total:
                    expected = numbers(total.groups())
                    continue
                candidate = BALLOT.fullmatch(line)
                if candidate:
                    name, party, *raw = candidate.groups()
                    election_day, mail, provisional, votes = numbers(tuple(raw))
                    if current[0] == "Governor":
                        name = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                    elif not name:
                        raise ValueError(f"Missing Armstrong candidate name: {precinct} {current}")
                    else:
                        name = name.title()
                    contests[current].append(dict(office=current[0], district=current[1], party=party,
                        candidate=name, votes=votes, election_day=election_day, mail=mail, provisional=provisional))
                    continue
                write_in = WRITE_IN.fullmatch(line) or UNRESOLVED.fullmatch(line)
                if write_in:
                    election_day, mail, provisional, votes = numbers(write_in.groups()[-4:])
                    if votes:
                        contests[current].append(dict(office=current[0], district=current[1], party="WRI",
                            candidate="Write-in", votes=votes, election_day=election_day, mail=mail, provisional=provisional))
            check_total()
            if ("Governor", "") not in seen or len(seen) < 3:
                raise ValueError(f"Armstrong precinct missing major contests: {precinct} {seen}")
    if len(result) != 62:
        raise ValueError(f"Expected 62 Armstrong precincts, found {len(result)}")
    governor = {party: sum(row["votes"] for contests in result.values()
                           for row in contests[("Governor", "")] if row["party"] == party)
                for party in ("DEM", "REP", "LIB")}
    if governor != {"DEM": 8146, "REP": 15427, "LIB": 427}:
        raise ValueError(f"Armstrong governor totals differ from certified state returns: {governor}")
    return result

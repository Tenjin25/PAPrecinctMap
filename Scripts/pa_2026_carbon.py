"""Read Carbon County's official 2026 general precinct matrix."""

from __future__ import annotations

import re
from pathlib import Path

import pdfplumber


PDF = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/carbon.pdf"


def read_column_pages(pdf, pages: tuple[int, ...], table_index: int, columns: tuple[int, ...]):
    result = {}
    county_total = None
    for page_index in pages:
        tables = pdf.pages[page_index].extract_tables()
        if len(tables) <= table_index:
            raise ValueError(f"Carbon page {page_index + 1} lacks vote table")
        for row in tables[table_index][1:]:
            name = re.sub(r"\s+", " ", row[0] or "").strip()
            if name == "Carbon County - Total":
                county_total = tuple(int(row[i].replace(",", "")) for i in columns)
            elif name and name not in {"CARBON COUNTY", "Carbon County", "Cumulative",
                                       "Cumulative - Total", "CARBON COUNTY - Total"}:
                if name in result:
                    raise ValueError(f"Duplicate Carbon precinct: {name}")
                result[name] = tuple(int(row[i].replace(",", "")) for i in columns)
    if len(result) != 51 or county_total is None:
        raise ValueError(f"Carbon table coverage incomplete: {pages}")
    if tuple(sum(values[i] for values in result.values()) for i in range(len(columns))) != county_total:
        raise ValueError(f"Carbon precinct totals differ from county matrix total: {pages}")
    return result


def read_carbon() -> dict[str, dict[tuple[str, str], list[dict]]]:
    with pdfplumber.open(PDF) as pdf:
        if len(pdf.pages) != 38 or "Official Results" not in (pdf.pages[0].extract_text() or ""):
            raise ValueError("Carbon report is not the 38 page official statement")
        governor_two = read_column_pages(pdf, (3, 6, 9), 1, (1, 3))
        governor_rest = read_column_pages(pdf, (4, 7, 10), 0, (1, 3))
        congress = read_column_pages(pdf, (12, 16, 20), 1, (1, 3, 5))
        house = read_column_pages(pdf, (24, 28, 32), 1, (1, 3, 5))
    if not (set(governor_two) == set(governor_rest) == set(congress) == set(house)):
        raise ValueError("Carbon contest precinct names differ")
    result = {}
    for precinct in governor_two:
        dem, rep = governor_two[precinct]
        lib, governor_total = governor_rest[precinct]
        cd_dem, cd_rep, cd_total = congress[precinct]
        hd_dem, hd_rep, hd_total = house[precinct]
        if any(value < 0 for value in (governor_total - dem - rep - lib,
                                       cd_total - cd_dem - cd_rep, hd_total - hd_dem - hd_rep)):
            raise ValueError(f"Negative Carbon write-in total: {precinct}")
        contests = {}
        for key, candidates in (
            (("Governor", ""), (("DEM", "Josh Shapiro", dem), ("REP", "Stacy Garrity", rep),
                                 ("LIB", "Ken Krawchuk", lib), ("WRI", "Write-in", governor_total - dem - rep - lib))),
            (("U.S. House", "7"), (("DEM", "Bob Brooks", cd_dem), ("REP", "Ryan Mackenzie", cd_rep),
                                     ("WRI", "Write-in", cd_total - cd_dem - cd_rep))),
            (("State House", "122"), (("DEM", "Christian Bartulovich", hd_dem), ("REP", "Doyle Heffley", hd_rep),
                                        ("WRI", "Write-in", hd_total - hd_dem - hd_rep))),
        ):
            contests[key] = [dict(office=key[0], district=key[1], party=party, candidate=candidate,
                                  votes=votes, election_day="", mail="", provisional="")
                             for party, candidate, votes in candidates]
        result[precinct] = contests
    return result

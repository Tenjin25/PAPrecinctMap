"""Visual transcription of Forest County's scanned official precinct report.

Each pair of source pages covers one precinct: governor on the first page,
US House 15 and State House 65 on the second. Values are (total, day, mail,
provisional), read from the county's 18-page official PDF.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from pypdf import PdfReader


PDF = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/forest.pdf"
SHA256 = "b42194c9e66bea585152c89235a8193deb871b56f2bd195678e6ef00fe47273d"
CHOICES = {
    ("Governor", ""): (("DEM", "Josh Shapiro"), ("REP", "Stacy Garrity"),
                       ("LIB", "Ken Krawchuk"), ("WRI", "Write-in")),
    ("U.S. House", "15"): (("DEM", "Ray Bilger"), ("REP", "Glenn GT Thompson"),
                            ("WRI", "Write-in")),
    ("State House", "65"): (("DEM", "Destiny Howard"), ("REP", "Kathy L Rapp"),
                             ("WRI", "Write-in")),
}
GOV, CD, HD = CHOICES
ZERO = (0, 0, 0, 0)
DATA = {
    "BARNETT TOWNSHIP": (171,
        ((49, 32, 15, 2), (115, 108, 7, 0), (7, 7, 0, 0), ZERO),
        ((37, 24, 11, 2), (132, 121, 11, 0), (2, 2, 0, 0)),
        ((38, 25, 11, 2), (133, 122, 11, 0), ZERO)),
    "GREEN TOWNSHIP": (164,
        ((57, 29, 28, 0), (105, 90, 15, 0), (2, 1, 1, 0), ZERO),
        ((50, 23, 27, 0), (114, 97, 17, 0), ZERO),
        ((47, 20, 27, 0), (114, 97, 17, 0), ZERO)),
    "HARMONY TOWNSHIP": (197,
        ((82, 54, 28, 0), (112, 106, 6, 0), (2, 2, 0, 0), ZERO),
        ((66, 46, 20, 0), (130, 116, 14, 0), ZERO),
        ((60, 42, 18, 0), (133, 117, 16, 0), ZERO)),
    "HICKORY TOWNSHIP": (177,
        ((70, 47, 23, 0), (106, 97, 9, 0), (1, 1, 0, 0), ZERO),
        ((62, 40, 22, 0), (115, 105, 10, 0), ZERO),
        ((59, 38, 21, 0), (118, 107, 11, 0), ZERO)),
    "HOWE TOWNSHIP": (73,
        ((30, 21, 8, 1), (40, 40, 0, 0), (2, 2, 0, 0), ZERO),
        ((26, 18, 7, 1), (47, 46, 1, 0), ZERO),
        ((25, 17, 7, 1), (48, 47, 1, 0), ZERO)),
    "JENKS TOWNSHIP": (478,
        ((169, 124, 45, 0), (293, 271, 22, 0), (13, 12, 1, 0), (1, 1, 0, 0)),
        ((144, 110, 34, 0), (331, 299, 32, 0), (1, 1, 0, 0)),
        ((122, 92, 30, 0), (352, 314, 38, 0), ZERO)),
    "KINGSLEY TOWNSHIP": (123,
        ((60, 43, 17, 0), (62, 55, 7, 0), (1, 1, 0, 0), ZERO),
        ((51, 35, 16, 0), (71, 63, 8, 0), (1, 1, 0, 0)),
        ((43, 29, 14, 0), (80, 70, 10, 0), ZERO)),
    "TIONESTA TOWNSHIP": (309,
        ((108, 80, 26, 2), (192, 181, 11, 0), (8, 5, 3, 0), ZERO),
        ((95, 72, 22, 1), (212, 193, 18, 1), ZERO),
        ((84, 64, 20, 0), (223, 202, 19, 2), ZERO)),
    "TIONESTA BOROUGH": (194,
        ((93, 68, 25, 0), (98, 81, 17, 0), (1, 1, 0, 0), ZERO),
        ((74, 54, 20, 0), (120, 97, 23, 0), ZERO),
        ((62, 46, 16, 0), (127, 103, 24, 0), ZERO)),
}


def read_forest() -> dict[str, dict[tuple[str, str], list[dict]]]:
    if hashlib.sha256(PDF.read_bytes()).hexdigest() != SHA256 or len(PdfReader(PDF).pages) != 18:
        raise ValueError("Forest source PDF changed since visual transcription")
    if len(DATA) != 9 or sum(info[0] for info in DATA.values()) != 1886:
        raise ValueError("Forest precinct coverage differs from official report")
    result = {}
    for precinct, (ballots, governor, congress, house) in DATA.items():
        contests = {}
        for key, values in ((GOV, governor), (CD, congress), (HD, house)):
            if len(values) != len(CHOICES[key]):
                raise ValueError(f"Missing Forest candidate: {precinct} {key}")
            rows = []
            for (party, candidate), (votes, day, mail, provisional) in zip(CHOICES[key], values):
                if votes != day + mail + provisional:
                    raise ValueError(f"Forest vote split mismatch: {precinct} {key} {party}")
                rows.append(dict(office=key[0], district=key[1], party=party, candidate=candidate,
                                 votes=votes, election_day=day, mail=mail, provisional=provisional))
            if sum(row["votes"] for row in rows) > ballots:
                raise ValueError(f"Forest contest exceeds ballots: {precinct} {key}")
            contests[key] = rows
        result[precinct] = contests
    for party, expected in (("DEM", 718), ("REP", 1123), ("LIB", 37)):
        if sum(row["votes"] for contests in result.values() for row in contests[GOV]
               if row["party"] == party) != expected:
            raise ValueError(f"Forest governor {party} total differs from certified county total")
    return result

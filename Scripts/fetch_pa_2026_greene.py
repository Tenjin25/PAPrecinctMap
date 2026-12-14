"""Snapshot Greene County's official 2026 election pages for reproducible imports."""

import re
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://greenecountypa.gov/Elections/Default.aspx?Election=30069&PageLayout="
OUT = Path(__file__).resolve().parents[1] / "data/source_reports/2026_general/greene.zip"


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(request, timeout=30).read()


def main():
    index = fetch(BASE + "PRECINCTS")
    if b"Official Results" not in index or b"precincts reporting" not in index:
        raise ValueError("Greene precinct index is not official or complete")
    ids = sorted(set(re.findall(rb"PageLayout=BYPRECINCT&Election=30069&amp;Precinct=(\d+)", index)))
    if len(ids) != 42:
        raise ValueError(f"Expected 42 Greene precincts, found {len(ids)}")
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("precincts.html", index)
        summary = fetch(BASE + "SUMMARY")
        if b"Official Results" not in summary:
            raise ValueError("Greene summary is not official")
        archive.writestr("summary.html", summary)
        for number, precinct_id in enumerate(ids, 1):
            page = fetch(BASE + "BYPRECINCT&Precinct=" + precinct_id.decode())
            if b"Official Results" not in page:
                raise ValueError(f"Greene precinct {precinct_id!r} is not official")
            archive.writestr(f"precinct_{precinct_id.decode()}.html", page)
            if number % 10 == 0:
                print(f"Fetched {number}/42 Greene precincts", flush=True)
    print(OUT)


if __name__ == "__main__":
    main()

# 2026 district aggregation trial

Run `python Scripts/aggregate_pa_2026_districts.py` from the repository root.

`governor_district_rollup.json` sums the 2026 official precinct governor votes by congressional, state House, and state Senate district. It uses the district printed on a 2026 precinct race first, then an unambiguous 2024 or 2022 precinct assignment, then a current VTD that lies wholly within one district. Certified governor county totals fill Bradford, Clarion, Columbia, McKean, Sullivan, and Wyoming where each county lies wholly within the district. Bradford is split between state House districts 68 and 110, so its county total is excluded from both House totals.

The JSON retains unresolved precincts and their votes. A precinct with multiple explicit district labels stays unresolved; its governor vote cannot be split exactly from the available returns. The governor rollups are therefore provisional for affected districts. In particular, some split precincts touch congressional districts 9 and 15 even after the six whole-county contributions are added.

`district_race_precinct_totals.csv` sums candidate votes from the verified 61-county precinct CSV. Its `coverage` field marks every row as a subset. It does not include countywide congressional or legislative race totals for the six counties that lack verified precinct reports.

Run `python Scripts/estimate_pa_2026_district_blocks.py` after the first script to produce `governor_district_block_estimate.json`. This adds an **estimate** for unresolved precincts only when the current VTD has a unique 2020 VTD reference and its 2020 Census blocks agree with the districts named in the 2026 race. Votes are divided by 2020 block voting-age population, with integer remainders assigned deterministically. Bradford's certified county governor total is also divided between House 68 and 110 by county block voting-age population. The file retains precincts that fail those checks, and the estimated contributions are listed separately. These are geographic estimates, not certified district vote totals; current VTD boundaries may be stale for 2026.

The OpenElections-style precinct file remains `data/Openelections/2026/20261103__pa__general__precinct_official.csv`, with the same `county,precinct,office,district,party,candidate,votes,election_day,mail,provisional` columns as the 2022 and 2024 files. Countywide fallback votes are kept out of that file because they are not precinct returns.

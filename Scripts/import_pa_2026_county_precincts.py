#!/usr/bin/env python3
"""Extract verified 2026 governor precinct returns from county reports.

These are county-published official reports, not the eventual Pennsylvania bulk file.
Only exact, unambiguous normalized precinct names are assigned to map geometry.
Unmatched names remain in the CSV and are listed in the audit output.
"""

from __future__ import annotations

import csv
import html
import json
import re
from collections import defaultdict
from pathlib import Path

import pdfplumber
from pa_2026_philadelphia import load_philadelphia
from pa_2026_armstrong import read_armstrong
from pa_2026_dauphin import read_dauphin
from pa_2026_bucks import read_bucks
from pa_2026_beaver import read_beaver
from pa_2026_clarity import read_clarity
from pa_2026_crawford import read_crawford
from pa_2026_erie import read_erie
from pa_2026_lehigh import read_lehigh
from pa_2026_montgomery import read_montgomery
from pa_2026_washington import read_washington
from pa_2026_westmoreland import read_westmoreland
from pa_2026_venango import read_venango
from pa_2026_bedford import read_bedford
from pa_2026_blair import read_blair
from pa_2026_huntingdon import read_huntingdon
from pa_2026_cambria import read_cambria
from pa_2026_elk import read_elk
from pa_2026_greene import read_greene
from pa_2026_centre import read_centre
from pa_2026_montour_juniata import read_juniata, read_montour
from pa_2026_tioga import read_tioga
from pa_2026_perry import read_perry
from pa_2026_clearfield import read_clearfield
from pa_2026_warren import read_warren
from pa_2026_cumberland import read_cumberland
from pa_2026_lancaster import read_lancaster
from pa_2026_clinton import read_clinton
from pa_2026_jefferson import read_jefferson
from pa_2026_schuylkill import read_schuylkill
from pa_2026_lackawanna import read_lackawanna
from pa_2026_northumberland import read_northumberland
from pa_2026_wayne import read_wayne
from pa_2026_butler import read_butler
from pa_2026_cameron import read_cameron
from pa_2026_union import read_union
from pa_2026_fulton import read_fulton
from pa_2026_carbon import read_carbon
from pa_2026_forest import read_forest


ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = ROOT / "data" / "source_reports" / "2026_general"
OUT = ROOT / "data" / "Openelections" / "2026" / "20261103__pa__general__precinct_county_official.csv"
AUDIT = ROOT / "data" / "pa_2026_county_precinct_audit.json"
MANIFEST = ROOT / "data" / "precinct_returns_manifest.json"
SOURCES = {
    "ADAMS": "https://www.adamscountypa.gov/getmedia/0999a217-97b2-477c-ad02-1383ab2d17a5/PrecinctSummary2026General.pdf",
    "ALLEGHENY": "https://results.enr.clarityelections.com/PA/Allegheny/127287/387389/reports/detailtxt.zip",
    "ARMSTRONG": "https://co.armstrong.pa.us/index.php/county-government-m/elections-voters-registration-m/election-results-m-evr/election-results-official-depart-m",
    "BERKS": "https://www.berkspa.gov/getmedia/f2dde727-efd0-4e9e-b86f-ce73da4d7e05/GE2026-Precinct-Report.pdf",
    "BEAVER": "https://results.enr.clarityelections.com/PA/Beaver/127285/387324/reports/detailtxt.zip",
    "BEDFORD": "https://www.bedfordcountypa.org/Certified%20Statement%20Of%20Votes%20Cast.pdf?t=202612020804260",
    "BLAIR": "https://www.blaircountypa.gov/getmedia/e75d66fc-f7d6-481c-98bf-ebb70c525873/Official-Precinct-Summary-Results-Report.pdf",
    "BUCKS": "https://www.buckscounty.gov/DocumentCenter/View/29341/2026-General-Election-Certified-Returns---Precinct-Totals-PDF?bidId=",
    "CAMBRIA": "https://results.enr.clarityelections.com/PA/Cambria/127572/386147/reports/detailtxt.zip",
    "CENTRE": "https://centrecountypa.gov/DocumentCenter/View/45244/Final-Official-Precinct-Results",
    "CHESTER": "https://www.chesco.org/DocumentCenter/View/86455/CHESTER_2026-GENERAL_OFFICIAL-PRECINCT-RESULTS?bidId=",
    "CLEARFIELD": "https://clearfieldcountypa.gov/DocumentCenter/View/1202/Precinct-Summary",
    "CLINTON": "https://www.clintoncountypa.gov/departments/voter-registration/county-map-election-results",
    "JEFFERSON": "https://www.jeffersoncountypa.gov/departments/commissioners/election-info/election-results/",
    "LUZERNE": "https://results.enr.clarityelections.com/PA/Luzerne/127566/386604/reports/detailtxt.zip",
    "LACKAWANNA": "https://www.lackawannacounty.org/Document_center/Department/Elections/G26.PCT.CERT.pdf?t=202611230945520",
    "NORTHUMBERLAND": "https://www.northumberlandcountypa.gov/htdocs/wp-content/uploads/documents/elections/2026_1103_official/precinct.pdf",
    "WAYNE": "https://www.waynecountypa.gov/DocumentCenter/View/8661/Statement-of-Votes-Cast-by-Precincts-for-NOVEMBER_3_2026_GENERALELECTION_bdfx-35",
    "BUTLER": "https://www.butlercountypa.gov/812/Current-Election-Returns",
    "CAMERON": "https://cms8.revize.com/revize/cameronpa/2026%20OFFICIAL%20RESULTS%20BY%20PRECINCT%20BY%20GROUP.pdf?t=202611231459160",
    "UNION": "https://sites.google.com/unionco.org/unioncoelections/election-information/election-results-by-precinct",
    "FULTON": "https://www.co.fulton.pa.us/files/elections/results/2026b%20General%20Certified%20Results.pdf",
    "CARBON": "https://cms5.revize.com/revize/carboncounty/Document%20Center/Service/Elections%20Voter%20Registration/2026%20General%20ELection%20Nov/StatementOfVotesCastRPT%20OFFICIAL.pdf?t=202611200948110",
    "FOREST": "https://cms6.revize.com/revize/forestcounty/departments/docs/Official%20Precinct%20Report.pdf?t=202611190917130",
    "DELAWARE": "https://results.enr.clarityelections.com/PA/Delaware/127482/386736/reports/detailtxt.zip",
    "PIKE": "https://results.enr.clarityelections.com/PA/Pike/127581/386913/reports/detailtxt.zip",
    "SCHUYLKILL": "https://www.schuylkillcountypa.gov/departments/election_bureau/election_results.php",
    "CRAWFORD": "https://results.enr.clarityelections.com/PA/Crawford/127288/387333/reports/detailtxt.zip",
    "CUMBERLAND": "https://www.cumberlandcountypa.gov/DocumentCenter/View/54411/Official-Precinct-Results?bidId=",
    "LANCASTER": "https://electionresults.lancastercountypa.gov/results/public/lancaster-county-pa/elections/2026GeneralElection/reports",
    "DAUPHIN": "https://elections.dauphincounty.gov/PreceinctByBallot?key=42&race=GOVERNOR+AND+LT+GOVERNOR",
    "ELK": "https://countyofelkpa.gov/wp-content/uploads/2026M_Precinct.pdf",
    "GREENE": "https://greenecountypa.gov/Elections/Default.aspx?Election=30069&PageLayout=PRECINCTS",
    "ERIE": "https://www.eriecountycouncilpa.gov/uploads/modules/resources/049083_2026_general_election_results_by_precinct.xlsx",
    "FAYETTE": "https://results.enr.clarityelections.com/PA/Fayette/127583/387448/reports/detailtxt.zip",
    "FRANKLIN": "https://lfweb.franklincountypa.gov/Election%20Results/PrecinctDetail.pdf",
    "HUNTINGDON": "https://www.huntingdoncountypa.gov/getmedia/6a63a8a6-f077-4dbe-90c8-71f8df50c6ae/2026-FINAL-Precinct-Summary.pdf",
    "INDIANA": "https://www.indianacountypa.gov/wp-content/uploads/2026-GENERAL-PRECINCT-SUMMARY.pdf",
    "JUNIATA": "https://www.juniatacountypa.gov/DocumentCenter/View/571/2026-General-Election-Official-Precinct-results-PDF",
    "LAWRENCE": "https://www.lawrencecountypa.gov/getmedia/99327a61-5f14-4ab3-a690-cbc1884ef242/2026-General-Election-Official-Precinct-Report.pdf",
    "LEHIGH": "https://www.livevoterturnout.com/ENR/lehighpaenr/13/Precincts_13.csv",
    "LEBANON": "https://www.lebanoncountypa.gov/getmedia/2814004b-ba3a-4a28-b8de-b08595f5059e/2026-General-FINAL-PRECINCT-SUMMARY-WITH-WRITE-INS_2.pdf",
    "LYCOMING": "https://lycomingcountypa.gov/Documents/Government/Departments/Voter%20Services/PreviousResults/2026GEPrecinct.pdf?t=202611121357080",
    "MERCER": "https://www.mercercountypa.gov/election/Election.Results/2026/GENERAL/Precinct.pdf",
    "MIFFLIN": "https://mifflincountypa.gov/getmedia/2469c096-4771-4df5-83ec-1472c5d6aefa/2026-November-General-Election-Official-Precinct-Results",
    "MONROE": "https://agencies2.monroecountypa.gov/ElectionResults/Contest?ct=GOVERNOR+AND+LIEUTENANT+GOVERNOR&id=10",
    "MONTGOMERY": "https://assets.montgomerycountypa.gov/files/2026-11/StatementOfVotesCastRPT%206%20%281%29.pdf",
    "MONTOUR": "https://www.montourcounty.gov/getmedia/4988367e-9ba1-4500-a202-6fa93ddf668a/Official-Results-Precinct-Summary-03-November-2026.pdf",
    "NORTHAMPTON": "https://www.norcopa.gov/corecode/uploads/document6/uploaded_pdfs/corecode/GE26%20Precinct%20Level%20Summary%20Results_2938.pdf",
    "PHILADELPHIA": "https://vote.phila.gov/media/26_General_Totals.xlsx",
    "PERRY": "https://perryco.org/wp-content/uploads/2026/11/Official-Precinct-by-Precinct-Report.pdf",
    "POTTER": "https://pottercountypa.gov/Documents/Departments/Voter%20Registration%20and%20Elections/2026/Results/Potter_OfficialResults_Precinct.pdf?t=202611171456210",
    "SUSQUEHANNA": "https://susqco.com/getmedia/d90196d5-9afb-4774-a131-fad9b0bd961b/2026-General-Official-Precinct-Report.pdf",
    "TIOGA": "https://www.tiogacountypa.us/getmedia/89deb223-31ad-4a42-a464-e27b6b77eef0/2026-November-Official-Results.pdf",
    "SOMERSET": "https://www.co.somerset.pa.us/files/voter_files/ElectionResultsUpload/Precient%20by%20Precient%20Report.pdf",
    "SNYDER": "https://www.snydercounty.org/wp-content/uploads/2026/11/Official-Precinct-Summary.pdf",
    "WASHINGTON": "https://cms.washingtoncopa.gov/uploads/2026_Election_Precinct_Summary_Official_d9293c21ae.pdf",
    "VENANGO": "https://www.venangocountypa.gov/Documents/Government/Voters%20and%20Elections/Election%20Results%20Archive/2026%20General%20Official%20precinct%20Results.pdf?t=202611201059060",
    "WARREN": "https://www.warrencountypa.gov/DocumentCenter/View/4048/Precinct-Level-Results-2026-General-Election",
    "WESTMORELAND": "https://results.enr.clarityelections.com/PA/Westmoreland/127568/387422/reports/detailtxt.zip",
    "YORK": "https://results.enr.clarityelections.com/PA/York/127397/387266/reports/detailtxt.zip",
}
FIELDNAMES = ["county", "precinct", "office", "district", "party", "candidate", "votes", "election_day", "mail", "provisional"]
FAYETTE_SAFE_MUNICIPALITIES = {
    "BELLE VERNON", "BULLSKIN", "DAWSON", "EVERSON", "FAIRCHANCE", "FAYETTE",
    "FRANKLIN", "HENRY CLAY", "LOWER TYRONE", "MARKLEYSBURG", "NEWELL",
    "OHIOPYLE", "PERRYOPOLIS", "POINT MARION", "SMITHFIELD",
    "SOUTH CONNELLSVILLE", "SOUTH UNION", "SPRINGFIELD", "STEWART", "VANDERBILT",
}
CRAWFORD_EXACT = {
    "MEADVILLE 1-1": "CRAWFORD - 039210",
    "MEADVILLE 1-2": "CRAWFORD - 039220",
    "MEADVILLE 2-1": "CRAWFORD - 039230",
    "MEADVILLE 2-2": "CRAWFORD - 039240",
    "MEADVILLE 2-3": "CRAWFORD - 039250",
    "VENANGO BORO": "CRAWFORD - 039580",
    "WOODCOCK BORO": "CRAWFORD - 039670",
}
BEDFORD_EXACT = {
    "HOPEWELL BOROUGH": "BEDFORD - 009160",
    "WOODBURY BOROUGH": "BEDFORD - 009420",
    # Source code 3003 identifies the third Southampton district; the map
    # also contains a distinct South Hampton VTD 01.
    "SOUTHAMPTON TOWNSHIP": "BEDFORD - 009360",
}
CANDIDATE = re.compile(r"^(DEM|REP|LIB) (.+?) ([\d,]+)(?: \d+(?:\.\d+)?%)? ([\d,]+) ([\d,]+) ([\d,]+)$")


def norm(value: str) -> str:
    value = value.upper().replace("&", " AND ")
    value = re.sub(r"\b(1ST|FIRST)\b", "1", value)
    value = re.sub(r"\b(2ND|SECOND)\b", "2", value)
    value = re.sub(r"\b(3RD|THIRD)\b", "3", value)
    value = re.sub(r"\b(\d+)(?:TH|ST|ND|RD)\b", r"\1", value)
    value = re.sub(r"\b(E|W|N|S)\b", lambda m: {"E": "EAST", "W": "WEST", "N": "NORTH", "S": "SOUTH"}[m.group()], value)
    value = re.sub(r"\bBOROUGH OF\b", "", value)
    value = re.sub(r"\b(TOWNSHIP|TWP|BOROUGH|BORO)\b", "", value)
    value = re.sub(r"\b(WARD|WD)\b", "WD", value)
    value = re.sub(r"\b(ED)\b", "", value)
    value = re.sub(r"\b(PRECINCT|PCT|DIST|VTD)\b", "", value)
    value = re.sub(r"\b0+(\d+)\b", r"\1", value)
    return re.sub(r"[^A-Z0-9]+", " ", value).strip()


ORDINALS = {"FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4", "FIFTH": "5", "SIXTH": "6", "SEVENTH": "7", "EIGHTH": "8", "NINTH": "9", "TENTH": "10"}
CARDINALS = {"ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4", "FIVE": "5", "SIX": "6", "SEVEN": "7", "EIGHT": "8", "NINE": "9", "TEN": "10"}


def source_norm(county: str, name: str) -> str:
    value = name.upper()
    if county == "WAYNE":
        value = value.replace("MOUNT PLEASANT", "MT PLEASANT")
    if county == "LACKAWANNA":
        match = re.fullmatch(r"(.+?) W-(\d{2}) P-([A-Z0-9-]+)", value)
        if not match:
            raise ValueError(f"Unexpected Lackawanna precinct label: {name}")
        place, ward, precinct = match.groups()
        value = place
        if ward != "00":
            value += f" WD {int(ward)}"
        if precinct != "00":
            value += " " + {"NE": "NORTHEAST", "NW": "NORTHWEST", "SO": "SOUTH"}.get(precinct, str(int(precinct)) if precinct.isdigit() else precinct)
    if county == "NORTHUMBERLAND":
        value = re.sub(r"^(COAL TOWNSHIP|SHAMOKIN CITY) (\d+)(?:-(\d+))?$",
                       lambda m: m[1].split()[0] + f" WD {m[2]}" + (f" {m[3]}" if m[3] else ""), value)
    if county == "SCHUYLKILL":
        value = re.sub(r"^\d{3}\s+", "", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH)\b", r"\1", value)
        value = re.sub(r"\bBOROUGH\b", "", value)
        value = re.sub(r"\bTOWNSHIP\b", "TWP", value)
        value = re.sub(r"\b(\d+) WARD\b", r"WD \1", value)
    if county == "MONTOUR":
        value = re.sub(r"^DANVILLE BOROUGH - (FIRST|SECOND|THIRD|FOURTH) WARD$",
                       lambda match: "DANVILLE " + {"FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4"}[match[1]], value)
        value = re.sub(r"^MAHONING TOWNSHIP (I|II)$", lambda match: "MAHONING " + {"I": "1", "II": "2"}[match[1]], value)
    if county == "JUNIATA":
        value = {"TUSCARORA TWP_E. WATERFORD": "TUSCARORA EAST WATERFORD",
                 "TUSCARORA TOWNSHIP_TUSC": "TUSCARORA"}.get(value, value)
    if county == "BEDFORD":
        value = re.sub(r"^BEDFORD BOROUGH (EAST|WEST) WARD$", r"BEDFORD WD \1", value)
        value = re.sub(r"^BEDFORD TOWNSHIP NO (\d+)$", r"BEDFORD TWP VTD 0\1", value)
    if county == "BLAIR":
        value = re.sub(r"^ALTOONA (\d+)(?: DIV (\d+))?$",
                       lambda m: f"ALTOONA WD {m[1]}" + (f" PCT {m[2]}" if m[2] else ""), value)
        value = re.sub(r"^(HOLLIDAYSBURG|TYRONE) BOR (\d+)$", r"\1 WD \2", value)
        value = re.sub(r"^ROARING SPRING BOR (\d+)$", r"ROARING SPRING PCT \1", value)
        value = re.sub(r"^MARTINSBURG BOR (\d+)$", r"MARTINSBURG DIST \1", value)
        value = re.sub(r"\bBOR\b", "BORO", value)
    if county == "HUNTINGDON":
        value = re.sub(r"^HUNTINGDON (\d+)$", r"HUNTINGDON WD \1", value)
        value = re.sub(r"^MOUNT UNION (\d+)$", r"MT. UNION WD \1", value)
        value = value.replace("SHIRLEY/MOUNT UNION", "SHIRLEY TWP DIST MT. UNION")
        value = value.replace("SHIRLEY/VALLEY POINT", "SHIRLEY TWP DIST VALLEY PT.")
        if value == "BROAD TOP":
            value = "BROAD TOP CITY"
    if county == "CAMBRIA":
        value = re.sub(r"\bBOROUGH\b", "", value)
        value = re.sub(r"\s+", " ", value).strip()
        value = re.sub(r"\bNO\.?\s*(\d+)\b", r"VTD \1", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) WARD\b", r"WD \1", value)
        value = re.sub(r"\bWARD (\d+)\b", r"VTD \1", value)
        value = re.sub(r"^(LILLY|PATTON|PORTAGE|NANTY GLO) -?\s*WD (\d+)$", r"\1 WD \2", value)
        value = re.sub(r"^EBENSBURG - (CENTER|EAST|WEST)$", r"EBENSBURG WD \1", value)
        value = re.sub(r"^ADAMS TOWNSHIP - GRAMLINGTOWN$", "ADAMS TWP VTD GRAMLINGTON", value)
        value = re.sub(r"^ADAMS TOWNSHIP - (DUNLO|ST\. MICHAEL)$", r"ADAMS TWP VTD \1", value)
        value = re.sub(r"^RICHLAND TOWNSHIP VTD (\d+)$", r"RICHLAND TWP VTD \1", value)
        value = re.sub(r"^JOHNSTOWN (SEVENTEENTH|EIGHTEENTH|NINETEENTH|TWENTIETH|TWENTY-FIRST|SEVENTH|EIGHTH) WARD(?: VTD (\d+))?$",
                       lambda m: "JOHNSTOWN WD " + {"SEVENTH": "07", "EIGHTH": "08", "SEVENTEENTH": "17", "EIGHTEENTH": "18", "NINETEENTH": "19", "TWENTIETH": "20", "TWENTY-FIRST": "21"}[m[1]] + (f" ED {m[2]}" if m[2] else ""), value)
        value = value.replace("JOHNSTOWN CAMBRIA CITY", "JOHNSTOWN WD CAMBRIA CITY")
        value = value.replace("JOHNSTOWN CENTER TOWN", "JOHNSTOWN WD CENTER TOWN ED 01")
        value = value.replace("JOHNSTOWN OLD CONEMAUGH WOODVALE", "JOHNSTOWN WD OLD CONEMAUGH")
    if county == "ELK":
        value = {"BENEZETTE": "BENEZETT TWP", "HIGHLAND": "HIGHLAND TWP VTD HIGHLAND",
                 "JAMES CITY": "HIGHLAND TWP VTD JAMES CITY", "LAMONT": "JONES TWP VTD LAMONT",
                 "WILCOX": "JONES TWP VTD WILCOX"}.get(value, value)
        value = re.sub(r"^(NORTH|SOUTH) RIDGWAY TWP$", r"RIDGWAY TWP VTD \1", value)
        value = re.sub(r"^(RIDGWAY|ST MARYS) (\d+)(?:ST|ND|RD|TH)$", r"\1 WD \2", value)
    if county == "GREENE":
        value = value.replace("GREENETOWNSHIP", "GREENE TWP")
        value = value.replace("TOWNSHIP", "TWP").replace("TWNSHIP", "TWP").replace("TOWNHIP", "TWP")
        value = re.sub(r"^WAYNESBURG BOROUGH #(\d+)$", r"WAYNESBURG WD \1", value)
    if county == "VENANGO":
        value = value.replace("SUGARCREEK", "SUGAR CREEK").replace("OILCREEK", "OIL CREEK")
    if county == "WESTMORELAND":
        value = re.sub(r"^(ALLEGHENY TOWNSHIP) #(\d+) .+$", r"\1 \2", value)
        value = re.sub(r"^(HEMPFIELD TOWNSHIP) #\d+ ", r"\1 ", value)
        value = re.sub(r"^(ARNOLD|GREENSBURG|JEANNETTE|LOWER BURRELL|MONESSEN|NEW KENSINGTON|NORTH HUNTINGDON TOWNSHIP|PENN TOWNSHIP) (\d+)-(\d+)$", r"\1 WD \2 \3", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) WARD\b", r"WD \1", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) DISTRICT\b", r"\1", value)
        value = re.sub(r"\b(NO|DISTRICT) (\d+)\b", r"\2", value)
        value = value.replace("WENDEL-HERMINIE", "WENDEL-HERM").replace("WEAVER'S", "WEAVERS")
        value = value.replace("LAUGHLINTOWN", "LAUGHLINSTOWN").replace("HECLA", "HECCLA")
        value = value.replace("OAKLAND CROSS ROADS", "OAKLAND X ROADS")
        value = value.replace("WESTMORELAND HOMESTEADS", "WESTMORELAND")
        value = value.replace("LINCOLN HEIGHTS EAST", "LINCOLN HEIGHTS")
    if county == "ARMSTRONG":
        value = value.replace("KISKI TOWNSHIP", "KISKIMINETAS TWP")
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) WARD\b", r"WD \1", value)
        value = re.sub(r"^(KITTANNING BOROUGH|PARKER CITY)-", r"\1 ", value)
        value = re.sub(r"^(COWANSHANNOCK|EAST FRANKLIN|MANOR|NORTH BUFFALO|SOUTH BUFFALO|PARKS) TOWNSHIP-(EAST|WEST|NORTH|SOUTH)\b",
                       lambda m: f"{m[1]} TWP VTD " + {"EAST": "EASTERN", "WEST": "WESTERN", "NORTH": "NORTHERN", "SOUTH": "SOUTHERN"}[m[2]], value)
        value = re.sub(r"^(KISKIMINETAS TWP)-(HORRELL|SPRING CHURCH|ORCHARD HILLS NORTH|ORCHARD HILLS SOUTH)$",
                       lambda m: f"{m[1]} VTD " + m[2].replace("ORCHARD HILLS", "ORCH.HILLS-"), value)
        value = value.replace("SOUTHERN #", "SOUTHERN ")
    if county == "FAYETTE":
        value = re.sub(r"\s*-?\s*\d{2}-\d{2}$", "", value)
        value = re.sub(r"^(BROWNSVILLE BOROUGH|CONNELLSVILLE CITY|UNIONTOWN CITY) (\d+)$", lambda m: f"{m[1].split()[0]} WD {m[2]}", value)
    if county == "ALLEGHENY":
        for short, full in {"BR": "BORO", "TP": "TWP", "HL": "HILLS", "PK": "PARK", "HTS": "HEIGHTS", "VILL": "VILLAGE", "UP": "UPPER"}.items():
            value = re.sub(rf"\b{short}\b", full, value)
        value = value.replace("MCCANDLESS", "MC CANDLESS").replace("MCKEESPORT", "MC KEESPORT")
        value = value.replace("MCKEES ROCKS", "MC KEES ROCKS")
        value = value.replace("GLEN OSBORNE", "OSBORNE")
    if county == "YORK":
        value = re.sub(r"^YORK CITY (\d+)(?:-(\d+))?$", lambda m: f"YORK WD {m[1]}" + (f" PCT {m[2]}" if m[2] else ""), value)
        value = re.sub(r"^YORK TOWNSHIP (\d+)-(\d+)$", r"YORK TWP WD \1 PCT \2", value)
        value = re.sub(r"^(SPRING GARDEN TOWNSHIP|HANOVER BOROUGH|WRIGHTSVILLE BOROUGH) (\d+)$", r"\1 WD \2", value)
    if county == "BEAVER":
        value = re.sub(r"^(BEAVER|MONACA|NEW BRIGHTON|ROCHESTER) BOROUGH (\d+)$", r"\1 WD \2", value)
        value = re.sub(r"^BEAVER WD 3$", "BEAVER WD 3 ED 1", value)
    if county == "ADAMS":
        value = value.replace("MCSHERRYSTOWN", "MC SHERRYSTOWN")
        value = re.sub(r"^LITTLESTOWN (\d+)$", r"LITTLESTOWN WD \1", value)
    if county == "LEHIGH":
        value = re.sub(r"-\s*\d{4}$", "", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) WARD\b", r"WD \1", value)
        value = value.replace("DISTRICT", "DIST")
        value = re.sub(r"^(UPPER MILFORD|WASHINGTON) (EAST|WEST|SOUTH)$",
                       lambda m: f"{m[1]} DIST " + {"EAST": "EASTERN", "WEST": "WESTERN", "SOUTH": "SOUTHERN"}[m[2]], value)
    if county == "MONTGOMERY":
        value = re.sub(r"^(ABINGTON|HORSHAM|LOWER MERION|LIMERICK) (\d+)(?:-(\d+))?$",
                       lambda m: f"{m[1]} WD {m[2]}" + (f" DIST {m[3]}" if m[3] else ""), value)
    if county in {"BUCKS", "ERIE"}:
        value = value.replace("DISTRICT", "DIST")
    if county == "BUCKS":
        value = re.sub(r"^(BRISTOL TWP|FALLS TWP|DOYLESTOWN BOROUGH) (\d+)-(\d+)$", r"\1 WD \2 DIST \3", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) WARD\b", r"WD \1", value)
        value = re.sub(r"\b(PERKASIE|QUAKERTOWN|NEWTOWN) BOROUGH WD (\d+)\b", r"\1 DIST \2", value)
    if county == "ERIE":
        value = re.sub(r"\bBOR\b", "BORO", value)
    if county == "DAUPHIN":
        value = re.sub(r"^CITY--", "HARRISBURG--", value)
        value = re.sub(r"--(\d+)(?:ST|ND|RD|TH) WARD, (\d+)(?:ST|ND|RD|TH) PRECINCT", r" WD \1 DIST \2", value)
        value = re.sub(r"--(\d+)(?:ST|ND|RD|TH) WARD", r" WD \1", value)
        value = re.sub(r"\b(PENBROOK|ROYALTON) BOROUGH WD (\d+)\b", r"\1 DIST \2", value)
    if county == "SNYDER":
        value = value.replace("MCCLURE", "MC CLURE")
    if county == "PHILADELPHIA" and re.fullmatch(r"\d{2}-\d{2}", name):
        value = f"PHILADELPHIA WD {name[:2]} PCT {name[3:]}"
    if county == "NORTHAMPTON":
        value = re.sub(r"^\d{6}-\d+\s+", "", value)
        value = re.sub(r"\b(\d+)(?:ST|ND|RD|TH) WARD\b", r"WD \1", value)
        value = re.sub(r"\b(BETHLEHEM|EASTON) (\d+)-(\d+)\b", r"\1 WD \2 DIST \3", value)
        value = re.sub(r"\bBETHLEHEM (\d+)-(NORTH|SOUTH)\b", r"BETHLEHEM WD \1 ED \2", value)
        value = re.sub(r"\bBETHLEHEM (\d+) (EAST|WEST)\b", r"BETHLEHEM WD \1 ED \2", value)
        value = re.sub(r"\b(BETHLEHEM|EASTON) (\d+)\b", r"\1 WD \2", value)
        value = re.sub(r"\bTWSP (\d+)-(\d+)\b", r"TWSP WD \1 DIST \2", value)
        value = re.sub(r"\bTWSP #(\d+)\b", r"TWSP DIST \1", value)
    if county == "MONROE":
        for word, number in {**CARDINALS, **ORDINALS}.items():
            value = re.sub(rf"\b{word}\b", number, value)
        value = re.sub(r"\b(\d+) WARD\b", r"WARD \1", value)
        value = value.replace("MOUNT POCONO", "MT POCONO")
        value = re.sub(r"\bNORTHERN\b", "NORTH", value)
        value = re.sub(r"\bSOUTHERN\b", "SOUTH", value)
        value = re.sub(r"\bEASTERN\b", "EAST", value)
        value = re.sub(r"\bWESTERN\b", "WEST", value)
        value = value.replace("EAST STROUDSBURG WARD", "EAST STROUDSBURG DIST")
    if county == "CHESTER":
        value = re.sub(r"^\d{3}\s+", "", value)
    if county == "LEBANON":
        value = re.sub(r"^\d+[A-Z]?\s+", "", value)
        for word, number in ORDINALS.items():
            value = re.sub(rf"\b{word}\b", number, value)
        value = re.sub(r"\bLEBANON (\d+) WARD\b", r"LEBANON WD \1", value)
        value = value.replace("MOUNT GRETNA", "MT GRETNA")
    if county in {"BERKS", "CUMBERLAND", "LAWRENCE"}:
        value = re.sub(r"\b(READING|CARLISLE|NEW CASTLE|ELLWOOD CITY)(?: BORO)? (\d+)-(\d+)\b", r"\1 WD \2 PCT \3", value)
        value = re.sub(r"\b(READING|CARLISLE|NEW CASTLE|ELLWOOD CITY)(?: BORO)? (\d+)\b", r"\1 WD \2", value)
    if county == "CUMBERLAND":
        value = re.sub(r"^(MECHANICSBURG|NEW CUMBERLAND) (\d+)-(\d+)$", r"\1 WD \2 PCT \3", value)
        value = re.sub(r"^MECHANICSBURG (\d+)$", r"MECHANICSBURG WD \1", value)
        value = re.sub(r"^(NEWVILLE|SHIPPENSBURG) (NORTH|SOUTH|EAST|MIDDLE|WEST)$", r"\1 WD \2", value)
    return norm(value)


def detailed_norm(value: str) -> str:
    """Disambiguate borough and township labels when both share a place name."""
    value = re.sub(r"\b(TOWNSHIP|TWP)\b", " TOWNSHIP ", value.upper())
    value = re.sub(r"\b(BOROUGH|BORO)\b", " BOROUGH ", value)
    return norm(value) + "|" + ("TOWNSHIP" if "TOWNSHIP" in value else "BOROUGH" if "BOROUGH" in value else "")


def geometry_index() -> dict[str, dict[str, list[str]]]:
    geo = json.loads((ROOT / "data" / "pa_current_voting_districts.geojson").read_text(encoding="utf-8"))
    index: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for feature in geo["features"]:
        props = feature["properties"]
        county = props["county_norm"]
        if county in SOURCES:
            for key in (norm(props["precinct_name"]), detailed_norm(props["precinct_name"])):
                if props["precinct_norm"] not in index[county][key]:
                    index[county][key].append(props["precinct_norm"])
    return index


def match_targets(index: dict[str, dict[str, list[str]]], county: str, name: str) -> list[str]:
    """Return a unique geometry target only when source and map identify the same precinct."""
    if county == "JEFFERSON" and name == "McCalmont Township":
        name = "MC CALMONT TWP"
    if county == "CLINTON":
        if name == "BEECH CREEK BOROUGH":
            return index[county].get("BEECH CREEK|", [])
        name = re.sub(r"^LOCK HAVEN (FIRST|SECOND|THIRD|FOURTH|FIFTH) WARD$",
                      lambda m: "LOCK HAVEN WD " + {"FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4", "FIFTH": "5"}[m[1]], name)
        name = re.sub(r"^PINE CREEK TOWNSHIP (I|II)$", lambda m: "PINE CREEK TWP VTD " + {"I": "1", "II": "2"}[m[1]], name)
    if county == "LANCASTER":
        name = name.split(" ", 1)[1]
        name = re.sub(r"^City (\d+)(?:-(\d+))?$", lambda m: f"LANCASTER WD {m[1]}" + (f" PCT {m[2]}" if m[2] else ""), name)
        simple = {
            "Adamstwn": "ADAMSTOWN", "Christia": "CHRISTIANA", "Mt-ville": "MOUNTVILLE",
            "Q-ville": "QUARRYVILLE", "Terre HI": "TERRE HILL", "Canarvon": "CAERNARVON TWP",
            "E Drumor": "EAST DRUMORE TWP", "Eden": "EDEN TWP", "Elizabeth": "ELIZABETH TWP",
            "LitBrit": "LITTLE BRITAIN TWP", "Strasburg": "STRASBURG TWP",
        }
        name = simple.get(name, name)
        patterns = (
            (r"Columb-(\d+)", "COLUMBIA WD {}"),
            (r"Etown (\d+)-(\d+)", "ELIZABETHTOWN WD {} PCT {}"),
            (r"Etown (\d+)", "ELIZABETHTOWN WD {}"),
            (r"Eph-(\d+)", "EPHRATA WD {}"),
            (r"Litz (\d+)-(\d+)", "LITITZ WD {} PCT {}"),
            (r"Mheim B(\d+)", "MANHEIM WD {}"),
            (r"Mariet-(\d+)", "MARIETTA WD {}"),
            (r"Mville-(\d+)", "MILLERSVILLE DIST {}"),
            (r"Strasbg(\d+)", "STRASBURG WD {}"),
            (r"E Lamp-(\d+)", "EAST LAMPETER TWP DIST {}"),
            (r"LncTwp-(\d+)", "LANCASTER TWP DIST {}"),
            (r"ManTwp-(\d+)", "MANHEIM TWP DIST {}"),
            (r"ManTw-(\d+)", "MANHEIM TWP DIST {}"),
            (r"W Dongl-(\d+)", "WEST DONEGAL TWP DIST {}"),
        )
        for pattern, template in patterns:
            if match := re.fullmatch(pattern, name):
                name = template.format(*match.groups())
                break
        directional = {
            "N": "NORTH", "S": "SOUTH", "W": "WEST", "E": "EAST",
        }
        if match := re.fullmatch(r"E Pete-([NSW])", name):
            name = "EAST PETERSBURG VTD " + directional[match[1]]
        if match := re.fullmatch(r"MtJoy-(E|Fl|W)", name):
            name = "MT. JOY WD " + {"E": "EAST", "Fl": "FLORIN", "W": "WEST"}[match[1]]
        if match := re.fullmatch(r"B-nock-([BM])", name):
            name = "BRECKNOCK TWP DIST " + {"B": "BOWMANSVILLE", "M": "MUDDY CREEK"}[match[1]]
        if match := re.fullmatch(r"W Coc-(Rein|Sch)", name):
            name = "WEST COCALICO TWP VTD " + {"Rein": "REINHOLDS", "Sch": "SCHOENECK"}[match[1]]
        if match := re.fullmatch(r"E Don-(May|Spr)", name):
            name = "EAST DONEGAL TWP VTD " + {"May": "MAYTOWN", "Spr": "SPRINGVILLE"}[match[1]]
        if match := re.fullmatch(r"Eph-(Linc|Murr)", name):
            name = "EPHRATA TWP DIST " + {"Linc": "LINCOLN", "Murr": "MURRELL"}[match[1]]
        lancaster_groups = {
            "Earl": ("EARL TWP DIST ", {"Mdl": "MARTINDALE", "NH": "NEW HOLLAND"}),
            "E Earl": ("EAST EARL TWP VTD ", {"BB": "BLUE BALL", "TH": "TERRE HILL"}),
            "W Earl": ("WEST EARL TWP VTD ", {"Er": "EARLVILLE", "Fr": "FARMERSVILLE"}),
            "E Hemp": ("EAST HEMPFIELD TWP VTD ", {"Bar": "BARRCREST", "Cnt": "CENTERVILLE", "Chr": "CHERRY HILL", "Chs": "CHESTNUT RIDGE", "Fri": "FRIENDLY", "Hmp": "HEMPLAND", "Ind": "INDIAN SPRINGS", "Kng": "KINGS", "Mil": "MILLCREEK", "Pet": "PETERSBURG", "Ple": "PLEASANT VIEW", "Rhr": "ROHRERSTOWN", "Sct": "SCOTLAND"}),
            "W Hemp": ("WEST HEMPFIELD TWP VTD ", {"Chs": "CHESTNUT HILL", "Frm": "FARMDALE", "Irn": "IRONVILLE", "Slv": "SILVER SPRING", "Oys": "OYSTER POINT", "Hgh": "HIGHLAND PARK", "Sal": "SALUNGA"}),
            "W Lamp": ("WEST LAMPETER TWP VTD ", {"Lmp": "LAMPETER", "Lyn": "LYNDON", "Wil": "WILLOW ST.", "Loc": "LOCUST", "Mil": "MILLPORT", "Lak": "LAKES"}),
            "UppLea": ("UPPER LEACOCK TWP DIST ", {"Bar": "BAREVILLE", "Lea": "LEACOCK", "Leo": "LEOLA"}),
            "Manr": ("MANOR TWP VTD ", {"Bth": "BETHEL", "Ham": "HAMBRIGHT", "Ind": "INDIANTOWN", "Lei": "LEISURE", "New": "NEW MANOR", "Wsh": "WASHINGTON BORO", "WLn": "WEST LANCASTER"}),
            "MtJy": ("MT. JOY TWP DIST ", {"Mil": "MILTON GROVE", "Fai": "FAIRVIEW", "Clv": "CLOVERLEAF", "Her": "HERSHEY ROAD"}),
            "Penn": ("PENN TWP DIST ", {"Jun": "JUNCTION", "SPn": "SOUTH PENN", "Pnr": "PENRYN"}),
            "Prvidn": ("PROVIDENCE TWP VTD ", {"E": "EAST", "W": "WEST"}),
            "Rapho": ("RAPHO TWP VTD ", {"SH": "SPORTING HILL", "ETI": "ELM TREE ED I", "US": "UNION SQUARE"}),
            "Rap": ("RAPHO TWP VTD ", {"ETII": "ELM TREE ED II"}),
            "Sali": ("SALISBURY TWP DIST ", {"Cam": "CAMBRIDGE", "Gap": "GAP", "Wh": "WHITE HORSE"}),
            "Wwck": ("WARWICK TWP DIST ", {"Bru": "BRUNNERVILLE", "KHi": "KISSEL HILL", "Rth": "ROTHSVILLE", "Wd": "WOODCREST", "Cly": "CLAY NEWPORT", "HMn": "HILLTOP MANOR", "Mil": "MILLPORT", "NwW": "NEWPORT WEST", "Sws": "SOUTHWEST"}),
        }
        if "-" in name:
            prefix, suffix = name.split("-", 1)
            if prefix in lancaster_groups:
                base, suffixes = lancaster_groups[prefix]
                name = base + suffixes[suffix] if suffix in suffixes else name
    if county == "WARREN":
        if name == "SUGAR GROVE BORO":
            return index[county].get("SUGAR GROVE|", [])
        if name.startswith("WARREN "):
            ward = name.removeprefix("WARREN ").replace("SOUTHEAST", "SOUTH EAST")
            return index[county].get("WARREN WD " + ward, [])
    if county == "FAYETTE":
        municipality = re.sub(r"\s*-?\s*\d{2}-\d{2}$", "", name.upper())
        municipality = re.sub(r"\s+\d+$", "", municipality)
        municipality = re.sub(r"\b(TOWNSHIP|TWP|BOROUGH|BORO|CITY|WD|DIST)\b", "", municipality).strip()
        if municipality not in FAYETTE_SAFE_MUNICIPALITIES:
            return []
    if county == "CLEARFIELD":
        if name == "BURNSIDE BOROUGH":
            return index[county].get("BURNSIDE|", [])
        if name == "OSCEOLA MILLS BOROUGH":
            return index[county].get("OSCEOLA|", [])
        match = re.fullmatch(r"CLEARFIELD BOROUGH - (\d)(?:ST|ND|RD|TH) WARD", name)
        if match:
            return index[county].get(f"CLEARFIELD WD {match[1]}|", [])
    if county == "PERRY" and name == "LIVERPOOL BOROUGH":
        return index[county].get("LIVERPOOL|", [])
    if county == "TIOGA" and name in {"Liberty Borough", "Tioga Borough"}:
        return index[county].get(name.split()[0].upper() + "|", [])
    if county == "CENTRE" and name == "HOWARD BOROUGH":
        return index[county].get("HOWARD|", [])
    if county == "CRAWFORD" and name in CRAWFORD_EXACT:
        target = CRAWFORD_EXACT[name]
        if target not in {code for codes in index[county].values() for code in codes}:
            raise ValueError(f"Crawford map target missing: {name} {target}")
        return [target]
    if county == "BEDFORD" and name.upper() in BEDFORD_EXACT:
        target = BEDFORD_EXACT[name.upper()]
        if target not in {code for codes in index[county].values() for code in codes}:
            raise ValueError(f"Bedford map target missing: {name} {target}")
        return [target]
    precise = index[county].get(detailed_norm(name), [])
    return precise if len(precise) == 1 else index[county].get(source_norm(county, name), [])


def extract_electionware(pdf_path: Path, county: str) -> dict[str, list[dict]]:
    precincts: dict[str, list[dict]] = {}
    with pdfplumber.open(pdf_path) as pdf:
        first = pdf.pages[0].extract_text() or ""
        if "OFFICIAL RESULTS" not in first.upper() or "UNOFFICIAL RESULTS" in first.upper():
            raise ValueError(f"Report does not identify official results: {county}")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if len(lines) < 5 or "November 3, 2026" not in lines[2]:
                raise ValueError(f"Unexpected page header: {pdf_path.name} page {page.page_number}")
            precinct = lines[3].strip()
            governor_headings = {"GOVERNOR AND LIEUTENANT GOVERNOR", "GOVERNOR/LIEUTENANT GOVERNOR"}
            if not governor_headings.intersection(line.upper() for line in lines):
                continue
            start = next(i for i, line in enumerate(lines) if line.upper() in governor_headings)
            rows = []
            for line in lines[start + 1:]:
                if line.upper().startswith("WRITE-IN") or line.upper().startswith("REPRESENTATIVE IN CONGRESS"):
                    break
                match = CANDIDATE.match(line)
                if match:
                    party, candidate, votes, election_day, mail, provisional = match.groups()
                    nums = [int(v.replace(",", "")) for v in (votes, election_day, mail, provisional)]
                    if nums[0] != sum(nums[1:]):
                        raise ValueError(f"Vote split mismatch: {county} {precinct} {line}")
                    canonical = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                    if canonical.split()[1].upper() not in candidate.upper():
                        raise ValueError(f"Unexpected governor candidate: {county} {precinct} {line}")
                    rows.append(dict(party=party, candidate=canonical, votes=nums[0], election_day=nums[1], mail=nums[2], provisional=nums[3]))
            if not rows:
                continue  # Some county reports repeat a contest heading on a continuation page.
            if {r["party"] for r in rows} != {"DEM", "REP", "LIB"}:
                raise ValueError(f"Missing governor candidates: {county} {precinct} page {page.page_number}")
            if precinct in precincts:
                raise ValueError(f"Duplicate governor precinct: {county} {precinct}")
            precincts[precinct] = rows
    if not precincts:
        raise ValueError(f"No governor precincts found: {county}")
    return precincts


def extract_lycoming(pdf_path: Path) -> dict[str, list[dict]]:
    precincts: dict[str, list[dict]] = {}
    with pdfplumber.open(pdf_path) as pdf:
        first = pdf.pages[0].extract_text() or ""
        if "Official Results by Precinct" not in first:
            raise ValueError("Lycoming report does not identify official results")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            for i, line in enumerate(lines):
                if not line.startswith("Precinct "):
                    continue
                precinct = line.removeprefix("Precinct ").strip()
                end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("Precinct ")), len(lines))
                block = lines[i + 1:end]
                start = next((j for j, item in enumerate(block) if item.startswith("Governor and Lieutenant Governor")), None)
                if start is None:
                    continue
                candidates = []
                for item in block[start + 1:]:
                    if item.startswith("Total "):
                        break
                    match = re.match(r"^(Josh Shapiro|Stacy Garrity|Ken Krawchuk) ([\d,]+) [\d.]+% ([\d,]+) ([\d,]+) ([\d,]+)$", item)
                    if match:
                        candidate, *numbers = match.groups()
                        votes, day, mail, provisional = [int(v.replace(",", "")) for v in numbers]
                        if votes != day + mail + provisional:
                            raise ValueError(f"Lycoming vote split mismatch: {precinct} {item}")
                        party = {"Josh Shapiro": "DEM", "Stacy Garrity": "REP", "Ken Krawchuk": "LIB"}[candidate]
                        candidates.append(dict(party=party, candidate=candidate, votes=votes, election_day=day, mail=mail, provisional=provisional))
                if {r["party"] for r in candidates} != {"DEM", "REP", "LIB"}:
                    raise ValueError(f"Missing Lycoming candidates: {precinct}")
                if precinct in precincts:
                    raise ValueError(f"Duplicate Lycoming precinct: {precinct}")
                precincts[precinct] = candidates
    if len(precincts) != 80:
        raise ValueError(f"Expected 80 Lycoming precincts, found {len(precincts)}")
    return precincts


def extract_susquehanna(pdf_path: Path) -> dict[str, list[dict]]:
    precincts: dict[str, list[dict]] = {}
    with pdfplumber.open(pdf_path) as pdf:
        first = pdf.pages[0].extract_text() or ""
        if "FINAL CERTIFICATION" not in first:
            raise ValueError("Susquehanna report lacks certification")
        for page in pdf.pages[1:]:
            lines = (page.extract_text() or "").splitlines()
            if "OFFICIAL RESULTS" not in lines or "GOVERNOR AND LT. GOV" not in lines:
                continue
            precinct = lines[6].strip()
            start = lines.index("GOVERNOR AND LT. GOV")
            block = lines[start + 1:]
            candidates = []
            for label, party, candidate in [("JOSH SHAPIRO / AUSTIN DAVIS", "DEM", "Josh Shapiro"), ("STACY GARRITY / JASON", "REP", "Stacy Garrity"), ("KEN KRAWCHUK / JOHN", "LIB", "Ken Krawchuk")]:
                match = next((re.match(rf"^{re.escape(label)} ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+)$", line) for line in block if line.startswith(label)), None)
                if not match:
                    raise ValueError(f"Missing Susquehanna candidate: {precinct} {label}")
                votes, day, mail, provisional = [int(v.replace(",", "")) for v in match.groups()]
                if votes != day + mail + provisional:
                    raise ValueError(f"Susquehanna vote split mismatch: {precinct} {label}")
                candidates.append(dict(party=party, candidate=candidate, votes=votes, election_day=day, mail=mail, provisional=provisional))
            if precinct in precincts:
                raise ValueError(f"Duplicate Susquehanna precinct: {precinct}")
            precincts[precinct] = candidates
    if not precincts:
        raise ValueError("No Susquehanna governor precincts found")
    return precincts


def monroe_table(path: Path) -> tuple[list[str], list[list[str]]]:
    source = path.read_text(encoding="utf-8")
    match = re.search(r'<table class="table table-bordered">(.*?)</table>', source, re.S)
    if not match:
        raise ValueError(f"Monroe precinct table missing: {path.name}")
    table_rows = []
    for raw_row in re.findall(r"<tr[^>]*>(.*?)</tr>", match[1], re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", cell)).strip() for cell in re.findall(r"<(?:th|td)[^>]*>(.*?)</(?:th|td)>", raw_row, re.S)]
        if cells:
            table_rows.append(cells)
    return table_rows[0], table_rows[1:]


def extract_monroe() -> dict[str, list[dict]]:
    index_html = (PDF_DIR / "monroe_index.html").read_text(encoding="utf-8")
    if "Results are OFFICIAL" not in index_html:
        raise ValueError("Monroe election page is not marked official")
    header, table = monroe_table(PDF_DIR / "monroe_governor.html")
    if [norm(name) for name in header[1:4]] != ["JOSH SHAPIRO", "STACY GARRITY", "KEN KRAWCHUK"]:
        raise ValueError(f"Unexpected Monroe governor columns: {header}")
    precincts = {}
    for precinct, dem, rep, lib, *_ in table:
        precincts[precinct] = [dict(party=party, candidate=candidate, votes=int(votes.replace(",", "")), election_day="", mail="", provisional="") for party, candidate, votes in (
            ("DEM", "Josh Shapiro", dem), ("REP", "Stacy Garrity", rep), ("LIB", "Ken Krawchuk", lib))]
    if len(precincts) != 55:
        raise ValueError(f"Expected 55 Monroe precincts, found {len(precincts)}")
    return precincts


def extract_philadelphia() -> dict[str, list[dict]]:
    headers, source_rows = load_philadelphia()
    if not all(name in str(headers[col]).upper() for col, name in ((9, "SHAPIRO"), (10, "GARRITY"), (11, "KRAWCHUK"))):
        raise ValueError("Unexpected Philadelphia governor columns")
    precincts = {}
    for name, row, methods in source_rows:
        if not re.fullmatch(r"\d{2}-\d{2}", name):
            continue  # District-only mail votes have no ward/division assignment.
        precincts[name] = []
        for col, party, candidate in ((9, "DEM", "Josh Shapiro"), (10, "REP", "Stacy Garrity"), (11, "LIB", "Ken Krawchuk")):
            precincts[name].append(dict(party=party, candidate=candidate, votes=int(row[col] or 0),
                election_day=int(methods[0][col + 1] or 0), mail=int(methods[1][col + 1] or 0),
                provisional=int(methods[2][col + 1] or 0)))
    return precincts


def extract_dauphin() -> dict[str, list[dict]]:
    raw = read_dauphin(PDF_DIR / "dauphin_governor_and_lt_governor.html")
    candidates = (("JOSH SHAPIRO", "DEM", "Josh Shapiro"),
                  ("STACY GARRITY", "REP", "Stacy Garrity"),
                  ("KEN KRAWCHUK", "LIB", "Ken Krawchuk"))
    expected = {name for name, _, _ in candidates} | {"WRITE-IN1"}
    if len(raw) != 158 or any(set(values) != expected for values in raw.values()):
        raise ValueError("Unexpected Dauphin governor precincts or candidates")
    return {precinct: [dict(party=party, candidate=candidate, votes=values[name][0],
                            election_day=values[name][1], mail=values[name][2], provisional=values[name][3])
                       for name, party, candidate in candidates]
            for precinct, values in raw.items()}


def extract_snyder() -> dict[str, list[dict]]:
    precincts = {}
    with pdfplumber.open(PDF_DIR / "snyder.pdf") as pdf:
        if len(pdf.pages) != 25:
            raise ValueError("Unexpected Snyder page count")
        for page in pdf.pages:
            lines = (page.extract_text() or "").splitlines()
            if "OFFICIAL RESULTS" not in lines[0] or lines[2] != "November 3, 2026 SNYDER COUNTY":
                raise ValueError(f"Unexpected Snyder header: page {page.page_number}")
            precinct = lines[3].strip()
            start = lines.index("GOVERNOR / LT. GOVERNOR")
            rows = []
            for line in lines[start + 1:]:
                if line.startswith("Write-In Totals"):
                    break
                match = CANDIDATE.match(line)
                if match:
                    party, candidate, *numbers = match.groups()
                    canonical = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}[party]
                    if canonical.split()[1].upper() not in candidate.upper():
                        raise ValueError(f"Unexpected Snyder governor candidate: {line}")
                    values = [int(value.replace(",", "")) for value in numbers]
                    if values[0] != sum(values[1:]):
                        raise ValueError(f"Snyder vote split mismatch: {precinct} {line}")
                    rows.append(dict(party=party, candidate=canonical, votes=values[0],
                                     election_day=values[1], mail=values[2], provisional=values[3]))
            if {row["party"] for row in rows} != {"DEM", "REP", "LIB"} or precinct in precincts:
                raise ValueError(f"Unexpected Snyder governor rows: {precinct}")
            precincts[precinct] = rows
    return precincts


def extract_washington() -> dict[str, list[dict]]:
    source = read_washington()
    result = {}
    for precinct, contests in source.items():
        candidates = contests.get(("Governor", ""), [])
        if not candidates:
            continue
        if {row["party"] for row in candidates} != {"DEM", "REP", "LIB", "WRI"}:
            raise ValueError(f"Unexpected Washington governor candidates: {precinct}")
        expected = {"DEM": "JOSH SHAPIRO", "REP": "STACY GARRITY", "LIB": "KEN KRAWCHUK"}
        if any(row["candidate"].upper() != expected[row["party"]] for row in candidates if row["party"] != "WRI"):
            raise ValueError(f"Unexpected Washington governor name: {precinct}")
        result[precinct] = [row for row in candidates if row["party"] != "WRI"]
    return result


def extract_bucks() -> dict[str, list[dict]]:
    expected = {"Josh Shapiro/Austin Davis": ("DEM", "Josh Shapiro"),
                "Stacy Garrity/Jason Richey": ("REP", "Stacy Garrity"),
                "Ken Krawchuk/John Thomas": ("LIB", "Ken Krawchuk")}
    result = {}
    for precinct, contests in read_bucks().items():
        candidates = contests[("Governor", "")]
        if {row["candidate"] for row in candidates} != set(expected) | {"Write-in"}:
            raise ValueError(f"Unexpected Bucks governor candidates: {precinct}")
        result[precinct] = [dict(row, party=expected[row["candidate"]][0], candidate=expected[row["candidate"]][1])
                            for row in candidates if row["candidate"] != "Write-in"]
    return result


def extract_erie() -> dict[str, list[dict]]:
    result = {}
    expected = {"DEM": "Josh Shapiro", "REP": "Stacy Garrity", "LIB": "Ken Krawchuk"}
    for precinct, contests in read_erie().items():
        candidates = contests[("Governor", "")]
        if {row["party"] for row in candidates} != set(expected) | {"WRI"}:
            raise ValueError(f"Unexpected Erie governor candidates: {precinct}")
        result[precinct] = [row for row in candidates if row["party"] != "WRI"]
        if any(row["candidate"] != expected[row["party"]] for row in result[precinct]):
            raise ValueError(f"Unexpected Erie governor name: {precinct}")
    return result


def extract_table_county(county: str) -> dict[str, list[dict]]:
    source = read_forest() if county == "FOREST" else read_carbon() if county == "CARBON" else read_fulton() if county == "FULTON" else read_union() if county == "UNION" else read_cameron() if county == "CAMERON" else read_butler() if county == "BUTLER" else read_wayne() if county == "WAYNE" else read_northumberland() if county == "NORTHUMBERLAND" else read_lackawanna() if county == "LACKAWANNA" else read_schuylkill() if county == "SCHUYLKILL" else read_jefferson() if county == "JEFFERSON" else read_clinton() if county == "CLINTON" else read_lancaster() if county == "LANCASTER" else read_cumberland() if county == "CUMBERLAND" else read_warren() if county == "WARREN" else read_clearfield() if county == "CLEARFIELD" else read_armstrong() if county == "ARMSTRONG" else read_clarity(county) if county in {"ALLEGHENY", "DELAWARE", "FAYETTE", "LUZERNE", "PIKE", "YORK"} else read_beaver() if county == "BEAVER" else read_bedford() if county == "BEDFORD" else read_blair() if county == "BLAIR" else read_cambria() if county == "CAMBRIA" else read_elk() if county == "ELK" else read_centre() if county == "CENTRE" else read_greene() if county == "GREENE" else read_juniata() if county == "JUNIATA" else read_montour() if county == "MONTOUR" else read_tioga() if county == "TIOGA" else read_perry() if county == "PERRY" else read_huntingdon() if county == "HUNTINGDON" else read_westmoreland() if county == "WESTMORELAND" else read_venango() if county == "VENANGO" else read_crawford() if county == "CRAWFORD" else read_lehigh() if county == "LEHIGH" else read_montgomery()
    result = {}
    for precinct, contests in source.items():
        candidates = [row for row in contests[("Governor", "")] if row["party"] != "WRI"]
        if {row["party"] for row in candidates} != {"DEM", "REP", "LIB"}:
            raise ValueError(f"Missing {county} governor candidate: {precinct}")
        result[precinct] = [{key: row[key] for key in ("party", "candidate", "votes", "election_day", "mail", "provisional")}
                            for row in candidates]
    return result


def main() -> None:
    index = geometry_index()
    rows = []
    audit = {"status": "county_published_partial", "election": "2026-11-03 general", "sources": SOURCES, "counties": {}}
    for county in SOURCES:
        pdf_path = PDF_DIR / f"{county.lower()}.pdf"
        precincts = (extract_table_county(county) if county in {"FOREST", "CARBON", "FULTON", "UNION", "CAMERON", "BUTLER", "WAYNE", "ALLEGHENY", "ARMSTRONG", "BEAVER", "BEDFORD", "BLAIR", "CAMBRIA", "CENTRE", "CLEARFIELD", "CLINTON", "CRAWFORD", "CUMBERLAND", "DELAWARE", "ELK", "FAYETTE", "GREENE", "HUNTINGDON", "JEFFERSON", "JUNIATA", "LACKAWANNA", "SCHUYLKILL", "LANCASTER", "LUZERNE", "PIKE", "LEHIGH", "MONTGOMERY", "MONTOUR", "NORTHUMBERLAND", "PERRY", "TIOGA", "VENANGO", "WARREN", "WESTMORELAND", "YORK"} else extract_philadelphia() if county == "PHILADELPHIA" else extract_bucks() if county == "BUCKS" else extract_dauphin() if county == "DAUPHIN" else extract_erie() if county == "ERIE" else extract_snyder() if county == "SNYDER" else extract_washington() if county == "WASHINGTON" else extract_monroe() if county == "MONROE" else extract_lycoming(pdf_path) if county == "LYCOMING" else extract_susquehanna(pdf_path) if county == "SUSQUEHANNA" else extract_electionware(pdf_path, county))
        unmatched = []
        matched = 0
        county_votes = defaultdict(int)
        resolved = {}
        for source_name in precincts:
            resolved[source_name] = match_targets(index, county, source_name)
        target_counts = defaultdict(int)
        for targets in resolved.values():
            if len(targets) == 1:
                target_counts[targets[0]] += 1
        for source_name, candidates in precincts.items():
            targets = resolved[source_name]
            if len(targets) == 1 and target_counts[targets[0]] == 1:
                output_name = targets[0]
                matched += 1
            else:
                output_name = f"{county} - UNMATCHED {source_name}"
                unmatched.append({"source_precinct": source_name, "normalized": source_norm(county, source_name), "candidate_geometry": targets})
            for candidate in candidates:
                county_votes[candidate["party"]] += candidate["votes"]
                rows.append({"county": county, "precinct": output_name, "office": "Governor", "district": "", **candidate})
        audit["counties"][county] = {"precincts": len(precincts), "matched_precincts": matched, "unmatched_precincts": unmatched, "votes_by_party": dict(county_votes),
            "source_status": "county_archive_without_explicit_certification_label" if county == "PHILADELPHIA" else "county_final_pdf_labeled_unofficial_state_reconciled" if county == "HUNTINGDON" else "county_clarity_export_state_county_total_reconciled" if county in {"DELAWARE", "PIKE"} else "county_marked_official"}
    county_rows = {row["county"]: row for row in json.loads((ROOT / "data" / "contests" / "governor_2026.json").read_text(encoding="utf-8"))["rows"]}
    audit["counties_without_verified_precinct_report"] = sorted(set(county_rows) - set(SOURCES))
    for county, info in audit["counties"].items():
        expected = county_rows[county]
        for party, key in (("DEM", "dem_votes"), ("REP", "rep_votes"), ("LIB", "other_votes")):
            if info["votes_by_party"][party] != expected[key]:
                raise ValueError(f"{county} {party} precinct total differs from current state county total")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    AUDIT.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["years"] = [entry for entry in manifest["years"] if entry["year"] != 2026]
    manifest["years"].append({"year": 2026, "status": "county_published_partial", "source_type": "county_precinct_reports_and_workbook", "sources": SOURCES, "output": OUT.relative_to(ROOT).as_posix(), "rows": len(rows), "counties": len(SOURCES), "precincts": sum(x["precincts"] for x in audit["counties"].values()), "matched_precincts": sum(x["matched_precincts"] for x in audit["counties"].values()), "audit": AUDIT.relative_to(ROOT).as_posix()})
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({county: {key: value for key, value in info.items() if key != "unmatched_precincts"} | {"unmatched_count": len(info["unmatched_precincts"])} for county, info in audit["counties"].items()}, indent=2))


if __name__ == "__main__":
    main()

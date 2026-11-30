"""Excel reading, location tags, collectors (with saved copies of each platform's format) and cleaning."""
import datetime as dt
import json
from pathlib import Path

import pytest
from openpyxl import Workbook

from jobboard.collectors import UnsupportedSource, collect
from jobboard.collectors.generic import find_embedded_board
from jobboard.collectors.phenom import extract
from jobboard.excel import company_from_url, read_sources
from jobboard.http import BlockedError, PoliteClient
from jobboard.locations import analyse
from jobboard.models import RawJob
from jobboard.normalize import clean

from .fakes import site

ROOT = Path(__file__).resolve().parents[1]
TODAY = dt.date(2026, 11, 27)


def client(routes, status=None):
    return PoliteClient("TestBot", delay_seconds=0, transport=site(routes, status), sleep=lambda s: None)


def src(url, company="Acme"):
    return {"url": url, "company": company}


# ------------------------------------------------------------------ Excel
def test_reads_the_teams_real_excel_file():
    r = read_sources(ROOT / "config" / "career_links.xlsx", "Working Links", "Career URL")
    assert len(r.sources) == 1168 and len(r.skipped) == 10
    assert r.sources[0].url == "https://www.247.ai/jobs/" and r.sources[0].row == 3
    assert all(s.url.startswith("http") and s.company for s in r.sources)


def test_excel_with_company_column_bad_links_and_repeats(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Career URL"])
    ws.append(["Acme Corp", "https://acme.example/careers"])
    ws.append([None, "reload"])
    ws.append([None, "https:https://x.example/jobs"])
    ws.append([None, "https://acme.example/careers/#open"])
    ws.append([None, None])
    p = tmp_path / "links.xlsx"
    wb.save(p)
    r = read_sources(p, "", "Career URL")
    assert [s.company for s in r.sources] == ["Acme Corp"]
    assert [why for _, _, why in r.skipped] == ["not a valid web address", "not a valid web address", "same link as row 2"]


def test_missing_sheet_or_column_gives_clear_error(tmp_path):
    wb = Workbook()
    wb.active.append(["Name", "Notes"])
    p = tmp_path / "x.xlsx"
    wb.save(p)
    with pytest.raises(ValueError, match="no sheet named"):
        read_sources(p, "Working Links")
    with pytest.raises(ValueError, match="Cannot find the 'Career URL' column"):
        read_sources(p, "")


@pytest.mark.parametrize("url,name", [
    ("https://enterpriseplatform.dell.com/hcmUI/CandidateExperience/en/sites/CX_1", "DELL"),
    ("https://careers.abb/global/en/search-results", "ABB"),
    ("https://jobs.lever.co/acme", "ACME"),
    ("https://zepto.darwinbox.in/ms/candidate/careers", "Zepto"),
    ("https://www.toyotaconnected.co.in/careers", "Toyotaconnected"),
    ("https://app.careerpuck.com/job-board/avalara", "Avalara"),
])
def test_company_names_from_links(url, name):
    assert company_from_url(url) == name


# ------------------------------------------------------------------ locations
@pytest.mark.parametrize("loc,url,tags", [
    ("Bengaluru, Karnataka, India", "", ["bangalore"]),
    ("Chennai", "", ["chennai"]),
    ("Coimbatore, Tamil Nadu", "", ["coimbatore"]),
    ("Gachibowli, Hyderabad", "", ["hyderabad"]),
    ("Bangalore / Pune", "", ["bangalore", "other"]),
    ("Pune, Maharashtra", "", ["other"]),
    ("Remote - India", "", ["other"]),
    ("IND-KA-Bangalore", "", ["bangalore"]),
    ("", "https://careers.arm.com/location/bengaluru-jobs/1", ["bangalore"]),
    ("Remote", "https://x.example/en-in/careers", ["other"]),
])
def test_location_tags(loc, url, tags):
    p = analyse(loc, None, url)
    assert p.india and p.tags == tags


@pytest.mark.parametrize("loc,country", [("San Francisco, CA", None), ("London, UK", None),
                                         ("Kuala Lumpur, Malaysia", None), ("Multiple Locations", "US")])
def test_outside_india(loc, country):
    assert analyse(loc, country).india is False


def test_unknown_location_without_india_hint():
    assert analyse("", None, "https://x.example/jobs").india is None
    assert analyse("Remote", None, "https://x.example/jobs").india is None


# ------------------------------------------------------------------ collectors
PHENOM_PAGE = """<html><script>phApp.ddo = {"siteConfig":{},"eagerLoadRefineSearch":{"status":200,"hits":2,"totalHits":2,
"data":{"jobs":[{"title":"Java Developer","jobSeqNo":"ABB1GLOBAL123","location":"Bengaluru, Karnataka, India",
"postedDate":"2026-11-25T00:00:00.000+0000","descriptionTeaser":"Java, Spring Boot, 3+ years","country":"India"},
{"title":"Field Sales {Pune}","jobSeqNo":"ABB1GLOBAL9","location":"Pune, India","postedDate":"2026-11-20"}]},
"eid":"x"}}; phApp.sessionParams = {};</script></html>"""


def test_phenom_embedded_json_is_read():
    jobs, total = extract(PHENOM_PAGE)
    assert total == 2 and jobs[0]["title"] == "Java Developer" and jobs[1]["title"] == "Field Sales {Pune}"
    with client({"https://careers.abb/global/en/search-results": PHENOM_PAGE}) as c:
        found, how = collect(src("https://careers.abb/global/en/search-results", "ABB"), c)
    assert how == "phenom" and found[0].apply_url == "https://careers.abb/global/en/job/ABB1GLOBAL123"
    assert found[0].posted_at == "2026-11-25"


def test_eightfold_api():
    page = '<html><script>window.config={"domain": "acme.com", "brand":"eightfold"}</script></html>'
    api = {"count": 2, "positions": [
        {"id": 11, "name": "Python Developer", "locations": ["Hyderabad, Telangana, India"], "t_create": 1795000000,
         "canonicalPositionUrl": "https://jobs.acme.com/careers/job/11"},
        {"id": 12, "name": "QA Engineer", "location": "Chennai, India", "t_create": 1795100000}]}
    routes = {"https://jobs.acme.com/careers": page, "https://jobs.acme.com/api/apply/v2/jobs": api}
    with client(routes) as c:
        found, how = collect(src("https://jobs.acme.com/careers?start=0&pid=123&sort_by=time"), c)
    assert how == "eightfold" and [j.title for j in found] == ["Python Developer", "QA Engineer"]
    assert found[1].apply_url.startswith("https://jobs.acme.com/careers?pid=12&domain=acme.com")


def test_oracle_recruiting_api_and_fallback():
    empty = {"items": [{"requisitionList": [], "TotalJobsCount": 0}]}
    full = {"items": [{"TotalJobsCount": 1, "requisitionList": [
        {"Id": "300", "Title": "Cloud Engineer", "PostedDate": "2026-11-24", "PrimaryLocation": "Bengaluru, India",
         "PrimaryLocationCountry": "IN", "secondaryLocations": [{"Name": "Hyderabad, India"}]}]}]}
    calls = []
    import httpx

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        calls.append(req.url.params.get("finder"))
        return httpx.Response(200, json=empty if "keyword=India" in req.url.params.get("finder", "") else full)
    with PoliteClient("T", 0, transport=httpx.MockTransport(handler), sleep=lambda s: None) as c:
        found, how = collect(src("https://jobs.acme.com/en/sites/CX_1/requisitions"), c)
    assert how == "oracle" and found[0].apply_url == "https://jobs.acme.com/en/sites/CX_1/job/300"
    assert found[0].location == "Bengaluru, India; Hyderabad, India" and len(calls) == 2


def test_workday_searches_india_first():
    base = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External"
    import httpx
    seen = []

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.method == "POST":
            seen.append(json.loads(req.content)["searchText"])
            return httpx.Response(200, json={"total": 1, "jobPostings": [
                {"title": "Java Developer", "externalPath": "/job/Bangalore/Java_R1", "locationsText": "Bangalore",
                 "postedOn": "Posted Today"}]})
        return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": "<p>Java, Spring</p>"}})
    with PoliteClient("T", 0, transport=httpx.MockTransport(handler), sleep=lambda s: None) as c:
        found, how = collect(src("https://acme.wd5.myworkdayjobs.com/en-US/External"), c)
    assert how == "workday" and seen == ["India"] and found[0].apply_url == "https://acme.wd5.myworkdayjobs.com/External/job/Bangalore/Java_R1"
    assert base


def test_embedded_greenhouse_board_on_company_page():
    page = '<div id="grnhse_app"></div><script src="https://boards.greenhouse.io/embed/job_board/js?for=storable"></script>'
    assert find_embedded_board(page) == ("greenhouse", "https://boards.greenhouse.io/storable")
    gh = {"jobs": [{"title": "Data Engineer", "absolute_url": "https://boards.greenhouse.io/storable/jobs/1",
                    "location": {"name": "Hyderabad"}, "content": "Python, SQL, Spark"}]}
    routes = {"https://www.storable.com/careers": page,
              "https://boards-api.greenhouse.io/v1/boards/storable/jobs": gh}
    with client(routes) as c:
        found, how = collect(src("https://www.storable.com/careers"), c)
    assert how == "greenhouse" and found[0].title == "Data Engineer"


def test_embedded_lever_and_ashby_links():
    assert find_embedded_board('<a href="https://jobs.lever.co/acme-labs/abc">Open roles</a>') == \
        ("lever", "https://jobs.lever.co/acme-labs")
    assert find_embedded_board('<iframe src="https://jobs.ashbyhq.com/acme/embed"></iframe>') == \
        ("ashby", "https://jobs.ashbyhq.com/acme")


def test_plain_career_page_with_schema_org_jobs():
    page = """<script type="application/ld+json">{"@type":"JobPosting","title":"SDET","description":"Selenium, Java",
    "datePosted":"2026-11-26","jobLocation":{"address":{"addressLocality":"Chennai","addressCountry":"IN"}},
    "url":"https://acme.example/jobs/sdet"}</script>"""
    with client({"https://acme.example/careers": page}) as c:
        found, how = collect(src("https://acme.example/careers"), c)
    assert how == "schema.org data" and found[0].country == "IN" and found[0].location == "Chennai"


def test_javascript_only_page_returns_nothing():
    with client({"https://acme.example/careers": "<html><div id='root'></div><script src='app.js'></script></html>"}) as c:
        found, how = collect(src("https://acme.example/careers"), c)
    assert found == [] and how == "job pages"


def test_blocked_and_unsupported():
    with client({}, status={"https://acme.example": 403}) as c:
        with pytest.raises(BlockedError):
            collect(src("https://acme.example/careers"), c)
    with client({}) as c:
        with pytest.raises(UnsupportedSource):
            collect(src("https://www.linkedin.com/company/acme/jobs/"), c)


def test_time_budget_stops_following_links():
    import time
    listing = "".join(f'<a href="/careers/jobs/dev-{i}">Developer {i}</a>' for i in range(10))
    routes = {"https://acme.example/careers": listing}
    with client(routes) as c:
        s = dict(src("https://acme.example/careers"), _deadline=time.monotonic() - 1)
        found, _ = collect(s, c)
    assert found == [] and c.requests_made == 1


# ------------------------------------------------------------------ cleaning
def test_clean_keeps_and_drops_for_clear_reasons():
    def r(title, loc, desc="Java, Spring Boot, SQL", **kw):
        return clean(RawJob(title, "Acme", "https://a.example/1", desc, loc, **kw), "https://acme.example", TODAY)
    job, why = r("Senior Java Developer", "Bengaluru, India", "3-5 years Java, Spring Boot. Hybrid.", posted_at="2026-11-26")
    assert why is None and job.tags == ["bangalore"] and job.exp == [3.0, 5.0] and job.mode == "hybrid"
    assert r("Sales Manager", "Chennai")[1] == "not an IT role"
    assert r("Java Developer", "Austin, Texas")[1] == "outside India"
    assert r("Java Developer", "")[1] == "location not stated"
    assert r("Java Intern", "Chennai")[1] == "internship"
    assert r("Java Developer", "Chennai", posted_at="2026-09-01")[1] == "posted more than 30 days ago"
    assert r("Java Developer", "Chennai", deadline="2026-11-01")[1] == "deadline has passed"
    fresher, _ = r("Graduate Engineer Trainee", "Coimbatore", "Freshers from 2025 batch. Java, SQL")
    assert fresher.level == "fresher" and fresher.tags == ["coimbatore"]

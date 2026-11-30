"""Whole runs: collect from fake career sites, save to the (in-memory) database, and prepare
each candidate's board from their profile."""
import csv
import datetime as dt
import json

import httpx
from openpyxl import Workbook

from jobboard.collect import IST, run
from jobboard.http import PoliteClient
from jobboard.match import match_candidates
from jobboard.settings import Settings

from .fakes import FakeDB

GH = {"jobs": [
    {"title": "Java Developer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
     "location": {"name": "Bengaluru, India"}, "first_published": "2026-11-26T10:00:00Z",
     "content": "&lt;p&gt;3+ years Java, Spring Boot, SQL&lt;/p&gt;"},
    {"title": "Python Developer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
     "location": {"name": "Coimbatore"}, "content": "Python, Django, REST API. 2-4 years"},
    {"title": "Account Executive", "absolute_url": "https://boards.greenhouse.io/acme/jobs/3",
     "location": {"name": "Chennai"}, "content": "Sales"},
    {"title": "Backend Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/4",
     "location": {"name": "New York"}, "content": "Go, AWS"},
    {"title": "Graduate Engineer Trainee - Java", "absolute_url": "https://boards.greenhouse.io/acme/jobs/5",
     "location": {"name": "Chennai"}, "content": "Freshers 2025 / 2026 batch. Java, SQL, OOP"},
    {"title": "Associate Java Developer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/6",
     "location": {"name": "Hyderabad"}, "content": "0-2 years. Java, Spring Boot, SQL"},
]}
LEVER = [{"text": "QA Automation Engineer", "hostedUrl": "https://jobs.lever.co/beta/q1",
          "categories": {"location": "Chennai"}, "descriptionPlain": "Selenium, Java, TestNG. 2-4 years"},
         {"text": "Senior Java Developer", "hostedUrl": "https://jobs.lever.co/beta/j9",
          "categories": {"location": "Pune"}, "descriptionPlain": "Java, Spring Boot, Microservices, Kafka. 5+ years"}]
JSONLD = """<script type="application/ld+json">{"@type":"JobPosting","title":"Data Analyst",
"description":"SQL, Excel, Power BI. 1-3 years","datePosted":"2026-11-27","jobLocation":{"address":{"addressLocality":"Pune"}},
"url":"https://gamma.example/jobs/da"}</script>"""


def make_excel(path, urls):
    wb = Workbook()
    ws = wb.active
    ws.title = "Working Links"
    ws.append(["Row", "Career URL", "Note"])
    for i, u in enumerate(urls, 3):
        ws.append([i, u, None])
    wb.save(path)


def web(lever=LEVER, down=()):
    routes = {"https://boards-api.greenhouse.io/v1/boards/acme/jobs": GH,
              "https://api.lever.co/v0/postings/beta": lever,
              "https://gamma.example/careers": JSONLD,
              "https://empty.example/careers": "<html><div id=root></div></html>"}

    def handler(req):
        url = str(req.url).split("?")[0]
        if url.endswith("/robots.txt"):
            return httpx.Response(404)
        if url.startswith("https://delta.example"):
            return httpx.Response(403)
        if any(url.startswith(d) for d in down):
            return httpx.Response(500)
        for prefix in sorted(routes, key=len, reverse=True):
            if url.startswith(prefix):
                b = routes[prefix]
                return httpx.Response(200, json=b) if isinstance(b, (list, dict)) else httpx.Response(200, text=b)
        return httpx.Response(404)
    return PoliteClient("T", 0, transport=httpx.MockTransport(handler), sleep=lambda s: None)


def settings(tmp_path):
    xl = tmp_path / "links.xlsx"
    make_excel(xl, ["https://boards.greenhouse.io/acme", "https://jobs.lever.co/beta", "https://gamma.example/careers",
                    "https://delta.example/careers", "https://empty.example/careers", "reload"])
    return Settings(excel_file=xl, site_dir=tmp_path / "site", workers=4, delay_seconds=0)


def day(d):
    return dt.datetime(2026, 11, d, 6, 0, tzinfo=IST)


def candidate(db, cid, roles, skills, level, years=0, grad=None, complete=True, needs=True):
    db.insert("candidates", {"id": cid, "email": f"{cid}@test", "preferred_roles": roles, "skills": skills,
                             "level": level, "experience_years": years, "grad_year": grad,
                             "profile_complete": complete, "needs_match": needs})


def board(db, cid):
    ids = {m["job_id"] for m in db.t["matches"] if m["candidate_id"] == cid}
    return sorted(j["title"] for j in db.t["jobs"] if j["id"] in ids and j["status"] == "active")


def people(db):
    candidate(db, "java3", ["Java Developer"], ["Java", "Spring Boot", "SQL"], "experienced", 2.5)
    candidate(db, "py2", ["Python Developer"], ["Python", "Django", "SQL"], "experienced", 2)
    candidate(db, "fresh", ["Java Developer"], ["Java", "SQL"], "fresher", 0, 2026)
    candidate(db, "qa3", ["QA / Test Automation Engineer"], ["Selenium", "Java", "TestNG"], "experienced", 3)
    candidate(db, "da", ["Data Analyst"], ["SQL", "Excel", "Power BI"], "experienced", 1.5)
    candidate(db, "empty", [], [], None, complete=False)


def test_report_only_run_without_database(tmp_path):
    s = settings(tmp_path)
    out = run(s, client=web(), now=day(27), log=lambda *_: None, db=None)
    st = out.stats
    assert (st["links_working"], st["links_empty"], st["links_blocked"], st["links_failed"], st["links_skipped"]) == (3, 1, 1, 0, 1)
    assert st["saved_to_database"] is False and st["jobs"] == 7
    rows = list(csv.reader(open(s.data_dir / "link_report.csv", encoding="utf-8-sig")))
    acme = next(r for r in rows if "greenhouse" in r[2])
    assert acme[3] == "ok" and acme[5] == "6" and acme[6] == "4"
    assert "not an IT role: 1" in acme[7] and "outside India: 1" in acme[7]
    assert json.loads((s.data_dir / "sources_status.json").read_text())["stats"]["jobs"] == 7


def test_each_candidate_gets_only_jobs_for_their_profile(tmp_path):
    s = settings(tmp_path)
    db = FakeDB()
    people(db)
    run(s, client=web(), now=day(27), log=lambda *_: None, db=db)
    assert len([j for j in db.t["jobs"] if j["status"] == "active"]) == 7
    # 2.5 yrs Java: 3+ yrs job (within the 1.5 yr flexibility), 0-2 yrs job, and the 5+ yrs job only as a
    # lower-relevance "Potential" match (2.5 yrs short); never Python / QA / data jobs
    assert board(db, "java3") == ["Associate Java Developer", "Java Developer", "Senior Java Developer"]
    bands = {next(j["title"] for j in db.t["jobs"] if j["id"] == m["job_id"]): m["band"]
             for m in db.t["matches"] if m["candidate_id"] == "java3"}
    assert bands["Senior Java Developer"] == "Potential" and bands["Java Developer"] in ("Excellent", "Good")
    assert board(db, "py2") == ["Python Developer"]
    # fresher Java: the graduate trainee job and the entry-level 0-2 yrs job, never experienced-only jobs
    assert board(db, "fresh") == ["Associate Java Developer", "Graduate Engineer Trainee - Java"]
    assert board(db, "qa3") == ["QA Automation Engineer"]
    assert board(db, "da") == ["Data Analyst"]
    assert board(db, "empty") == []
    c = {x["id"]: x for x in db.t["candidates"]}
    assert not c["java3"]["needs_match"] and c["java3"]["matched_at"]
    m = next(x for x in db.t["matches"] if x["candidate_id"] == "java3" and x["band"])
    assert m["reasons"] and "exp_required" in m


def test_next_day_keeps_found_date_closes_filled_jobs_and_keeps_jobs_of_a_failing_site(tmp_path):
    s = settings(tmp_path)
    db = FakeDB()
    people(db)
    run(s, client=web(), now=day(26), log=lambda *_: None, db=db)
    run(s, client=web(lever=[LEVER[1]], down=("https://gamma.example",)), now=day(27), log=lambda *_: None, db=db)
    by = {j["title"]: j for j in db.t["jobs"]}
    assert by["QA Automation Engineer"]["status"] == "closed"       # removed from a site read fine
    assert by["Data Analyst"]["status"] == "active"                 # its site failed today: kept
    assert by["Java Developer"]["found"] == "2026-11-26" and by["Java Developer"]["seen"] == "2026-11-27"
    assert board(db, "qa3") == []                                   # closed jobs leave the board


def test_profile_change_is_picked_up_by_changed_only_matching(tmp_path):
    s = settings(tmp_path)
    db = FakeDB()
    people(db)
    run(s, client=web(), now=day(27), log=lambda *_: None, db=db)
    py = next(c for c in db.t["candidates"] if c["id"] == "py2")
    py.update(preferred_roles=["Java Developer"], skills=["Java", "Spring Boot", "SQL"], experience_years=3, needs_match=True)
    before = {c["id"]: c.get("matched_at") for c in db.t["candidates"]}
    out = match_candidates(db, s, changed_only=True, today=dt.date(2026, 11, 27), log=lambda *_: None)
    assert out.candidates == 1
    assert board(db, "py2") == ["Associate Java Developer", "Java Developer", "Senior Java Developer"]  # Python gone
    assert {c["id"]: c.get("matched_at") for c in db.t["candidates"] if c["id"] != "py2"} == \
        {k: v for k, v in before.items() if k != "py2"}


def test_limit_option(tmp_path):
    s = settings(tmp_path)
    out = run(s, limit=2, client=web(), now=day(27), log=lambda *_: None, db=None)
    assert len([r for r in out.results if r.status != "skipped"]) == 2

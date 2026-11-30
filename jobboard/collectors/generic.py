"""Any company career page.

1. If the page itself has schema.org JobPosting data (JSON-LD), use it.
2. Otherwise follow links that look like individual job pages (same site),
   and read JobPosting data from each.
3. A job page without JSON-LD is still kept (title + text) and marked for AI extraction.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from ..htmlutil import extract_links, html_to_text, json_ld_objects, page_title
from ..http import FetchError
from ..models import RawJob
from . import out_of_time

FOLLOW_LIMIT = 12
_EMBED = [
    ("greenhouse", re.compile(r"boards\.greenhouse\.io/embed/job_board(?:/js)?\?for=([A-Za-z0-9_-]+)"), "https://boards.greenhouse.io/{}"),
    ("greenhouse", re.compile(r"(?:job-)?boards(?:-api)?\.greenhouse\.io/(?:v1/boards/)?([A-Za-z0-9_-]+)"), "https://boards.greenhouse.io/{}"),
    ("lever", re.compile(r"jobs(?:\.eu)?\.lever\.co/([A-Za-z0-9_.-]+)"), "https://jobs.lever.co/{}"),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)"), "https://jobs.ashbyhq.com/{}"),
    ("smartrecruiters", re.compile(r"(?:careers|jobs)\.smartrecruiters\.com/([A-Za-z0-9_-]+)"), "https://careers.smartrecruiters.com/{}"),
    ("workday", re.compile(r"(https://[\w-]+\.wd\d+\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+)"), "{}"),
]
_EMBED_SKIP = {"embed", "js", "v1", "jobs", "job_app", "api", "static", "assets", "careers"}


def find_embedded_board(markup: str) -> tuple[str, str] | None:
    """A Greenhouse / Lever / Ashby / SmartRecruiters / Workday board embedded in a company page."""
    for kind, rx, fmt in _EMBED:
        for m in rx.finditer(markup or ""):
            token = m.group(1)
            if token.lower() in _EMBED_SKIP:
                continue
            return kind, fmt.format(token)
    return None
_JOB_HREF = re.compile(r"/(jobs?|careers?|positions?|openings?|vacanc(y|ies)|requisitions?|opportunit(y|ies))"
                       r"/[^/?#]+", re.I)
_JOB_TEXT = re.compile(r"\b(developer|engineer|analyst|tester|qa|devops|architect|consultant|scientist|"
                       r"administrator|designer|lead|manager|trainee|intern|associate|specialist)\b", re.I)
_NAV = re.compile(r"\b(all jobs|view all|search jobs|apply now|login|sign in|benefits|culture|life at)\b", re.I)


def _types(o: dict) -> set[str]:
    t = o.get("@type")
    return {x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


def _country(jl) -> str | None:
    for p in (jl if isinstance(jl, list) else [jl]):
        a = p.get("address") if isinstance(p, dict) else None
        if isinstance(a, dict):
            c = a.get("addressCountry")
            if isinstance(c, dict):
                c = c.get("name")
            if c:
                return str(c)
    return None


def _location(jl) -> str:
    places = jl if isinstance(jl, list) else [jl]
    names = []
    for p in places:
        if not isinstance(p, dict):
            continue
        a = p.get("address") or {}
        if isinstance(a, str):
            names.append(a)
        elif isinstance(a, dict):
            names.append(a.get("addressLocality") or a.get("addressRegion") or "")
    return ", ".join(dict.fromkeys(n for n in names if n))


def _salary(bs) -> str | None:
    if not isinstance(bs, dict):
        return None
    v = bs.get("value") or {}
    if isinstance(v, dict) and (v.get("minValue") or v.get("value")):
        lo, hi = v.get("minValue") or v.get("value"), v.get("maxValue")
        return f"{bs.get('currency', '')} {lo}{f'–{hi}' if hi else ''} {v.get('unitText', '')}".strip()
    return None


def _exp_text(er) -> str | None:
    if isinstance(er, str):
        return er
    if isinstance(er, dict) and er.get("monthsOfExperience"):
        try:
            return f"{float(er['monthsOfExperience']) / 12:g}+ years"
        except (TypeError, ValueError):
            return None
    return None


def from_json_ld(markup: str, page_url: str, company: str) -> list[RawJob]:
    jobs = []
    for o in json_ld_objects(markup):
        if "jobposting" not in _types(o):
            continue
        org = o.get("hiringOrganization")
        remote = str(o.get("jobLocationType", "")).upper() == "TELECOMMUTE"
        emp = o.get("employmentType")
        jobs.append(RawJob(
            title=html_to_text(str(o.get("title") or "")),
            company=(org.get("name") if isinstance(org, dict) and org.get("name") else company),
            apply_url=o.get("url") or page_url,
            description=str(o.get("description") or ""),
            location=_location(o.get("jobLocation")) or ("Remote" if remote else ""),
            posted_at=str(o.get("datePosted") or "")[:10] or None,
            deadline=str(o.get("validThrough") or "")[:10] or None,
            salary_text=_salary(o.get("baseSalary")),
            work_mode="remote" if remote else None,
            employment_type=", ".join(emp) if isinstance(emp, list) else emp,
            experience_text=_exp_text(o.get("experienceRequirements")),
            country=_country(o.get("jobLocation")),
        ))
    return [j for j in jobs if j.title]


def job_links(markup: str, page_url: str) -> list[str]:
    host = urlparse(page_url).netloc
    seen, out = set(), []
    for href, text in extract_links(markup, page_url):
        u = href.split("#")[0]
        if urlparse(u).netloc != host or u.rstrip("/") == page_url.rstrip("/") or u in seen:
            continue
        if _NAV.search(text):
            continue
        if _JOB_HREF.search(urlparse(u).path) or _JOB_TEXT.search(text):
            seen.add(u)
            out.append(u)
    return out


def collect(source: dict, client, max_jobs: int = 200, **_) -> list[RawJob]:
    from . import ashby, eightfold, greenhouse, lever, phenom, smartrecruiters, workday
    from ..classify import classify_url
    url, company = source["url"], source["company"]
    page = client.get(url).text
    jobs = from_json_ld(page, url, company)
    if jobs:
        return jobs[:max_jobs]
    if phenom.is_phenom(page):
        source["_via"] = "phenom"
        return phenom.collect(source, client, max_jobs=max_jobs, first_page=page)
    if eightfold.is_eightfold(url, page):
        try:
            found = eightfold.collect(source, client, max_jobs=max_jobs, first_page=page)
            source["_via"] = "eightfold"
            return found
        except FetchError:
            pass
    embedded = find_embedded_board(page)
    if embedded:
        kind, board_url = embedded
        fn = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters,
              "workday": workday}[kind]
        sub = dict(source, url=board_url)
        try:
            found = fn.collect(sub, client, token=classify_url(board_url).board_token, max_jobs=max_jobs)
            source["_via"] = kind
            return found
        except FetchError:
            pass
    follow = int(source.get("_follow", FOLLOW_LIMIT))
    source["_followed"] = True
    for link in job_links(page, url)[:min(follow, max_jobs)]:
        if out_of_time(source):
            break
        try:
            html = client.get(link).text
        except FetchError:
            continue
        found = from_json_ld(html, link, company)
        if found:
            jobs.extend(found)
            continue
        text = html_to_text(html)
        if len(text) > 600 and re.search(r"\bapply\b", text, re.I):
            jobs.append(RawJob(title=page_title(html), company=company, apply_url=link,
                               description=text[:15000]))
    return [j for j in jobs if j.title][:max_jobs]

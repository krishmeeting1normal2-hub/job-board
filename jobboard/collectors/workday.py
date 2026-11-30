"""Workday career sites (used by many large employers in India).

Workday pages are built with JavaScript, but they load jobs from a public JSON
endpoint: POST https://{tenant}.wdN.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urlparse

from ..http import FetchError
from ..models import RawJob
from . import out_of_time

PAGE = 20
DETAIL_LIMIT = 25
_LOCALE = re.compile(r"^[a-z]{2}-[A-Z]{2}$")


def site_parts(url: str) -> tuple[str, str, str]:
    p = urlparse(url)
    tenant = p.netloc.split(".")[0]
    segs = [s for s in p.path.split("/") if s and not _LOCALE.match(s) and s.lower() not in ("wday", "cxs")]
    if not segs:
        raise FetchError("Workday URL must include the site name, e.g. .../en-US/External")
    return f"{p.scheme}://{p.netloc}", tenant, segs[0]


def _posted(text: str | None, today: dt.date | None = None) -> str | None:
    """'Posted Today' / 'Posted 3 Days Ago' / 'Posted 30+ Days Ago' -> ISO date."""
    if not text:
        return None
    today = today or dt.date.today()
    t = text.lower()
    if "today" in t:
        return today.isoformat()
    if "yesterday" in t:
        return (today - dt.timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\+?\s*days?", t)
    return (today - dt.timedelta(days=int(m.group(1)))).isoformat() if m else None


def _search(client, api: str, text: str, max_jobs: int, source: dict) -> list[dict]:
    postings: list[dict] = []
    offset = 0
    while len(postings) < max_jobs and not out_of_time(source):
        data = client.post_json(f"{api}/jobs", {"appliedFacets": {}, "limit": PAGE, "offset": offset,
                                                "searchText": text})
        batch = data.get("jobPostings") or []
        postings += batch
        offset += PAGE
        if len(batch) < PAGE or offset >= (data.get("total") or 0):
            break
    return postings


def collect(source: dict, client, max_jobs: int = 200, **_) -> list[RawJob]:
    base, tenant, site = site_parts(source["url"])
    api = f"{base}/wday/cxs/{tenant}/{site}"
    # global employers list thousands of jobs: search for India first, then fall back to everything
    postings = _search(client, api, "India", max_jobs, source) or _search(client, api, "", max_jobs, source)
    jobs = []
    for i, j in enumerate(postings[:max_jobs]):
        path = j.get("externalPath") or ""
        description = ""
        if i < DETAIL_LIMIT and path and not out_of_time(source):
            try:
                d = client.get_json(f"{api}{path}")
                description = ((d.get("jobPostingInfo") or {}).get("jobDescription")) or ""
            except FetchError:
                pass
        jobs.append(RawJob(
            title=(j.get("title") or "").strip(),
            company=source["company"],
            apply_url=f"{base}/{site}{path}" if path else source["url"],
            description=description,
            location=(j.get("locationsText") or "").strip(),
            posted_at=_posted(j.get("postedOn")),
        ))
    return jobs

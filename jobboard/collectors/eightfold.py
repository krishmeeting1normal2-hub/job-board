"""Eightfold AI career sites (URLs like jobs.example.com/careers?pid=123 or *.eightfold.ai).

Eightfold pages load jobs from a public JSON endpoint:
    GET https://{host}/api/apply/v2/jobs?domain={company domain}&start=0&num=10&location=India
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import parse_qs, urlparse

from ..http import FetchError
from ..models import RawJob
from . import out_of_time

PAGE = 10
MAX_PAGES = 15


def is_eightfold(url: str, markup: str = "") -> bool:
    p = urlparse(url)
    return ("eightfold.ai" in p.netloc or (p.path.rstrip("/").endswith("/careers") and "pid=" in p.query)
            or "eightfold" in markup[:200000].lower())


def _domain(url: str, markup: str) -> str:
    q = parse_qs(urlparse(url).query)
    if q.get("domain"):
        return q["domain"][0]
    m = re.search(r'"domain"\s*:\s*"([a-z0-9.-]+\.[a-z]{2,})"', markup or "")
    if m:
        return m.group(1)
    host = urlparse(url).netloc.lower()
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def collect(source: dict, client, max_jobs: int = 150, first_page: str | None = None, **_) -> list[RawJob]:
    url = source["url"]
    p = urlparse(url)
    origin = f"{p.scheme}://{p.netloc}"
    markup = first_page if first_page is not None else ""
    if not markup:
        try:
            markup = client.get(url).text
        except FetchError:
            markup = ""
    domain = _domain(url, markup)
    jobs: list[RawJob] = []
    for page in range(MAX_PAGES):
        if page and out_of_time(source):
            break
        data = client.get_json(f"{origin}/api/apply/v2/jobs",
                               params={"domain": domain, "start": page * PAGE, "num": PAGE,
                                       "location": "India", "sort_by": "timestamp"})
        positions = data.get("positions") or []
        for j in positions:
            locs = j.get("locations") or ([j["location"]] if j.get("location") else [])
            created = j.get("t_create") or j.get("t_update")
            posted = (dt.datetime.fromtimestamp(created, dt.timezone.utc).date().isoformat()
                      if isinstance(created, (int, float)) else None)
            jobs.append(RawJob(
                title=(j.get("name") or "").strip(),
                company=source["company"],
                apply_url=j.get("canonicalPositionUrl") or f"{origin}/careers?pid={j.get('id', '')}&domain={domain}",
                description=j.get("job_description") or "",
                location="; ".join(locs),
                posted_at=posted,
                work_mode=("remote" if str(j.get("work_location_option", "")).lower() == "remote" else None),
            ))
        total = int(data.get("count") or 0)
        if len(jobs) >= max_jobs or not positions or (page + 1) * PAGE >= total:
            break
    return jobs[:max_jobs]

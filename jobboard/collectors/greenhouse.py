"""Greenhouse public job board API (no key needed)."""
from __future__ import annotations

from ..http import FetchError
from ..models import RawJob

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"


def collect(source: dict, client, token: str | None, max_jobs: int = 200, **_) -> list[RawJob]:
    if not token:
        raise FetchError("Greenhouse URL has no board name (expected boards.greenhouse.io/<company>)")
    data = client.get_json(API.format(token=token), params={"content": "true"})
    jobs = []
    for j in (data.get("jobs") or [])[:max_jobs]:
        jobs.append(RawJob(
            title=j.get("title", "").strip(),
            company=source["company"],
            apply_url=j.get("absolute_url") or source["url"],
            description=j.get("content") or "",
            location=((j.get("location") or {}).get("name") or "").strip(),
            posted_at=(j.get("first_published") or j.get("updated_at") or "")[:10] or None,
        ))
    return jobs

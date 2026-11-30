"""Ashby public job board API (no key needed)."""
from __future__ import annotations

from ..http import FetchError
from ..models import RawJob

API = "https://api.ashbyhq.com/posting-api/job-board/{token}"
_MODE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite"}


def collect(source: dict, client, token: str | None, max_jobs: int = 200, **_) -> list[RawJob]:
    if not token:
        raise FetchError("Ashby URL has no company name (expected jobs.ashbyhq.com/<company>)")
    data = client.get_json(API.format(token=token), params={"includeCompensation": "true"})
    jobs = []
    for j in (data.get("jobs") or [])[:max_jobs]:
        if j.get("isListed") is False:
            continue
        mode = _MODE.get((j.get("workplaceType") or "").lower()) or ("remote" if j.get("isRemote") else None)
        comp = j.get("compensation") or {}
        jobs.append(RawJob(
            title=(j.get("title") or "").strip(),
            company=source["company"],
            apply_url=j.get("jobUrl") or j.get("applyUrl") or source["url"],
            description=j.get("descriptionHtml") or j.get("descriptionPlain") or "",
            location=(j.get("location") or "").strip(),
            posted_at=(j.get("publishedAt") or "")[:10] or None,
            work_mode=mode,
            employment_type=j.get("employmentType"),
            salary_text=comp.get("compensationTierSummary") or None,
        ))
    return jobs

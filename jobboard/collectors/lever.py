"""Lever public postings API (no key needed)."""
from __future__ import annotations

import datetime as dt

from ..http import FetchError
from ..models import RawJob

API = "https://api.lever.co/v0/postings/{token}"
_MODE = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}


def collect(source: dict, client, token: str | None, max_jobs: int = 200, **_) -> list[RawJob]:
    if not token:
        raise FetchError("Lever URL has no company name (expected jobs.lever.co/<company>)")
    api = API.format(token=token)
    if "jobs.eu.lever.co" in source["url"]:
        api = api.replace("api.lever.co", "api.eu.lever.co")
    data = client.get_json(api, params={"mode": "json"})
    if not isinstance(data, list):
        raise FetchError("Unexpected Lever response")
    jobs = []
    for j in data[:max_jobs]:
        cats = j.get("categories") or {}
        parts = [j.get("description") or j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            parts.append(f"<h3>{lst.get('text', '')}</h3>{lst.get('content', '')}")
        parts.append(j.get("additional") or j.get("additionalPlain") or "")
        created = j.get("createdAt")
        salary = j.get("salaryRange") or {}
        jobs.append(RawJob(
            title=(j.get("text") or "").strip(),
            company=source["company"],
            apply_url=j.get("hostedUrl") or j.get("applyUrl") or source["url"],
            description="\n".join(p for p in parts if p),
            location=(cats.get("location") or "").strip(),
            posted_at=dt.datetime.fromtimestamp(created / 1000, dt.timezone.utc).date().isoformat()
            if isinstance(created, (int, float)) else None,
            work_mode=_MODE.get((j.get("workplaceType") or "").lower()),
            employment_type=cats.get("commitment"),
            salary_text=(f"{salary.get('currency', '')} {salary.get('min', '')}–{salary.get('max', '')} "
                         f"{salary.get('interval', '')}".strip() if salary.get("min") else None),
        ))
    return jobs

"""SmartRecruiters public postings API (no key needed)."""
from __future__ import annotations

from ..http import FetchError
from ..models import RawJob

LIST = "https://api.smartrecruiters.com/v1/companies/{token}/postings"
DETAIL_LIMIT = 40   # each description is one extra request


def collect(source: dict, client, token: str | None, max_jobs: int = 200, **_) -> list[RawJob]:
    if not token:
        raise FetchError("SmartRecruiters URL has no company id")
    data = client.get_json(LIST.format(token=token), params={"limit": min(max_jobs, 100)})
    jobs = []
    for i, j in enumerate((data.get("content") or [])[:max_jobs]):
        loc = j.get("location") or {}
        description, url = "", None
        if i < DETAIL_LIMIT and j.get("ref"):
            try:
                d = client.get_json(j["ref"])
                sections = ((d.get("jobAd") or {}).get("sections") or {})
                description = "\n".join((sections.get(k) or {}).get("text", "") for k in
                                        ("jobDescription", "qualifications", "additionalInformation"))
                url = d.get("postingUrl") or d.get("applyUrl")
            except FetchError:
                pass
        mode = "remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else None)
        jobs.append(RawJob(
            title=(j.get("name") or "").strip(),
            company=source["company"],
            apply_url=url or f"https://jobs.smartrecruiters.com/{token}/{j.get('id', '')}",
            description=description,
            location=", ".join(x for x in (loc.get("city"), loc.get("region")) if x),
            posted_at=(j.get("releasedDate") or "")[:10] or None,
            work_mode=mode,
            employment_type=(j.get("typeOfEmployment") or {}).get("label"),
            experience_text=(j.get("experienceLevel") or {}).get("label"),
        ))
    return jobs

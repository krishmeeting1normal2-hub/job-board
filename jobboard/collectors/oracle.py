"""Oracle Recruiting Cloud (URLs containing /hcmUI/CandidateExperience/.../sites/CX_1
or a custom domain like jobs.akamai.com/en/sites/CX_1).

Jobs come from Oracle's public REST endpoint:
    GET https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions
        ?onlyData=true&expand=requisitionList.secondaryLocations
        &finder=findReqs;siteNumber=CX_1,limit=50,offset=0,sortBy=POSTING_DATES_DESC
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from ..http import FetchError
from ..models import RawJob

PAGE = 50
MAX_PAGES = 6
_SITE = re.compile(r"/sites/(CX[_A-Za-z0-9]*)", re.I)


def is_oracle(url: str) -> bool:
    return bool(_SITE.search(url)) or "oraclecloud.com/hcmUI" in url or "/hcmUI/CandidateExperience" in url


def site_number(url: str) -> str:
    m = _SITE.search(url)
    return m.group(1) if m else "CX_1"


def collect(source: dict, client, max_jobs: int = 150, **_) -> list[RawJob]:
    """Search for India first (fewer requests); if that finds nothing, read the newest jobs and
    let the location filter keep the Indian ones."""
    jobs = _collect(source, client, max_jobs, keyword="India")
    return jobs or _collect(source, client, max_jobs, keyword=None)


def _collect(source: dict, client, max_jobs: int, keyword: str | None) -> list[RawJob]:
    url = source["url"]
    p = urlparse(url)
    origin = f"{p.scheme}://{p.netloc}"
    site = site_number(url)
    prefix = url.split(f"/sites/{site}")[0] if f"/sites/{site}" in url else f"{origin}/hcmUI/CandidateExperience/en"
    jobs: list[RawJob] = []
    for page in range(MAX_PAGES):
        finder = (f"findReqs;siteNumber={site},facetsList=LOCATIONS,limit={PAGE},offset={page * PAGE},"
                  + (f"keyword={keyword}," if keyword else "") + "sortBy=POSTING_DATES_DESC")
        data = client.get_json(f"{origin}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
                               params={"onlyData": "true", "expand": "requisitionList.secondaryLocations",
                                       "finder": finder})
        items = data.get("items") or []
        if not items:
            raise FetchError("Oracle Recruiting returned no data")
        reqs = items[0].get("requisitionList") or []
        for j in reqs:
            locs = [j.get("PrimaryLocation") or ""] + [s.get("Name", "") for s in j.get("secondaryLocations") or []]
            jobs.append(RawJob(
                title=(j.get("Title") or "").strip(),
                company=source["company"],
                apply_url=f"{prefix}/sites/{site}/job/{j.get('Id')}",
                description=j.get("ShortDescriptionStr") or j.get("ExternalDescriptionStr") or "",
                location="; ".join(x for x in locs if x),
                posted_at=(j.get("PostedDate") or "")[:10] or None,
                country=j.get("PrimaryLocationCountry") or None,
                work_mode=("remote" if "remote" in str(j.get("WorkplaceType") or "").lower() else None),
            ))
        total = int(items[0].get("TotalJobsCount") or 0)
        if len(jobs) >= max_jobs or not reqs or (page + 1) * PAGE >= total:
            break
    return jobs[:max_jobs]

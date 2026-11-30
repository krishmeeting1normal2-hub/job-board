"""Collectors: one per kind of career site. Each returns a list of RawJob.

    jobs, how = collect(source, client, max_jobs=150)

`how` says which method worked (shown in the link report), e.g. "greenhouse",
"workday", "phenom", "schema.org data", "job pages".
"""
from __future__ import annotations

import time

from ..classify import classify_url
from ..http import BlockedError, FetchError, PoliteClient
from ..models import RawJob


def out_of_time(source: dict) -> bool:
    """True once a site has used up its time budget (max_seconds_per_site)."""
    deadline = source.get("_deadline")
    return bool(deadline) and time.monotonic() > deadline


class UnsupportedSource(BlockedError):
    """Job boards that forbid automated collection (Naukri, LinkedIn, Indeed...)."""


UNSUPPORTED = {"linkedin", "naukri", "indeed", "foundit", "instahyre", "cutshort", "wellfound", "internshala"}


def collect(source: dict, client: PoliteClient, max_jobs: int = 150) -> tuple[list[RawJob], str]:
    from . import ashby, eightfold, generic, greenhouse, lever, oracle, smartrecruiters, workday
    url = source["url"]
    k = classify_url(url)
    if k.ats_kind in UNSUPPORTED:
        raise UnsupportedSource(f"{k.ats_kind} does not allow automated collection; "
                                "use the company's own career page link instead")
    ats = {"greenhouse": greenhouse, "lever": lever, "smartrecruiters": smartrecruiters, "ashby": ashby,
           "workday": workday}
    if k.ats_kind in ats:
        return ats[k.ats_kind].collect(source, client, token=k.board_token, max_jobs=max_jobs), k.ats_kind
    if oracle.is_oracle(url):
        return oracle.collect(source, client, max_jobs=max_jobs), "oracle"
    if eightfold.is_eightfold(url):
        try:
            return eightfold.collect(source, client, max_jobs=max_jobs), "eightfold"
        except FetchError:
            pass          # not really Eightfold: read it as a normal page
    jobs = generic.collect(source, client, max_jobs=max_jobs)
    how = source.pop("_via", None) or ("schema.org data" if jobs and not source.get("_followed") else "job pages")
    return jobs[:max_jobs], how

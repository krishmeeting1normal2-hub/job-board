"""Save collected jobs to the database (Supabase).

The `jobs` table holds every open job. Each run:
* jobs found again keep the date they were first found
* jobs that disappeared from a site that was read fine are marked closed
* jobs of a site that could not be read stay open for `keep_unseen_days`
"""
from __future__ import annotations

import datetime as dt

from .db import DB
from .models import Job
from .store import SourceResult, merge, pretty_skill

COLUMNS = ("id,title,company,location,tags,url,posted,found,seen,level,exp_min,exp_max,skills,batches,mode,remote,"
           "role_family,source,extra_links")


def _chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _in(values) -> str:
    return "in.(" + ",".join(f'"{v}"' for v in values) + ")"


def row_to_job(r: dict) -> Job:
    exp = None if r.get("exp_min") is None else [float(r["exp_min"]),
                                                 None if r.get("exp_max") is None else float(r["exp_max"])]
    return Job(id=r["id"], title=r["title"], company=r["company"], location=r.get("location") or "",
               tags=r.get("tags") or [], url=r["url"], posted=r.get("posted"), found=r["found"], seen=r["seen"],
               level=r["level"], exp=exp, skills=r.get("skills") or [], mode=r.get("mode"),
               remote=bool(r.get("remote")), source=r.get("source") or "", extra_links=r.get("extra_links") or [],
               batches=r.get("batches") or [], role_family=r.get("role_family"))


def job_to_row(j: Job) -> dict:
    return {"id": j.id, "title": j.title[:300], "company": j.company[:200], "location": j.location[:300],
            "tags": j.tags, "url": j.url, "posted": j.posted, "found": j.found, "seen": j.seen, "level": j.level,
            "exp_min": j.exp[0] if j.exp else None, "exp_max": j.exp[1] if j.exp else None,
            "skills": [pretty_skill(s) for s in j.skills], "batches": j.batches, "mode": j.mode, "remote": j.remote,
            "role_family": j.role_family, "source": j.source, "extra_links": j.extra_links, "status": "active"}


def load_open_jobs(db: DB) -> dict[str, Job]:
    rows = db.select_all("jobs", COLUMNS, status="eq.active", order="id")
    return {r["id"]: row_to_job(r) for r in rows}


def save_jobs(db: DB, fresh: list[Job], results: list[SourceResult], today: dt.date,
              keep_unseen_days: int, max_age_days: int) -> list[Job]:
    previous = load_open_jobs(db)
    jobs = merge(previous, fresh, results, today, keep_unseen_days, max_age_days)
    for part in _chunks([job_to_row(j) for j in jobs], 400):
        db.upsert("jobs", part, on_conflict="id")
    keep = {j.id for j in jobs}
    gone = [jid for jid in previous if jid not in keep]
    for part in _chunks(gone, 80):
        db.update("jobs", {"status": "closed"}, id=_in(part))
    return jobs

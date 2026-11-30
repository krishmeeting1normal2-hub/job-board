"""Prepare each candidate's board: match open jobs to the candidate's profile.

Uses the flexible matching engine (role first; a few missing skills allowed; about
1.5 years of experience flexibility). Location and work mode are left to the
board's filters, so they do not affect which jobs a candidate gets.

    python -m jobboard match                 every candidate (after the daily collection)
    python -m jobboard match --changed-only  only candidates who saved their profile since last time
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .db import DB
from .resumes import profile_view
from .matching_engine import Candidate, Job as MJob, MatchConfig, match
from .matching_engine.roles import ADJACENT, classify_role
from .settings import Settings

# The roles candidates pick from on their profile. Each maps to a role family the agent understands.
ROLE_OPTIONS = [
    "Java Developer", "Python Developer", "Full Stack Developer", "Frontend Developer", "Node.js Developer",
    ".NET Developer", "QA / Test Automation Engineer", "DevOps / Cloud Engineer", "Data Analyst",
    "Data Engineer", "Data Scientist / ML Engineer", "Mobile Developer (Android / iOS)", "Software Engineer (any stack)",
    "IT Support Engineer",
]


def config_from(s: Settings) -> MatchConfig:
    cfg = MatchConfig.from_dict({
        # role, skills and experience decide; location / work mode are board filters
        "weights": {"role": 0.30, "skills": 0.50, "experience": 0.20, "location": 0.0, "work_mode": 0.0},
        "fresher_weights": {"role": 0.35, "skills": 0.55, "education": 0.10, "location": 0.0, "work_mode": 0.0},
        "bands": {"excellent": 85, "good": 70, "potential": s.show_from_score},
        "experience_tolerance_years": s.experience_tolerance_years,
        "max_experience_gap_years": s.max_experience_gap_years,
        "fresher_batch_window": s.fresher_batch_window,
    })
    return cfg


def families_for(roles: list[str]) -> set[str]:
    fams = {f for f in (classify_role(r) for r in roles) if f}
    return fams | {a for f in fams for a in ADJACENT.get(f, set())}


def suits_level(cand_level: str, cand_years: float, job: dict) -> bool:
    """Freshers also see entry-level jobs marked 'experienced' (e.g. 0-2 years); candidates with
    up to 1.5 years see fresher jobs too."""
    if cand_level == job["level"]:
        return True
    if cand_level == "fresher":
        return job.get("exp_min") is not None and float(job["exp_min"]) <= 0.5
    return cand_years <= 1.5 and job["level"] == "fresher"


@dataclass
class MatchSummary:
    candidates: int = 0
    shown: int = 0


def match_candidates(db: DB, s: Settings, changed_only: bool = False, today: dt.date | None = None,
                     log=print, download=None) -> MatchSummary:
    """Read any newly uploaded resumes first (when a downloader is given), then match."""
    if download is not None:
        from .resumes import process_resumes
        process_resumes(db, s, download, today=today, log=log)
    cfg = config_from(s)
    filters = {"profile_complete": "eq.true"}
    if changed_only:
        filters["needs_match"] = "eq.true"
    cands = db.select_all("candidates", "id,email,preferred_roles,skills,level,experience_years,grad_year,degree,"
                          "resume_status,resume_data",
                          order="id", **filters)
    out = MatchSummary()
    if not cands:
        log("No candidates to match." if changed_only else "No candidates with a complete profile yet.")
        return out
    jobs = db.select_all("jobs", "id,title,company,role_family,level,exp_min,exp_max,skills,batches",
                         status="eq.active", order="id")
    by_family: dict[str, list[dict]] = {}
    for j in jobs:
        by_family.setdefault(j.get("role_family") or "", []).append(j)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    for c in cands:
        p = profile_view(c)          # profile form + what was read from the resume
        level, years = p["level"], p["years"]
        cand = Candidate(name=c["email"], track=level, preferred_roles=p["roles"],
                         skills=p["skills"], experience_years=years if level == "experienced" else 0,
                         preferred_locations=["any"], work_modes=["remote", "hybrid", "onsite"],
                         graduation_year=p["grad_year"], degree=None)
        rows = []
        for fam in families_for(cand.preferred_roles):
            for j in by_family.get(fam, []):
                if not suits_level(level, years, j):
                    continue
                mj = MJob(title=j["title"], company=j["company"], required_skills=j.get("skills") or [],
                          experience_min=None if j.get("exp_min") is None else float(j["exp_min"]),
                          experience_max=None if j.get("exp_max") is None else float(j["exp_max"]),
                          track=level, eligible_batches=j.get("batches") or [], role_family=j.get("role_family"))
                r = match(cand, mj, cfg, today=today)
                if not r.recommended:
                    continue
                rows.append({"candidate_id": c["id"], "job_id": j["id"], "score": r.score, "band": r.band,
                             "matched_skills": r.matched_skills + list(r.related_skills),
                             "missing_skills": r.missing_mandatory, "exp_required": r.experience_required,
                             "reasons": r.reasons, "created_at": now})
        keep = [r["job_id"] for r in rows]
        if keep:
            db.delete("matches", candidate_id=f"eq.{c['id']}",
                      job_id="not.in.(" + ",".join(f'"{k}"' for k in keep) + ")")
        else:
            db.delete("matches", candidate_id=f"eq.{c['id']}")
        for i in range(0, len(rows), 500):
            db.upsert("matches", rows[i:i + 500], on_conflict="candidate_id,job_id")
        db.update("candidates", {"needs_match": False, "matched_at": now}, id=f"eq.{c['id']}")
        out.candidates += 1
        out.shown += len(rows)
    log(f"Matched {out.candidates} candidate(s) against {len(jobs)} open jobs: {out.shown} jobs placed on boards.")
    return out

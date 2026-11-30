"""Read candidates' uploaded resumes (PDF / DOCX) and save what was found.

Runs at the start of every `match` (so a new upload is read within minutes when the
website triggers matching, or at the next hourly run at the latest).

Privacy: the file is downloaded with the service key, read in memory, and never
written to disk or sent anywhere else. Only the extracted summary (skills, tools,
years, previous roles, education) is saved in candidates.resume_data.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Callable

import httpx

from .db import DB
from .resume import ResumeError, extract_text, parse_resume
from .settings import Settings

MAX_BYTES = 2 * 1024 * 1024
Downloader = Callable[[str], bytes]


def storage_downloader(s: Settings, transport: httpx.BaseTransport | None = None) -> Downloader:
    """Download resumes/<path> from Supabase Storage (private bucket) with the service key."""
    client = httpx.Client(base_url=s.supabase_url.rstrip("/") + "/storage/v1", timeout=30.0, transport=transport,
                          headers={"apikey": s.supabase_service_key,
                                   "Authorization": f"Bearer {s.supabase_service_key}"})

    def download(path: str) -> bytes:
        last: Exception | None = None
        for _ in range(3):
            try:
                r = client.get(f"/object/resumes/{path}")
                if r.status_code == 404:
                    raise ResumeError("The uploaded file was not found. Please upload it again.")
                if r.status_code >= 400:
                    raise ResumeError(f"Could not download the file (error {r.status_code}).")
                return r.content
            except httpx.TransportError as e:
                last = e
        raise ResumeError(f"Could not download the file: {last}")

    return download


@dataclass
class ResumeSummary:
    read: int = 0
    failed: int = 0


def process_resumes(db: DB, s: Settings, download: Downloader, today: dt.date | None = None,
                    log=print) -> ResumeSummary:
    out = ResumeSummary()
    pending = db.select_all("candidates", "id,email,resume_path,resume_name,preferred_roles,skills,level",
                            resume_status="eq.pending", order="id")
    for c in pending:
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        path = c.get("resume_path") or ""
        try:
            data = download(path)
            if len(data) > MAX_BYTES:
                raise ResumeError("The file is larger than 2 MB. Please upload a smaller PDF or Word file.")
            text = extract_text(data, path)
            info = parse_resume(text, today)
            if not info.skills:
                raise ResumeError("No technical skills were found in this resume. "
                                  "Please check the file, or add your skills on the profile page.")
        except ResumeError as err:
            db.update("candidates", {"resume_status": "failed", "resume_error": str(err),
                                     "resume_processed_at": now}, id=f"eq.{c['id']}")
            out.failed += 1
            log(f"  Resume of {c['email']}: could not read ({err})")
            continue
        # a read resume with skills completes the profile (the database trigger applies the same rule)
        db.update("candidates", {"resume_status": "done", "resume_error": None, "resume_data": info.to_dict(),
                                 "resume_processed_at": now, "needs_match": True, "profile_complete": True},
                  id=f"eq.{c['id']}")
        out.read += 1
        log(f"  Resume of {c['email']}: {len(info.skills)} skills, {info.years:g} years, "
            f"roles {', '.join(info.target_roles) or '-'}")
    if pending:
        log(f"Resumes: {out.read} read, {out.failed} could not be read.")
    return out


def profile_view(c: dict) -> dict:
    """What matching uses for a candidate: the profile form first, the resume fills the gaps.

    Skills are the union of both (the resume usually lists more). Roles, level and years come
    from the form when the candidate filled them, otherwise from the resume.
    """
    r = (c.get("resume_data") or {}) if c.get("resume_status") == "done" else {}
    skills: list[str] = []
    seen = set()
    for sk in (c.get("skills") or []) + (r.get("skills") or []):
        k = str(sk).strip().lower()
        if k and k not in seen:
            seen.add(k)
            skills.append(str(sk).strip())
    roles = c.get("preferred_roles") or r.get("target_roles") or []
    level = c.get("level") or r.get("level") or "experienced"
    years = c.get("experience_years")
    if years is None or (not c.get("level") and r):
        years = r.get("years") or 0
    grad = c.get("grad_year") or r.get("grad_year")
    return {"roles": list(roles), "skills": skills, "level": level, "years": float(years or 0), "grad_year": grad}

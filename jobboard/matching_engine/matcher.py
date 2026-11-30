"""Flexible, explainable candidate-job matching.

    result = match(candidate, job, config)

`result.score` is 0-100, `result.band` is Excellent / Good / Potential / Low,
and `result.recommended` says whether the job goes on the candidate's
dashboard. Every number is explained in `result.reasons`.
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field

from .config import MatchConfig
from .experience import experience_score
from .roles import role_score
from .skills import normalise_skills, skill_credit

FRESHER, EXPERIENCED = "fresher", "experienced"

_CITY_ALIASES = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai",
                 "madras": "chennai", "calcutta": "kolkata", "trivandrum": "thiruvananthapuram",
                 "new delhi": "delhi", "noida": "delhi ncr", "ncr": "delhi ncr"}
_ANYWHERE = {"any", "anywhere", "pan india", "all india", "open to relocate"}


@dataclass
class Candidate:
    name: str
    track: str                                  # "fresher" | "experienced"
    preferred_roles: list[str]
    skills: list[str]
    experience_years: float = 0.0
    preferred_locations: list[str] = field(default_factory=lambda: ["any"])
    work_modes: list[str] = field(default_factory=lambda: ["remote", "hybrid", "onsite"])
    graduation_year: int | None = None
    degree: str | None = None                   # e.g. "B.Tech", "MCA"


@dataclass
class Job:
    title: str
    company: str
    required_skills: list[str]
    preferred_skills: list[str] = field(default_factory=list)
    experience_min: float | None = None
    experience_max: float | None = None
    location: str = ""
    work_mode: str | None = None                # "remote" | "hybrid" | "onsite" | None
    track: str = EXPERIENCED
    eligible_batches: list[int] = field(default_factory=list)   # fresher jobs, e.g. [2025, 2026]
    degrees: list[str] = field(default_factory=list)            # fresher jobs, e.g. ["B.Tech", "MCA"]
    apply_url: str = ""
    role_family: str | None = None      # set by the agent; overrides title-based detection


@dataclass
class MatchResult:
    score: float
    band: str
    recommended: bool
    matched_skills: list[str]
    related_skills: dict[str, str]      # wanted skill -> candidate skill that gave partial credit
    missing_mandatory: list[str]
    missing_preferred: list[str]
    experience_required: str
    experience_actual: str
    factors: dict[str, float]           # each factor 0-1 before weighting
    reasons: list[str]
    blocked_by: str | None = None       # why it is not recommended (if not)

    @property
    def summary(self) -> str:
        return " · ".join(self.reasons)


# ---------------------------------------------------------------- helpers
def _norm_city(s: str) -> str:
    s = s.strip().lower()
    return _CITY_ALIASES.get(s, s)


def _location_score(cand: Candidate, job: Job, cfg: MatchConfig) -> tuple[float, str]:
    if (job.work_mode or "").lower() == "remote":
        return 1.0, "remote role, location does not matter"
    prefs = {_norm_city(p) for p in cand.preferred_locations}
    if prefs & _ANYWHERE or not prefs:
        return 1.0, "you are open to any location"
    job_cities = {_norm_city(c) for c in re.split(r"[/,;|]| or ", job.location) if c.strip()}
    if not job_cities:
        return 1.0, "location not stated"
    if prefs & job_cities:
        return 1.0, f"location {job.location} is in your preferences"
    return cfg.location_mismatch_score, f"location {job.location} is not in your preferred list"


def _work_mode_score(cand: Candidate, job: Job, cfg: MatchConfig) -> tuple[float, str]:
    mode = (job.work_mode or "").lower()
    if not mode:
        return 1.0, "work mode not stated"
    prefs = {m.lower() for m in cand.work_modes}
    if mode in prefs:
        return 1.0, f"{mode} suits you"
    # Hybrid sits between remote and on-site, so it is a partial fit for either.
    if mode == "hybrid" or "hybrid" in prefs:
        return cfg.work_mode_partial_score, f"{mode} role; you prefer {', '.join(sorted(prefs))}"
    return cfg.work_mode_mismatch_score, f"{mode} role; you prefer {', '.join(sorted(prefs))}"


def eligible_batches(today: _dt.date | None, window: int) -> list[int]:
    """Graduation years counted as 'fresher' this year: current year and `window` before."""
    year = (today or _dt.date.today()).year
    return list(range(year - window, year + 1))


def _skill_block(cand_skills: set[str], job: Job, cfg: MatchConfig):
    req = normalise_skills(job.required_skills)
    pref = [s for s in normalise_skills(job.preferred_skills) if s not in req]
    matched, related, miss_req, miss_pref = [], {}, [], []
    got = total = req_got = 0.0
    for s in req:
        c, via = skill_credit(cand_skills, s)
        got += c * cfg.mandatory_skill_weight
        req_got += c
        total += cfg.mandatory_skill_weight
        (matched.append(s) if c == 1.0 else related.__setitem__(s, via) if c else miss_req.append(s))
    for s in pref:
        c, via = skill_credit(cand_skills, s)
        got += c * cfg.preferred_skill_weight
        total += cfg.preferred_skill_weight
        (matched.append(s) if c == 1.0 else related.__setitem__(s, via) if c else miss_pref.append(s))
    score = got / total if total else 0.5   # no skills listed: neutral, not a perfect match
    coverage = req_got / len(req) if req else 1.0
    return score, coverage, matched, related, miss_req, miss_pref


def _band(score: float, cfg: MatchConfig) -> str:
    b = cfg.bands
    if score >= b.excellent:
        return "Excellent"
    if score >= b.good:
        return "Good"
    if score >= b.potential:
        return "Potential"
    return "Low"


# ---------------------------------------------------------------- main entry
def match(cand: Candidate, job: Job, cfg: MatchConfig | None = None,
          today: _dt.date | None = None) -> MatchResult:
    cfg = cfg or MatchConfig()
    reasons: list[str] = []
    blocked: str | None = None

    if cand.track != job.track:
        blocked = f"job is for {job.track} candidates"

    # Role
    r_score, r_why = role_score(cand.preferred_roles, job.title, cfg.adjacent_role_score, job.role_family)
    reasons.append(r_why)
    if r_score == 0 and not blocked:
        blocked = "unrelated role"

    # Skills
    cand_skills = set(normalise_skills(cand.skills))
    s_score, coverage, matched, related, miss_req, miss_pref = _skill_block(cand_skills, job, cfg)
    n_req = len(normalise_skills(job.required_skills))
    if n_req or job.preferred_skills:
        reasons.append(f"{n_req - len(miss_req)} of {n_req} required skills"
                       + (f" ({len(related)} via related skills)" if related else ""))
    else:
        reasons.append("the posting lists no specific skills; check the description")
    if coverage < cfg.min_mandatory_coverage and not blocked:
        blocked = f"only {coverage:.0%} of required skills covered"

    # Location & work mode
    l_score, l_why = _location_score(cand, job, cfg)
    w_score, w_why = _work_mode_score(cand, job, cfg)
    reasons += [l_why, w_why]

    if job.track == FRESHER:
        fw = cfg.fresher_weights
        allowed = job.eligible_batches or eligible_batches(today, cfg.fresher_batch_window)
        e_score = 1.0
        if cand.graduation_year is not None and cand.graduation_year not in allowed:
            e_score = 0.0
            blocked = blocked or f"graduation year {cand.graduation_year} not in {allowed}"
        if job.degrees and cand.degree:
            ok = cand.degree.replace(".", "").lower() in {d.replace(".", "").lower() for d in job.degrees}
            if not ok:
                e_score = 0.0
                blocked = blocked or f"degree {cand.degree} not in {', '.join(job.degrees)}"
        reasons.append("eligible batch and degree" if e_score else "education not eligible")
        total_w = fw.role + fw.skills + fw.education + fw.location + fw.work_mode
        raw = (fw.role * r_score + fw.skills * s_score + fw.education * e_score
               + fw.location * l_score + fw.work_mode * w_score) / total_w
        factors = {"role": r_score, "skills": s_score, "education": e_score,
                   "location": l_score, "work_mode": w_score}
        exp_req, exp_act = "Fresher", "Fresher"
    else:
        x_score, gap, x_why = experience_score(cand.experience_years, job.experience_min,
                                               job.experience_max, cfg)
        reasons.append(x_why)
        if gap > cfg.max_experience_gap_years and not blocked:
            blocked = f"experience gap of {gap:g} yrs is too large"
        beyond_tolerance = gap > cfg.experience_tolerance_years
        w = cfg.weights.normalised()
        raw = (w.role * r_score + w.skills * s_score + w.experience * x_score
               + w.location * l_score + w.work_mode * w_score)
        factors = {"role": r_score, "skills": s_score, "experience": x_score,
                   "location": l_score, "work_mode": w_score}
        if job.experience_min is None:
            exp_req = "Not stated"
        elif job.experience_max is not None:
            exp_req = f"{job.experience_min:g}-{job.experience_max:g} yrs"
        else:
            exp_req = f"{job.experience_min:g}+ yrs"
        exp_act = f"{cand.experience_years:g} yrs"

    score = raw * 100
    if job.track != FRESHER and beyond_tolerance:
        score = min(score, cfg.beyond_tolerance_max_score)   # "lower relevance" (spec 5.B)
    score = round(score, 1)
    band = "Low" if blocked else _band(score, cfg)
    recommended = blocked is None and score >= cfg.bands.potential
    return MatchResult(score=score, band=band, recommended=recommended,
                       matched_skills=matched, related_skills=related,
                       missing_mandatory=miss_req, missing_preferred=miss_pref,
                       experience_required=exp_req, experience_actual=exp_act,
                       factors={k: round(v, 3) for k, v in factors.items()},
                       reasons=reasons, blocked_by=blocked)

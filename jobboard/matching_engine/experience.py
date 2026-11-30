"""Reading experience requirements from job text and scoring experience gaps."""
from __future__ import annotations

import re

from .config import MatchConfig

_NUM = r"(\d{1,2}(?:\.\d)?)"
_YRS = r"\s*(?:\+\s*)?(?:years?|yrs?|yr)\b"

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # "3-5 years", "3 to 5 yrs", "3 - 5+ years"
    (re.compile(_NUM + r"\s*(?:-|–|to)\s*" + _NUM + r"\s*\+?" + _YRS, re.I), "range"),
    # "minimum 3 years", "at least 3 years", "min. 3 yrs"
    (re.compile(r"(?:minimum|min\.?|at\s+least|atleast)\s*(?:of\s*)?" + _NUM + _YRS, re.I), "min"),
    # "3+ years", "3 years"
    (re.compile(_NUM + r"\s*\+" + _YRS, re.I), "min"),
    (re.compile(_NUM + _YRS + r"\s*(?:of\s+)?(?:experience|exp|relevant|hands)", re.I), "min"),
    (re.compile(r"(?:experience|exp)\s*[:\-]?\s*" + _NUM + _YRS, re.I), "min"),
]
_FRESHER = re.compile(r"\b(fresher|freshers|entry[\s-]?level|graduate trainee|0\s*(?:-|to)\s*1\s*(?:years?|yrs?))\b", re.I)


def parse_experience(text: str) -> tuple[float | None, float | None]:
    """Extract (min_years, max_years) from job text. (None, None) if not stated.

    >>> parse_experience("We need 3+ years of Java experience")
    (3.0, None)
    >>> parse_experience("Experience: 2-4 yrs")
    (2.0, 4.0)
    """
    if not text:
        return None, None
    for pattern, kind in _PATTERNS:
        m = pattern.search(text)
        if m:
            if kind == "range":
                lo, hi = float(m.group(1)), float(m.group(2))
                return (min(lo, hi), max(lo, hi))
            return float(m.group(1)), None
    if _FRESHER.search(text):
        return 0.0, 1.0
    return None, None


def experience_score(actual: float, req_min: float | None, req_max: float | None,
                     cfg: MatchConfig) -> tuple[float, float, str]:
    """Return (score 0-1, gap_years, explanation).

    gap = required minimum - actual (positive means the candidate is short).
    * gap <= 0                      -> 1.0
    * 0 < gap <= tolerance (1.5y)   -> 1.0 down to score_at_tolerance (0.85)
    * tolerance < gap < zero_gap    -> falls linearly to 0
    Far above the job's maximum gives a small "overqualified" reduction.
    """
    if req_min is None:
        return 1.0, 0.0, "no experience requirement stated"
    gap = round(req_min - actual, 2)
    tol = cfg.experience_tolerance_years
    if gap <= 0:
        if req_max is not None and actual - req_max >= cfg.overqualified_years:
            return cfg.overqualified_score, gap, (
                f"you have {actual:g} yrs; role expects {req_min:g}-{req_max:g} yrs (may be junior for you)")
        return 1.0, gap, f"you meet the {req_min:g}+ yrs requirement ({actual:g} yrs)"
    if gap <= tol:
        score = 1.0 - (1.0 - cfg.score_at_tolerance) * (gap / tol)
        return score, gap, (f"{gap:g} yr below the {req_min:g}+ yrs asked; within the "
                            f"{tol:g} yr flexibility")
    span = cfg.experience_zero_gap_years - tol
    score = max(0.0, cfg.score_at_tolerance * (1 - (gap - tol) / span))
    return score, gap, f"{gap:g} yrs below the {req_min:g}+ yrs asked; lower relevance"

"""Turn a RawJob into a board Job: plain text, skills, experience, level, work mode, location tags,
and a stable id. Also decides whether a job should be dropped and why."""
from __future__ import annotations

import datetime as dt
import hashlib
import re

from .htmlutil import html_to_text
from .locations import analyse
from .models import Job, RawJob
from .rules import SYNONYMS, infer_family, normalise_skill, parse_experience

# Skills recognised in job text. Extend freely; synonyms come from matching_engine.
KNOWN_SKILLS = sorted({
    "java", "spring boot", "spring", "hibernate", "jpa", "microservices", "j2ee", "kafka", "rabbitmq",
    "python", "django", "flask", "fastapi", "pandas", "numpy", "scikit-learn", "tensorflow", "pytorch",
    "machine learning", "deep learning", "nlp", "data analysis", "data visualization", "statistics",
    "sql", "mysql", "postgresql", "oracle", "sql server", "mongodb", "redis", "elasticsearch", "nosql",
    "javascript", "typescript", "react", "angular", "vue", "node.js", "express", "nestjs", "next.js",
    "html", "css", "redux", "tailwind", "bootstrap", "jquery",
    "c#", ".net", "asp.net", ".net core", "c++", "c", "go", "rust", "kotlin", "swift", "php", "laravel",
    "android", "ios", "flutter", "react native",
    "aws", "azure", "google cloud", "docker", "kubernetes", "jenkins", "terraform", "ansible",
    "github actions", "gitlab ci", "ci cd", "linux", "shell scripting", "git", "maven", "gradle",
    "selenium", "testng", "junit", "pytest", "cypress", "playwright", "cucumber", "rest assured",
    "api testing", "manual testing", "jmeter", "postman", "appium",
    "rest api", "graphql", "soap",
    "excel", "power bi", "tableau", "looker", "google sheets", "spark", "hadoop", "airflow", "snowflake",
    "databricks", "etl", "data warehousing",
    "agile", "scrum", "jira",
} | set(SYNONYMS))

_PREFERRED_HEAD = re.compile(r"(nice to have|good to have|preferred (qualifications|skills)|bonus points|"
                             r"\bplus\b:|added advantage|desirable)", re.I)
_FRESHER = re.compile(r"\b(fresher|freshers|entry[\s-]?level|graduate trainee|engineer trainee|"
                      r"trainee engineer|new grad|campus hire|0\s*(?:-|to)\s*1\s*(?:years?|yrs?))\b", re.I)
_INTERN = re.compile(r"\b(intern|internship|apprentice)\b", re.I)
_BATCH_CTX = re.compile(r"(batch|pass[\s-]?outs?|passing|graduat\w*|yop)", re.I)
_YEAR = re.compile(r"\b(20[1-3]\d)\b")
_DEGREES = [("B.Tech", r"\bB\.?\s?Tech\b"), ("B.E", r"\bB\.\s?E\.?\b|\bBE\b(?=[\s/,)])"),
            ("M.Tech", r"\bM\.?\s?Tech\b"), ("MCA", r"\bMCA\b"), ("BCA", r"\bBCA\b"),
            ("B.Sc", r"\bB\.?\s?Sc\b"), ("M.Sc", r"\bM\.?\s?Sc\b"), ("MBA", r"\bMBA\b")]
_REMOTE = re.compile(r"\b(fully remote|remote[- ]first|work from home|wfh|100% remote)\b|^remote\b", re.I)
_HYBRID = re.compile(r"\bhybrid\b", re.I)
_ONSITE = re.compile(r"\b(on[- ]?site|work from office|wfo|in[- ]office)\b", re.I)

def find_skills(text: str) -> list[str]:
    """Skills mentioned in the text. Longest names are matched first and blanked out,
    so "Spring-Boot" is not also counted as "Spring"."""
    t = " " + text.lower() + " "
    found: list[str] = []
    for s in sorted(KNOWN_SKILLS, key=len, reverse=True):
        rx = re.compile(r"(?<![a-z0-9+#.])" + re.escape(s) + r"(?![a-z0-9+#])")
        if rx.search(t):
            t = rx.sub(lambda m: " " * len(m.group(0)), t)
            n = normalise_skill(s)
            if n not in found:
                found.append(n)
    # keep the order in which skills appear in the text
    low = text.lower()
    found.sort(key=lambda n: (low.find(n) if low.find(n) >= 0 else 10**6))
    # "c" alone is too ambiguous unless written as "C/C++" or "C language"
    if "c" in found and not re.search(r"\bc\s*(/|,|and)\s*c\+\+|\bc language\b|\bc programming\b", low):
        found.remove("c")
    return found


def split_skills(text: str) -> tuple[list[str], list[str]]:
    m = _PREFERRED_HEAD.search(text)
    if not m:
        return find_skills(text), []
    required = find_skills(text[:m.start()])
    preferred = [s for s in find_skills(text[m.start():]) if s not in required]
    return required, preferred


def detect_work_mode(raw_mode: str | None, location: str, text: str) -> str | None:
    if raw_mode:
        return raw_mode
    head = f"{location}\n{text[:3000]}"
    if _HYBRID.search(head):
        return "hybrid"
    if _REMOTE.search(location) or _REMOTE.search(text[:3000]):
        return "remote"
    if _ONSITE.search(head):
        return "onsite"
    return None


def decide_track(title: str, text: str, exp_min, exp_max, batches: list[int]) -> str:
    if exp_min is not None and exp_min >= 1:
        return "experienced"
    if exp_max is not None and exp_max <= 1:
        return "fresher"
    if batches or _FRESHER.search(title) or _FRESHER.search(text[:4000]):
        return "fresher"
    return "experienced"


def fingerprint(company: str, title: str, location: str) -> str:
    t = re.sub(r"[^a-z0-9 ]+", " ", title.lower())
    city = re.split(r"[,/|;]| - ", location.lower())[0].strip() if location else ""
    key = "|".join(" ".join(x.split()) for x in (company.lower(), t, city))
    return hashlib.sha1(key.encode()).hexdigest()



def find_batches(text: str) -> list[int]:
    years: set[int] = set()
    for m in _BATCH_CTX.finditer(text):
        window = text[max(0, m.start() - 60): m.end() + 60]
        years.update(int(y) for y in _YEAR.findall(window))
    return sorted(years)


_CLOSED = re.compile(r"(no longer accepting applications|position has been filled|this job (has )?expired|"
                     r"job is no longer available|applications? (are )?closed)", re.I)


def _iso(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


def clean(raw: RawJob, source_url: str, today: dt.date, *, india_only: bool = True, it_only: bool = True,
          exclude_internships: bool = True, max_age_days: int = 30) -> tuple[Job | None, str | None]:
    """Return (job, None) to keep it, or (None, reason) to drop it."""
    title = " ".join((raw.title or "").split())
    if not title or not raw.apply_url or not raw.apply_url.startswith(("http://", "https://")):
        return None, "missing title or apply link"
    if exclude_internships and (_INTERN.search(title) or _INTERN.search(raw.employment_type or "")):
        return None, "internship"
    text = html_to_text(raw.description)
    if _CLOSED.search(text[:3000]):
        return None, "posting says it is closed"
    posted, deadline = _iso(raw.posted_at), _iso(raw.deadline)
    if deadline and deadline < today.isoformat():
        return None, "deadline has passed"
    if posted and posted < (today - dt.timedelta(days=max_age_days)).isoformat():
        return None, f"posted more than {max_age_days} days ago"
    skills, _pref = split_skills(f"{title}\n{text}")
    skills = (skills + [p for p in _pref if p not in skills])
    if it_only and infer_family(title, skills) is None:
        return None, "not an IT role"
    location = " ".join((raw.location or "").split())
    place = analyse(location, raw.country, source_url, text)
    if india_only and not place.india:
        return None, "outside India" if place.india is False else "location not stated"
    exp_min, exp_max = parse_experience(raw.experience_text or "")
    if exp_min is None:
        exp_min, exp_max = parse_experience(text)
    mode = detect_work_mode(raw.work_mode, location, text) or ("remote" if place.remote else None)
    batches = find_batches(f"{title}\n{text}")
    level = decide_track(title, text, exp_min, exp_max, batches)
    company = " ".join((raw.company or "").split())
    return Job(
        id=fingerprint(company, title, location),
        title=title, company=company,
        location=location or ("Remote (India)" if place.remote else "India"),
        tags=place.tags or ["other"], url=raw.apply_url, posted=posted,
        found=today.isoformat(), seen=today.isoformat(), level=level,
        exp=[exp_min, exp_max] if exp_min is not None else None,
        skills=skills[:8], mode=mode, remote=place.remote, source=source_url,
        batches=batches, role_family=infer_family(title, skills),
    ), None

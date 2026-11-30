"""Skill normalisation and the related-skill graph.

* SYNONYMS turn the many spellings of a skill into one canonical name
  ("Spring-Boot", "springboot" -> "spring boot").
* RELATED gives partial credit when a candidate has a closely related skill
  instead of the exact one (has "mysql", job asks for "sql").

Both tables are plain data so the placement team can extend them; in the app
they live in the `skill_synonyms` / `skill_relations` tables.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

SYNONYMS: dict[str, str] = {
    "js": "javascript", "java script": "javascript", "ts": "typescript",
    "springboot": "spring boot", "spring-boot": "spring boot",
    "micro services": "microservices", "micro-services": "microservices",
    "rest": "rest api", "restful": "rest api", "restful api": "rest api",
    "rest apis": "rest api", "restful apis": "rest api", "restful services": "rest api",
    "postgres": "postgresql", "ms sql": "sql server", "mssql": "sql server",
    "amazon web services": "aws", "aws cloud": "aws",
    "k8s": "kubernetes", "gcp": "google cloud", "ms excel": "excel",
    "advanced excel": "excel", "microsoft excel": "excel",
    "powerbi": "power bi", "ms power bi": "power bi",
    "ci/cd": "ci cd", "cicd": "ci cd", "github action": "github actions",
    "selenium webdriver": "selenium", "test ng": "testng",
    "node": "node.js", "nodejs": "node.js", "reactjs": "react", "react.js": "react",
    "py": "python", "python3": "python", "ml": "machine learning",
    "unix": "linux", "shell": "shell scripting", "bash": "shell scripting",
}

# (skill_a, skill_b, credit). Credit applies when the candidate has skill_a and
# the job wants skill_b. Relations are made symmetric below unless one-way.
_RELATED_PAIRS: list[tuple[str, str, float]] = [
    ("mysql", "sql", 0.9), ("postgresql", "sql", 0.9), ("oracle", "sql", 0.8),
    ("sql server", "sql", 0.9), ("mysql", "postgresql", 0.6),
    ("aws", "azure", 0.5), ("aws", "google cloud", 0.5), ("azure", "google cloud", 0.5),
    ("docker", "kubernetes", 0.5), ("jenkins", "github actions", 0.6),
    ("jenkins", "gitlab ci", 0.6), ("jenkins", "ci cd", 0.8), ("github actions", "ci cd", 0.8),
    ("selenium", "playwright", 0.6), ("selenium", "cypress", 0.5),
    ("testng", "junit", 0.7), ("pytest", "testng", 0.4),
    ("django", "flask", 0.6), ("django", "fastapi", 0.6), ("flask", "fastapi", 0.7),
    ("spring boot", "spring", 0.9), ("hibernate", "jpa", 0.8),
    ("power bi", "tableau", 0.6), ("excel", "google sheets", 0.7),
    ("react", "angular", 0.4), ("react", "vue", 0.5), ("javascript", "typescript", 0.7),
    ("terraform", "cloudformation", 0.6), ("ansible", "chef", 0.5),
    ("linux", "shell scripting", 0.5),
]
# One-way: knowing the specific thing implies the general one, not vice versa.
_ONE_WAY = {("mysql", "sql"), ("postgresql", "sql"), ("oracle", "sql"),
            ("sql server", "sql"), ("spring boot", "spring"),
            ("jenkins", "ci cd"), ("github actions", "ci cd")}

RELATED: dict[str, dict[str, float]] = {}
for a, b, credit in _RELATED_PAIRS:
    RELATED.setdefault(a, {})[b] = credit
    if (a, b) not in _ONE_WAY:
        RELATED.setdefault(b, {})[a] = credit


def normalise_skill(raw: str) -> str:
    """Lower-case, trim, collapse spaces and apply the synonym table."""
    s = re.sub(r"\s+", " ", raw.strip().lower())
    s = s.strip(" .,;:")
    return SYNONYMS.get(s, s)


def normalise_skills(raw: list[str] | None) -> list[str]:
    seen: list[str] = []
    for item in raw or []:
        n = normalise_skill(item)
        if n and n not in seen:
            seen.append(n)
    return seen


def skill_credit(candidate_skills: set[str], wanted: str) -> tuple[float, str | None]:
    """How much credit (0-1) the candidate gets for one wanted skill.

    Returns (credit, how) where `how` is the candidate skill that earned it
    (the same skill for an exact match, a related skill for partial credit).
    """
    if wanted in candidate_skills:
        return 1.0, wanted
    best, via = 0.0, None
    for have in candidate_skills:
        credit = RELATED.get(have, {}).get(wanted)
        if credit is not None and credit > best:
            best, via = credit, have
    if best:
        return best, via
    # Last resort: near-identical spellings not in the synonym table
    for have in candidate_skills:
        if SequenceMatcher(None, have, wanted).ratio() >= 0.92:
            return 1.0, have
    return 0.0, None

"""Role families: keeps matching from recommending unrelated jobs.

A job title or a candidate's preferred role is mapped to a family. Same family
= full role score, an adjacent family = partial score, anything else = the job
is not recommended no matter how many skills overlap (requirement FR-5.5).
"""
from __future__ import annotations

import re

# Order matters: more specific families are checked first.
FAMILY_KEYWORDS: list[tuple[str, list[str]]] = [
    ("qa_automation", ["qa", "quality assurance", "test automation", "automation test",
                       "sdet", "tester", "testing", "test engineer"]),
    ("devops_cloud", ["devops", "site reliability", "sre", "cloud engineer", "platform engineer",
                      "aws engineer", "azure engineer", "infrastructure engineer", "build and release"]),
    ("data_analyst", ["data analyst", "business analyst", "bi analyst", "mis analyst",
                      "reporting analyst", "power bi developer", "analytics"]),
    ("data_science", ["data scientist", "machine learning", "ml engineer", "ai engineer", "nlp"]),
    ("data_engineer", ["data engineer", "etl", "big data", "spark developer"]),
    ("frontend", ["frontend", "front end", "front-end", "react developer", "angular developer",
                  "ui developer"]),
    ("mobile", ["android", "ios developer", "flutter", "react native", "mobile developer"]),
    ("fullstack", ["full stack", "fullstack", "full-stack", "mern", "mean stack"]),
    ("java_backend", ["java", "spring boot", "j2ee"]),
    ("python_backend", ["python", "django", "flask", "fastapi"]),
    ("dotnet_backend", [".net", "dotnet", "c#", "asp.net"]),
    ("node_backend", ["node.js", "nodejs", "node developer"]),
    ("support", ["technical support", "it support", "desktop support", "service desk", "helpdesk"]),
    # generic titles last: the job's skills decide the specific family (see infer_family)
    ("software_engineer", ["software engineer", "software developer", "sde", "backend engineer",
                           "backend developer", "application developer", "programmer",
                           "member of technical staff", "associate engineer", "trainee engineer",
                           "graduate engineer", "engineer trainee", "web developer"]),
]

# Skills that point to a specific family when the title is generic ("Software Engineer").
FAMILY_SKILLS: dict[str, set[str]] = {
    "java_backend": {"java", "spring boot", "spring", "hibernate", "j2ee", "microservices"},
    "python_backend": {"python", "django", "flask", "fastapi"},
    "node_backend": {"node.js", "express", "nestjs"},
    "dotnet_backend": {"c#", ".net", "asp.net", ".net core"},
    "frontend": {"react", "angular", "vue", "html", "css", "redux"},
    "devops_cloud": {"aws", "azure", "google cloud", "docker", "kubernetes", "jenkins", "terraform", "ansible"},
    "qa_automation": {"selenium", "testng", "cypress", "playwright", "manual testing", "api testing"},
    "data_analyst": {"power bi", "tableau", "excel", "data visualization"},
    "data_science": {"machine learning", "deep learning", "tensorflow", "pytorch", "nlp", "scikit-learn"},
    "mobile": {"android", "kotlin", "swift", "flutter", "react native", "ios"},
}


def infer_family(title: str, skills: list[str]) -> str | None:
    """Family from the title; if the title is generic or unknown, decide from the skills."""
    fam = classify_role(title)
    if fam not in (None, "software_engineer"):
        return fam
    if fam is None and (is_non_it(title) or not _TECHY_TITLE.search(title)):
        return None          # e.g. "Sales Manager" stays non-IT even if the text mentions Java
    s = {x.lower() for x in skills}
    best, hits = None, 0
    for family, keys in FAMILY_SKILLS.items():
        n = len(s & keys)
        if n > hits:
            best, hits = family, n
    if best and hits >= 2:
        return best
    return fam

_DEV = {"java_backend", "python_backend", "node_backend", "dotnet_backend", "frontend", "fullstack"}
ADJACENT: dict[str, set[str]] = {
    "java_backend": {"fullstack", "software_engineer"},
    "python_backend": {"fullstack", "data_engineer", "software_engineer"},
    "node_backend": {"fullstack", "software_engineer"},
    "dotnet_backend": {"fullstack", "software_engineer"},
    "frontend": {"fullstack", "software_engineer"},
    "fullstack": {"java_backend", "python_backend", "node_backend", "dotnet_backend", "frontend",
                  "software_engineer"},
    "software_engineer": set(_DEV),
    "data_analyst": {"data_science", "data_engineer"},
    "data_science": {"data_analyst", "data_engineer"},
    "data_engineer": {"data_analyst", "data_science", "python_backend"},
    "devops_cloud": set(),
    "qa_automation": set(),
}

_TECHY_TITLE = re.compile(r"\b(engineer|developer|programmer|analyst|consultant|architect|specialist|"
                          r"associate|trainee|technolog\w*|technical|it|software|tech|coder)\b", re.I)

NON_IT_HINTS = ["sales", "marketing executive", "telecaller", "hr executive", "accountant",
                "field executive", "delivery", "driver", "nurse", "teacher", "bpo voice", "sales manager", "account executive", "business development"]


def classify_role(text: str) -> str | None:
    """Return the role family for a title or role name, or None if unknown."""
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    for family, keywords in FAMILY_KEYWORDS:
        for kw in keywords:
            # word-ish boundary so "qa" does not match inside "aqua"
            if re.search(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])", t):
                return family
    return None


def is_non_it(title: str) -> bool:
    t = title.lower()
    return any(h in t for h in NON_IT_HINTS) and classify_role(title) is None


def role_score(candidate_roles: list[str], job_title: str, adjacent_score: float,
               job_family: str | None = None) -> tuple[float, str]:
    """Score how relevant the job's role is to the candidate's preferred roles.

    `job_family` (e.g. stored on the job by the agent) wins over the title."""
    job_family = job_family or classify_role(job_title)
    cand_families = {f for f in (classify_role(r) for r in candidate_roles) if f}
    if job_family is None:
        return 0.0, "job role not recognised as an IT role"
    if job_family in cand_families:
        return 1.0, f"role matches your preference ({job_family.replace('_', ' ')})"
    if any(job_family in ADJACENT.get(f, set()) for f in cand_families):
        return adjacent_score, f"related role ({job_family.replace('_', ' ')})"
    return 0.0, f"role ({job_family.replace('_', ' ')}) is outside your preferred roles"

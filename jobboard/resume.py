"""Reading a candidate's resume / CV (PDF or Word .docx).

Extracts: technical skills and tools, previous job titles, total years of experience
(stated, or calculated from the dates in the work history), degrees and graduation
year, and the roles the candidate is most likely looking for. Uses the same skill and
role rules as job collection, so a "skill" means the same thing on both sides.
Runs locally; nothing is sent anywhere unless the optional AI step is switched on.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from dataclasses import asdict, dataclass, field

from .matching_engine.roles import classify_role, infer_family
from .normalize import find_skills


class ResumeError(ValueError):
    """The file cannot be read as a resume (wrong type, damaged, or a scanned image without text)."""


# ---------------------------------------------------------------- text from the file
def extract_text(data: bytes, filename: str = "") -> str:
    name = filename.lower()
    if data[:4] == b"%PDF" or name.endswith(".pdf"):
        text = _pdf_text(data)
    elif data[:2] == b"PK" or name.endswith(".docx"):
        text = _docx_text(data)
    else:
        raise ResumeError("Upload the resume as a PDF or Word (.docx) file.")
    text = text.replace(" ", " ").replace("​", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    if len(re.sub(r"\s", "", text)) < 80:
        raise ResumeError("No text could be read. The file looks like a scanned image; upload a PDF exported "
                          "from Word / Google Docs, or the .docx file itself.")
    return text


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as e:  # noqa: BLE001
                raise ResumeError("The PDF is password-protected. Upload a version without a password.") from e
        return "\n".join((p.extract_text() or "") for p in reader.pages[:12])
    except ResumeError:
        raise
    except Exception as e:  # noqa: BLE001 - any parser failure is reported in plain words
        raise ResumeError("The PDF could not be opened. It may be damaged; export it again and re-upload.") from e


def _docx_text(data: bytes) -> str:
    import docx
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ResumeError("The Word file could not be opened. Save it as .docx (not .doc) and re-upload.") from e
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


# ---------------------------------------------------------------- sections
HEADINGS = {
    "experience": r"(work |professional |employment |career |relevant |industry )?(experience|history)|employment|work history",
    "internships": r"internships?( experience)?",
    "education": r"education(al)?( qualifications?| details| background)?|academic(s| qualifications?| details)?|qualifications?",
    "skills": r"(technical |key |core )?skills?( set| summary)?|technologies|tools( & technologies)?|competencies|expertise",
    "projects": r"(academic |personal |key )?projects?",
    "other": r"certifications?|achievements?|awards?|declaration|personal (details|information)|hobbies|interests|languages known|references|summary|objective|profile|about me|extra[- ]curricular",
}
_HEAD = {k: re.compile(r"^\s*(" + v + r")\s*[:\-]?\s*$", re.I) for k, v in HEADINGS.items()}


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"top": []}
    current = "top"
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        hit = next((k for k, rx in _HEAD.items() if len(s) <= 45 and rx.match(s)), None)
        if hit:
            current = hit
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(s)
    return sections


# ---------------------------------------------------------------- dates and experience
_MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_POINT = r"(?:(?P<{p}m>jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?[\s,'’-]*|(?P<{p}n>0?[1-9]|1[0-2])\s*[/.-]\s*)?(?P<{p}y>(?:19|20)\d{{2}}|'\d{{2}})"
_RANGE = re.compile(_POINT.format(p="a") + r"\s*(?:-|–|—|to|till|until)\s*(?:" + _POINT.format(p="b")
                    + r"|(?P<now>present|current(?:ly)?|now|till date|to date|today|ongoing))", re.I)
_STATED = re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s*\+?\s*(?:years?|yrs?)(?:\s+and\s+\d{1,2}\s*months?)?\s*(?:of\s+)?"
                     r"(?:total\s+|overall\s+|professional\s+|industry\s+|it\s+|hands[- ]on\s+|relevant\s+)*(?:work\s+)?experience", re.I)


def _point(m: re.Match, p: str, end: bool) -> tuple[int, int] | None:
    y = m.group(f"{p}y")
    if not y:
        return None
    year = int(y) if not y.startswith("'") else 2000 + int(y[1:])
    if m.group(f"{p}m"):
        month = _MON[m.group(f"{p}m")[:3].lower()]
    elif m.group(f"{p}n"):
        month = int(m.group(f"{p}n"))
    else:
        month = 1          # year only: "2019 - 2022" counts as 3 years
    return year, month


def experience_ranges(lines: list[str], today: dt.date) -> list[tuple[int, int]]:
    """Month ranges (as month numbers since year 0) of jobs found in the lines; internships are skipped."""
    out = []
    for line in lines:
        if re.search(r"\b(intern|internship|trainee project|academic)\b", line, re.I):
            continue
        for m in _RANGE.finditer(line):
            a = _point(m, "a", end=False)
            b = (today.year, today.month) if m.group("now") else _point(m, "b", end=True)
            if not a or not b:
                continue
            start, stop = a[0] * 12 + a[1], b[0] * 12 + b[1]
            if m.group("now"):
                stop = today.year * 12 + today.month
            if 1980 * 12 <= start <= stop <= today.year * 12 + today.month and stop - start <= 40 * 12:
                out.append((start, stop))
    return out


def total_months(ranges: list[tuple[int, int]]) -> int:
    total, last_end = 0, None
    for s, e in sorted(ranges):
        if last_end is not None and s <= last_end:
            if e > last_end:
                total += e - last_end
                last_end = e
        else:
            total += e - s + 1 if e > s else 1
            last_end = e
    return total


# ---------------------------------------------------------------- roles and education
_TITLE_WORDS = re.compile(r"\b(engineer|developer|programmer|analyst|tester|consultant|architect|administrator|"
                          r"lead|scientist|sdet|devops|specialist|associate|executive|designer|manager)\b", re.I)
FAMILY_TO_ROLE = {
    "java_backend": "Java Developer", "python_backend": "Python Developer", "fullstack": "Full Stack Developer",
    "frontend": "Frontend Developer", "node_backend": "Node.js Developer", "dotnet_backend": ".NET Developer",
    "qa_automation": "QA / Test Automation Engineer", "devops_cloud": "DevOps / Cloud Engineer",
    "data_analyst": "Data Analyst", "data_engineer": "Data Engineer", "data_science": "Data Scientist / ML Engineer",
    "mobile": "Mobile Developer (Android / iOS)", "software_engineer": "Software Engineer (any stack)",
    "support": "IT Support Engineer",
}
DEGREES = [
    ("B.Tech", r"\bB\.?\s?Tech\b|bachelor of technology"), ("B.E", r"\bB\.\s?E\.?(?=[\s,(/]|$)|\bBE\b(?=[\s/,(])|bachelor of engineering"),
    ("M.Tech", r"\bM\.?\s?Tech\b|master of technology"), ("M.E", r"\bM\.\s?E\.?(?=[\s,(/]|$)|master of engineering"),
    ("MCA", r"\bMCA\b|master of computer applications?"), ("BCA", r"\bBCA\b|bachelor of computer applications?"),
    ("M.Sc", r"\bM\.?\s?Sc\b|master of science"), ("B.Sc", r"\bB\.?\s?Sc\b|bachelor of science"),
    ("MBA", r"\bMBA\b|master of business administration"), ("BBA", r"\bBBA\b"), ("B.Com", r"\bB\.?\s?Com\b"),
    ("Diploma", r"\bdiploma\b"), ("Ph.D", r"\bPh\.?\s?D\b"),
]
TOOLS = {"git", "jira", "docker", "kubernetes", "jenkins", "postman", "maven", "gradle", "selenium", "testng", "junit",
         "pytest", "cypress", "playwright", "jmeter", "appium", "terraform", "ansible", "github actions", "gitlab ci",
         "excel", "power bi", "tableau", "looker", "airflow", "linux", "aws", "azure", "google cloud", "snowflake",
         "databricks", "elasticsearch", "redis", "kafka", "rabbitmq"}


def previous_roles(lines: list[str]) -> list[str]:
    roles: list[str] = []
    for line in lines:
        if len(line) > 110 or len(line.split()) > 14 or not _TITLE_WORDS.search(line):
            continue
        part = re.split(r"\s+(?:at|@)\s+|\s*[|,–—]\s*|\s+-\s+|\(", line)[0]
        part = _RANGE.sub("", part).strip(" .:-")
        if 3 <= len(part) <= 60 and _TITLE_WORDS.search(part) and not re.search(r"\d{4}", part):
            t = " ".join(w if w.isupper() else w.capitalize() for w in part.split())
            if t.lower() not in (r.lower() for r in roles):
                roles.append(t)
        if len(roles) >= 6:
            break
    return roles


def education(lines: list[str], today: dt.date) -> tuple[list[str], int | None]:
    text = "\n".join(lines)
    degrees = [name for name, rx in DEGREES if re.search(rx, text, re.I)]
    years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", text) if 1980 <= int(y) <= today.year + 4]
    grad = None
    if degrees and years:
        # the latest year next to the highest degree line is the graduation year
        grad = max(years)
    return degrees, grad


# ---------------------------------------------------------------- result
@dataclass
class ResumeInfo:
    skills: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    previous_roles: list[str] = field(default_factory=list)
    target_roles: list[str] = field(default_factory=list)
    years: float = 0.0
    years_source: str = "none"          # stated | dates | none
    degrees: list[str] = field(default_factory=list)
    grad_year: int | None = None
    level: str = "fresher"              # fresher | experienced
    chars: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def parse_resume(text: str, today: dt.date | None = None) -> ResumeInfo:
    today = today or dt.date.today()
    sec = split_sections(text)
    exp_lines = sec.get("experience", [])
    edu_lines = sec.get("education", [])
    skills = find_skills(text)
    info = ResumeInfo(skills=skills, tools=[s for s in skills if s in TOOLS], chars=len(text))

    # experience: stated in words ("4.5 years of experience") or calculated from work-history dates
    stated = [float(x) for x in _STATED.findall(text) if 0 < float(x) <= 40]
    lines_for_dates = exp_lines or [l for k, v in sec.items() if k not in ("education", "projects") for l in v]
    months = total_months(experience_ranges(lines_for_dates, today))
    # dates in a work-experience section are the most reliable (a summary line can be out of date)
    if exp_lines and months:
        info.years, info.years_source = months / 12, "dates"
    elif stated:
        info.years, info.years_source = max(stated), "stated"
    elif months:
        info.years, info.years_source = months / 12, "dates"
    info.years = round(info.years * 2) / 2               # to the nearest half year

    info.previous_roles = previous_roles(exp_lines or sec.get("top", [])[:12])
    info.degrees, info.grad_year = education(edu_lines or text.splitlines(), today)
    info.level = "experienced" if info.years >= 0.5 else "fresher"

    # roles the candidate is probably looking for: from recent job titles first, then from skills
    fams: list[str] = []
    for title in info.previous_roles:
        f = infer_family(title, skills)
        if f and f not in fams:
            fams.append(f)
    by_skills = infer_family("software engineer", skills)
    if by_skills and by_skills not in fams:
        fams.append(by_skills)
    if not fams:
        for line in sec.get("top", [])[:6]:
            f = classify_role(line)
            if f and f not in fams:
                fams.append(f)
    info.target_roles = [FAMILY_TO_ROLE[f] for f in fams if f in FAMILY_TO_ROLE][:3]
    return info

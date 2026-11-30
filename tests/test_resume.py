"""Resume reading: text from PDF/DOCX, experience from dates, roles, education, and the
pipeline that turns an uploaded resume into a job board."""
import datetime as dt
import io
from pathlib import Path

import docx
import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from jobboard.collect import run
from jobboard.resume import ResumeError, experience_ranges, extract_text, parse_resume, total_months
from jobboard.resumes import process_resumes, profile_view

from .fakes import FakeDB
from .test_run import board, candidate, day, settings, web

HERE = Path(__file__).parent / "resumes"
TODAY = dt.date(2026, 11, 27)


def text(name):
    return (HERE / name).read_text(encoding="utf-8")


def as_docx(t):
    d = docx.Document()
    lines = t.splitlines()
    for line in lines[:-3]:
        d.add_paragraph(line)
    table = d.add_table(rows=1, cols=1)          # some resumes keep details in tables
    table.cell(0, 0).text = "\n".join(lines[-3:])
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def as_pdf(t):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in t.splitlines():
        c.drawString(40, y, line)
        y -= 14
        if y < 40:
            c.showPage()
            y = 800
    c.save()
    return buf.getvalue()


def blank_pdf():
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.rect(50, 50, 400, 600)        # a "scanned" page: drawing, no text
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------- reading the file
def test_reads_word_and_pdf_files():
    t = text("java_experienced.txt")
    for data, name in ((as_docx(t), "cv.docx"), (as_pdf(t), "cv.pdf")):
        got = extract_text(data, name)
        assert "Spring Boot" in got and "Anna University" in got, name


def test_explains_files_it_cannot_read():
    with pytest.raises(ResumeError, match="scanned"):
        extract_text(blank_pdf(), "scan.pdf")
    with pytest.raises(ResumeError):
        extract_text(b"not really a pdf", "cv.pdf")
    with pytest.raises(ResumeError, match="PDF or Word"):
        extract_text(b"hello", "cv.png")


def test_type_detected_from_content_when_name_has_no_extension():
    assert "Selenium" in extract_text(as_pdf(text("qa_dates_only.txt")), "resume")
    assert "Selenium" in extract_text(as_docx(text("qa_dates_only.txt")), "resume")


# ---------------------------------------------------------------- what is found
def test_experienced_java_resume():
    r = parse_resume(text("java_experienced.txt"), TODAY)
    # Jul 2020 - today from the work history; the internship and the older "4+ years" summary are not used
    assert (r.years, r.years_source, r.level) == (6.5, "dates", "experienced")
    assert r.target_roles == ["Java Developer"]
    assert {"java", "spring boot", "microservices", "kafka", "sql"} <= set(r.skills)
    assert {"git", "jenkins", "docker"} <= set(r.tools)
    assert r.previous_roles[:2] == ["Senior Software Engineer", "Software Engineer"]
    assert r.degrees == ["B.E"] and r.grad_year == 2020


def test_fresher_resume():
    r = parse_resume(text("fresher_python.txt"), TODAY)
    assert (r.years, r.level) == (0, "fresher")
    assert r.target_roles == ["Python Developer"]
    assert r.degrees == ["B.Tech"] and r.grad_year == 2026


def test_dates_only_qa_resume():
    r = parse_resume(text("qa_dates_only.txt"), TODAY)
    assert (r.years, r.years_source) == (8.0, "dates")
    assert r.target_roles == ["QA / Test Automation Engineer"]
    assert "selenium" in r.skills and r.degrees == ["MCA"]


def test_overlapping_jobs_are_not_counted_twice():
    lines = ["Developer, A Corp | Jan 2020 - Dec 2021", "Consultant, B Corp | Jun 2021 - Jun 2022"]
    assert total_months(experience_ranges(lines, TODAY)) == 30          # Jan 2020 - Jun 2022


def test_internships_and_academic_projects_are_not_experience():
    lines = ["Java Intern, X | Jan 2024 - Jun 2024", "Academic project | 2023 - 2024", "Developer | Jan 2025 - Dec 2025"]
    assert total_months(experience_ranges(lines, TODAY)) == 12


def test_stated_years_used_when_there_are_no_dates():
    r = parse_resume("Summary\nData analyst with 3.5 years of experience in SQL, Excel and Power BI.\n"
                     "Skills\nSQL, Excel, Power BI, Python\nEducation\nB.Sc Mathematics 2019", TODAY)
    assert (r.years, r.years_source) == (3.5, "stated")
    assert r.target_roles == ["Data Analyst"]


# ---------------------------------------------------------------- the pipeline
def test_profile_view_merges_form_and_resume():
    c = {"preferred_roles": ["Java Developer"], "skills": ["Java", "SQL"], "level": "experienced",
         "experience_years": 3, "resume_status": "done",
         "resume_data": {"skills": ["java", "kafka"], "target_roles": ["Data Engineer"], "years": 6.5,
                         "level": "experienced", "grad_year": 2018}}
    p = profile_view(c)
    assert p["roles"] == ["Java Developer"] and p["years"] == 3            # the candidate's own answers win
    assert [x.lower() for x in p["skills"]] == ["java", "sql", "kafka"]     # skills: both, no duplicates
    assert p["grad_year"] == 2018
    only_cv = profile_view({"resume_status": "done", "resume_data": c["resume_data"]})
    assert only_cv["roles"] == ["Data Engineer"] and only_cv["years"] == 6.5
    assert profile_view({"resume_status": "failed", "resume_data": c["resume_data"]})["skills"] == []


def pending(db, cid, path):
    candidate(db, cid, [], [], None, complete=False)
    row = next(c for c in db.t["candidates"] if c["id"] == cid)
    row.update(resume_path=path, resume_status="pending")


def test_uploaded_resumes_are_read_and_failures_explained():
    db = FakeDB()
    pending(db, "a", "a/resume.docx")
    pending(db, "b", "b/resume.pdf")
    pending(db, "c", "c/resume.pdf")
    files = {"a/resume.docx": as_docx(text("java_experienced.txt")), "b/resume.pdf": blank_pdf(),
             "c/resume.pdf": b"x" * (2 * 1024 * 1024 + 1)}
    out = process_resumes(db, None, files.__getitem__, today=TODAY, log=lambda *_: None)
    assert (out.read, out.failed) == (1, 2)
    c = {x["id"]: x for x in db.t["candidates"]}
    assert c["a"]["resume_status"] == "done" and c["a"]["profile_complete"] and c["a"]["needs_match"]
    assert c["a"]["resume_data"]["years"] == 6.5 and "spring boot" in c["a"]["resume_data"]["skills"]
    assert c["b"]["resume_status"] == "failed" and "scanned" in c["b"]["resume_error"]
    assert "2 MB" in c["c"]["resume_error"] and not c["c"]["profile_complete"]


def test_resume_only_candidate_gets_matching_jobs(tmp_path):
    """A candidate who only uploaded a CV (no form filled) gets a board from it."""
    s = settings(tmp_path)
    db = FakeDB()
    pending(db, "cv-java", "cv-java/resume.docx")
    pending(db, "cv-qa", "cv-qa/resume.pdf")
    pending(db, "cv-fresh", "cv-fresh/resume.pdf")
    files = {"cv-java/resume.docx": as_docx(text("java_experienced.txt")),
             "cv-qa/resume.pdf": as_pdf(text("qa_dates_only.txt")),
             "cv-fresh/resume.pdf": as_pdf(text("fresher_python.txt"))}
    run(s, client=web(), now=day(27), log=lambda *_: None, db=db, download=files.__getitem__)
    # 6.5 yrs Java: the experienced Java jobs; never Python / QA / data, and not the fresher trainee job
    java = board(db, "cv-java")
    assert "Senior Java Developer" in java and "Java Developer" in java
    assert not {"Python Developer", "QA Automation Engineer", "Data Analyst", "Graduate Engineer Trainee - Java"} & set(java)
    assert board(db, "cv-qa") == ["QA Automation Engineer"]
    # a fresher whose only Python job asks for 2-4 years gets no unsuitable jobs
    assert "Java Developer" not in board(db, "cv-fresh")

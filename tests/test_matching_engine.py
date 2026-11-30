"""Tests for the flexible matching rules in the requirements (FR-5, FR-6).

Run with:  python -m pytest -v
"""
import datetime as dt

import pytest

from jobboard.matching_engine import (Candidate, Job, MatchConfig, match, parse_experience,
                             classify_role, normalise_skills, eligible_batches,
                             FRESHER, EXPERIENCED, experience_score)

TODAY = dt.date(2026, 11, 24)
JAVA_SKILLS = ["Java", "Spring Boot", "Microservices", "SQL", "AWS", "Docker", "REST API"]


def java_job(**kw):
    base = dict(title="Java Developer", company="Acme", required_skills=JAVA_SKILLS,
                experience_min=3, location="Bengaluru", work_mode="hybrid")
    base.update(kw)
    return Job(**base)


def java_cand(skills=None, years=2.5, **kw):
    base = dict(name="Candidate 1", track=EXPERIENCED, preferred_roles=["Java Developer"],
                skills=skills or ["Java", "Spring Boot", "Microservices", "SQL", "REST API"],
                experience_years=years, preferred_locations=["Bangalore"],
                work_modes=["hybrid", "onsite"])
    base.update(kw)
    return Candidate(**base)


# ------------------------------------------------------------------ A. skills
def test_spec_example_missing_aws_and_docker_is_still_recommended():
    r = match(java_cand(), java_job())
    assert r.recommended
    assert r.band in {"Excellent", "Good"}
    assert set(r.missing_mandatory) == {"aws", "docker"}
    assert "5 of 7 required skills" in r.summary


def test_missing_three_skills_does_not_disqualify():
    r = match(java_cand(skills=["Java", "Spring Boot", "SQL", "REST API"], years=3), java_job())
    assert r.recommended, r.summary
    assert len(r.missing_mandatory) == 3


def test_missing_most_skills_is_not_recommended():
    r = match(java_cand(skills=["Java", "HTML"], years=3), java_job())
    assert not r.recommended
    assert "required skills covered" in r.blocked_by


def test_more_skills_means_higher_score():
    scores = [match(java_cand(skills=JAVA_SKILLS[:n], years=3), java_job()).score
              for n in range(3, 8)]
    assert scores == sorted(scores) and len(set(scores)) == len(scores)


def test_missing_preferred_skill_costs_less_than_missing_mandatory():
    cand = java_cand(skills=["Java", "Spring Boot", "SQL"], years=3)
    as_mandatory = match(cand, java_job(required_skills=["Java", "Spring Boot", "SQL", "Docker"]))
    as_preferred = match(cand, java_job(required_skills=["Java", "Spring Boot", "SQL"],
                                        preferred_skills=["Docker"]))
    assert as_preferred.score > as_mandatory.score
    assert as_preferred.missing_preferred == ["docker"]
    assert as_preferred.missing_mandatory == []


def test_related_skill_gives_partial_credit():
    exact = match(java_cand(skills=["Java", "Spring Boot", "SQL"], years=3),
                  java_job(required_skills=["Java", "Spring Boot", "SQL"]))
    related = match(java_cand(skills=["Java", "Spring Boot", "MySQL"], years=3),
                    java_job(required_skills=["Java", "Spring Boot", "SQL"]))
    none = match(java_cand(skills=["Java", "Spring Boot"], years=3),
                 java_job(required_skills=["Java", "Spring Boot", "SQL"]))
    assert exact.score > related.score > none.score
    assert related.related_skills == {"sql": "mysql"}


def test_skill_synonyms_are_normalised():
    assert normalise_skills(["Spring-Boot", "RESTful APIs", "k8s", "Postgres", "JS", "java"]) == \
        ["spring boot", "rest api", "kubernetes", "postgresql", "javascript", "java"]
    r = match(java_cand(skills=["java", "springboot", "micro services", "sql", "restful api"]),
              java_job())
    assert set(r.missing_mandatory) == {"aws", "docker"}


# ------------------------------------------------------------- B. experience
@pytest.mark.parametrize("required,actual", [(3, 2.5), (3, 2), (4, 3), (5, 4)])
def test_spec_experience_table_rows_are_considered(required, actual):
    r = match(java_cand(skills=JAVA_SKILLS, years=actual), java_job(experience_min=required))
    assert r.recommended, r.summary
    assert r.factors["experience"] >= 0.85


def test_three_plus_vs_one_year_is_lower_relevance_but_not_hidden():
    near = match(java_cand(skills=JAVA_SKILLS, years=2.5), java_job(experience_min=3))
    far = match(java_cand(skills=JAVA_SKILLS, years=1), java_job(experience_min=3))
    assert far.score < near.score
    assert far.factors["experience"] < 0.7
    assert far.recommended and far.band == "Potential"   # shown, but ranked as lower relevance
    assert near.band == "Excellent"


def test_blocked_jobs_are_always_band_low():
    r = match(java_cand(skills=JAVA_SKILLS, years=3), java_job(title="QA Automation Engineer"))
    assert not r.recommended and r.band == "Low"


def test_experience_score_falls_steadily_with_the_gap():
    cfg = MatchConfig()
    scores = [experience_score(5 - gap, 5, None, cfg)[0] for gap in (0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5)]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] == 1 and scores[3] == pytest.approx(0.85) and scores[-1] == 0


def test_very_large_gap_is_not_recommended():
    r = match(java_cand(skills=JAVA_SKILLS, years=1), java_job(experience_min=5))
    assert not r.recommended and "experience gap" in r.blocked_by


def test_experience_is_reported_truthfully():
    r = match(java_cand(years=2.5), java_job(experience_min=3))
    assert r.experience_actual == "2.5 yrs"
    assert r.experience_required == "3+ yrs"


def test_heavily_overqualified_gets_a_small_penalty_only():
    r = match(java_cand(skills=JAVA_SKILLS, years=10), java_job(experience_min=1, experience_max=3))
    assert r.factors["experience"] == pytest.approx(0.8)
    assert r.recommended


@pytest.mark.parametrize("text,expected", [
    ("3+ years of experience", (3.0, None)),
    ("Experience: 2-4 yrs", (2.0, 4.0)),
    ("3 to 5 years", (3.0, 5.0)),
    ("Minimum 5 years in Java", (5.0, None)),
    ("at least 2.5 years", (2.5, None)),
    ("4 years of experience in Spring", (4.0, None)),
    ("Freshers can apply", (0.0, 1.0)),
    ("Great culture, free lunch", (None, None)),
])
def test_parse_experience(text, expected):
    assert parse_experience(text) == expected


# ------------------------------------------------------------- C. role & other
def test_unrelated_role_is_never_recommended_even_with_skill_overlap():
    qa_job = Job("QA Automation Engineer", "Beta", ["Java", "Selenium", "TestNG"], experience_min=2)
    r = match(java_cand(skills=["Java", "Selenium", "TestNG", "Spring Boot"], years=3), qa_job)
    assert not r.recommended and r.blocked_by == "unrelated role"


def test_adjacent_role_is_recommended_with_lower_score():
    same = match(java_cand(skills=JAVA_SKILLS, years=3), java_job())
    adj = match(java_cand(skills=JAVA_SKILLS, years=3), java_job(title="Java Full Stack Developer"))
    assert adj.recommended and adj.score < same.score


def test_location_mismatch_lowers_but_does_not_block():
    here = match(java_cand(skills=JAVA_SKILLS, years=3), java_job(location="Bengaluru"))
    away = match(java_cand(skills=JAVA_SKILLS, years=3), java_job(location="Kolkata"))
    assert away.score < here.score and away.recommended


def test_remote_job_ignores_location():
    r = match(java_cand(skills=JAVA_SKILLS, years=3, work_modes=["remote"]),
              java_job(location="Kolkata", work_mode="remote"))
    assert r.factors["location"] == 1 and r.factors["work_mode"] == 1


@pytest.mark.parametrize("title,family", [
    ("Senior Java Developer", "java_backend"), ("SDET - Selenium", "qa_automation"),
    ("AWS DevOps Engineer", "devops_cloud"), ("Python Django Developer", "python_backend"),
    ("Data Analyst - Power BI", "data_analyst"), ("Java Full Stack Developer", "fullstack"),
    ("Sales Executive", None),
])
def test_role_classification(title, family):
    assert classify_role(title) == family


# ------------------------------------------------------------- D. freshers
def fresher(grad=2026, **kw):
    base = dict(name="F1", track=FRESHER, preferred_roles=["Python Developer"],
                skills=["Python", "SQL", "Django"], graduation_year=grad, degree="B.Tech")
    base.update(kw)
    return Candidate(**base)


def fresher_job(**kw):
    base = dict(title="Graduate Python Developer", company="Gamma",
                required_skills=["Python", "SQL"], track=FRESHER)
    base.update(kw)
    return Job(**base)


def test_fresher_batches_roll_with_the_year():
    assert eligible_batches(dt.date(2026, 11, 24), 2) == [2024, 2025, 2026]
    assert eligible_batches(dt.date(2027, 1, 2), 2) == [2025, 2026, 2027]


def test_fresher_in_eligible_batch_is_recommended_without_experience_scoring():
    r = match(fresher(), fresher_job(), today=TODAY)
    assert r.recommended and "experience" not in r.factors
    assert r.experience_required == "Fresher"


def test_fresher_outside_batch_is_blocked():
    r = match(fresher(grad=2022), fresher_job(), today=TODAY)
    assert not r.recommended and "graduation year" in r.blocked_by


def test_job_specific_batches_override_default():
    r = match(fresher(grad=2024), fresher_job(eligible_batches=[2025, 2026]), today=TODAY)
    assert not r.recommended


def test_degree_requirement():
    assert match(fresher(degree="MCA"), fresher_job(degrees=["B.Tech", "B.E"]), today=TODAY).blocked_by
    assert match(fresher(degree="B.E."), fresher_job(degrees=["B.Tech", "B.E"]), today=TODAY).recommended


def test_tracks_never_mix():
    assert not match(fresher(), java_job(title="Python Developer"), today=TODAY).recommended
    assert not match(java_cand(skills=["Python", "SQL"], preferred_roles=["Python Developer"]),
                     fresher_job(), today=TODAY).recommended


# ------------------------------------------------------------- E. config
def test_thresholds_are_configurable():
    r_default = match(java_cand(), java_job())
    strict = MatchConfig.from_dict({"bands": {"excellent": 95, "good": 90, "potential": 88}})
    r_strict = match(java_cand(), java_job(), strict)
    assert r_default.recommended and not r_strict.recommended


def test_experience_tolerance_is_configurable():
    tight = MatchConfig.from_dict({"experience_tolerance_years": 0.5,
                                   "experience_zero_gap_years": 1.5,
                                   "max_experience_gap_years": 1.0})
    assert not match(java_cand(skills=JAVA_SKILLS, years=1.5), java_job(), tight).recommended


def test_bad_config_is_rejected():
    with pytest.raises(ValueError):
        MatchConfig.from_dict({"bands": {"excellent": 50, "good": 70, "potential": 55}})
    with pytest.raises(KeyError):
        MatchConfig.from_dict({"not_a_setting": 1})


# ------------------------------------------------------- F. the five candidates
FIVE = [
    Candidate("Candidate 1", EXPERIENCED, ["Java Developer"], ["Java", "Spring Boot", "SQL"], 2.5),
    Candidate("Candidate 2", EXPERIENCED, ["QA Automation Engineer"], ["Selenium", "Java", "TestNG"], 3),
    Candidate("Candidate 3", EXPERIENCED, ["AWS DevOps Engineer"], ["AWS", "Docker", "Jenkins", "Linux"], 1),
    Candidate("Candidate 4", EXPERIENCED, ["Python Developer"], ["Python", "Django", "SQL"], 2),
    Candidate("Candidate 5", EXPERIENCED, ["Data Analyst"], ["Python", "SQL", "Excel", "Power BI"], 1.5),
]
JOBS = [
    Job("Java Developer", "A", ["Java", "Spring Boot", "Microservices", "SQL"], experience_min=3),
    Job("QA Automation Engineer", "B", ["Selenium", "Java", "TestNG", "Jenkins"], experience_min=3),
    Job("DevOps Engineer", "C", ["AWS", "Docker", "Kubernetes", "Jenkins", "Linux"], experience_min=2),
    Job("Python Developer", "D", ["Python", "Django", "REST API", "SQL"], experience_min=2),
    Job("Data Analyst", "E", ["SQL", "Excel", "Power BI", "Python"], experience_min=2),
]


@pytest.mark.parametrize("i", range(5))
def test_each_example_candidate_gets_their_own_role_only(i):
    results = [match(FIVE[i], j) for j in JOBS]
    recommended = [j.title for j, r in zip(JOBS, results) if r.recommended]
    assert recommended == [JOBS[i].title]

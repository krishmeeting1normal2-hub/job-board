"""Merging each run's jobs with the open jobs from earlier runs, and writing the link report.

History rules:
* a job's `found` date is the first day the board saw it (kept across runs)
* jobs that disappear from a site that was read successfully are removed (filled or closed)
* if a site could not be read this time, its jobs are kept for `keep_unseen_days`
"""
from __future__ import annotations

import csv
import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

from .models import Job

SKILL_DISPLAY = {"aws": "AWS", "sql": "SQL", "mysql": "MySQL", "postgresql": "PostgreSQL", "rest api": "REST API",
                 "html": "HTML", "css": "CSS", "javascript": "JavaScript", "typescript": "TypeScript",
                 "node.js": "Node.js", ".net": ".NET", "asp.net": "ASP.NET", ".net core": ".NET Core", "c#": "C#",
                 "c++": "C++", "ci cd": "CI/CD", "nlp": "NLP", "etl": "ETL", "gcp": "GCP", "google cloud": "Google Cloud",
                 "power bi": "Power BI", "graphql": "GraphQL", "mongodb": "MongoDB", "nosql": "NoSQL", "ios": "iOS",
                 "next.js": "Next.js", "nestjs": "NestJS", "testng": "TestNG", "junit": "JUnit", "jmeter": "JMeter",
                 "github actions": "GitHub Actions", "gitlab ci": "GitLab CI", "scikit-learn": "scikit-learn",
                 "pytorch": "PyTorch", "tensorflow": "TensorFlow", "jquery": "jQuery", "php": "PHP", "sql server": "SQL Server"}


def pretty_skill(s: str) -> str:
    return SKILL_DISPLAY.get(s, " ".join(w.capitalize() for w in s.split()))


@dataclass
class SourceResult:
    row: int
    company: str
    url: str
    status: str                 # ok | empty | failed | blocked | skipped
    how: str = ""
    found: int = 0              # jobs read from the site
    kept: int = 0               # jobs shown on the board after filters
    dropped: dict = field(default_factory=dict)
    error: str = ""
    seconds: float = 0.0


def merge(previous: dict[str, Job], fresh: list[Job], results: list[SourceResult], today: dt.date,
          keep_unseen_days: int, max_age_days: int) -> list[Job]:
    by_id: dict[str, Job] = {}
    for j in fresh:
        old = previous.get(j.id)
        if old:
            j.found = min(old.found, j.found)
            j.posted = j.posted or old.posted
        twin = by_id.get(j.id)
        if twin:
            if j.url != twin.url and j.url not in twin.extra_links:
                twin.extra_links.append(j.url)
            continue
        by_id[j.id] = j
    read_ok = {r.url for r in results if r.status in ("ok", "empty")}
    checked = {r.url for r in results}
    keep_after = (today - dt.timedelta(days=keep_unseen_days)).isoformat()
    for jid, old in previous.items():
        if jid in by_id:
            continue
        if old.source in read_ok:
            continue                      # the site was read and the job is gone: closed or filled
        if old.source in checked and old.seen < keep_after:
            continue                      # site failing for several days: stop showing its old jobs
        if old.source not in checked and old.seen < keep_after:
            continue                      # link removed from the Excel file
        by_id[jid] = old
    oldest = (today - dt.timedelta(days=max_age_days)).isoformat()
    jobs = [j for j in by_id.values() if (j.posted or j.found) >= oldest]
    jobs.sort(key=lambda j: (j.posted or j.found, j.found, j.company.lower()), reverse=True)
    return jobs


def save_report(data_dir: Path, jobs: list[Job], results: list[SourceResult], locations: list[str],
                now: dt.datetime, saved_to_database: bool) -> dict:
    """Write the link report for the placement team (site/data/sources_status.json and link_report.csv)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    counts = {"all": len(jobs)}
    for key in [l.lower() for l in locations] + ["other"]:
        counts[key] = sum(1 for j in jobs if key in j.tags)
    today = now.date().isoformat()
    stats = {
        "jobs": len(jobs), "companies": len({j.company for j in jobs}),
        "new_today": sum(1 for j in jobs if j.found == today),
        "links": sum(1 for r in results if r.status != "skipped"),
        "links_skipped": sum(1 for r in results if r.status == "skipped"),
        "links_working": sum(1 for r in results if r.status == "ok"),
        "links_empty": sum(1 for r in results if r.status == "empty"),
        "links_failed": sum(1 for r in results if r.status == "failed"),
        "links_blocked": sum(1 for r in results if r.status == "blocked"),
        "by_location": counts, "saved_to_database": saved_to_database,
    }
    status = {"generated_at": now.isoformat(timespec="seconds"), "stats": stats,
              "sources": [r.__dict__ for r in sorted(results, key=lambda r: (r.status != "ok", -r.kept, r.row))]}
    (data_dir / "sources_status.json").write_text(json.dumps(status, ensure_ascii=False, indent=0), encoding="utf-8")
    with open(data_dir / "link_report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Excel row", "Company", "Career URL", "Result", "Read as", "Jobs on site", "Jobs kept",
                    "Dropped (reason: count)", "Problem", "Seconds"])
        for r in sorted(results, key=lambda r: r.row):
            w.writerow([r.row, r.company, r.url, r.status, r.how, r.found, r.kept,
                        "; ".join(f"{k}: {v}" for k, v in r.dropped.items()), r.error, round(r.seconds, 1)])
    return stats

"""One collection run: read the Excel list, visit every career page (several sites in parallel),
clean the jobs, merge with yesterday's jobs and write the website's data files."""
from __future__ import annotations

import datetime as dt
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from .collectors import UnsupportedSource, collect
from .excel import Source, read_sources
from .http import BlockedError, PoliteClient
from .models import Job
from .normalize import clean
from .settings import Settings
from .store import SourceResult, merge, save_report

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


@dataclass
class RunSummary:
    stats: dict
    results: list[SourceResult]
    jobs: list[Job]
    seconds: float


def collect_one(src: Source, client: PoliteClient, s: Settings, today: dt.date) -> tuple[SourceResult, list[Job]]:
    t0 = time.monotonic()
    res = SourceResult(row=src.row, company=src.company, url=src.url, status="ok")
    kept: list[Job] = []
    source = {"url": src.url, "company": src.company, "_deadline": t0 + s.max_seconds_per_site,
              "_follow": s.follow_links_per_site}
    try:
        raws, res.how = collect(source, client, max_jobs=s.max_jobs_per_site)
        res.found = len(raws)
        for raw in raws:
            job, why = clean(raw, src.url, today, india_only=s.india_only, it_only=s.it_jobs_only,
                             exclude_internships=s.exclude_internships, max_age_days=s.max_age_days)
            if job:
                kept.append(job)
            else:
                res.dropped[why] = res.dropped.get(why, 0) + 1
        res.kept = len({j.id for j in kept})
        if not raws:
            res.status = "empty"
            res.error = ("no job listings found on this page; it may load jobs with JavaScript, need a login, "
                         "or have no openings")
    except (BlockedError, UnsupportedSource) as e:
        res.status, res.error = "blocked", str(e)
    except Exception as e:  # noqa: BLE001 - one bad site must never stop the run
        res.status, res.error = "failed", (str(e) or type(e).__name__)[:300]
        if not str(e):
            res.error += " " + traceback.format_exc(limit=1)[-200:]
    res.seconds = time.monotonic() - t0
    return res, kept


def run(s: Settings, *, download=None, limit: int | None = None, client: PoliteClient | None = None,
        now: dt.datetime | None = None, log=print, db=None, match_after: bool = True) -> RunSummary:
    """Collect from every link. With a database (`db`), save the jobs and prepare every candidate's
    board; without one, only the link report is written (useful for testing links)."""
    now = now or dt.datetime.now(IST)
    today = now.date()
    t0 = time.monotonic()
    excel = read_sources(s.excel_file, s.excel_sheet, s.url_column, s.company_column)
    sources = excel.sources[:limit] if limit else excel.sources
    log(f"Read {len(excel.sources)} career links from {s.excel_file.name}"
        + (f" ({len(excel.skipped)} skipped: invalid or repeated)" if excel.skipped else "")
        + (f"; collecting the first {len(sources)}" if limit else ""))
    own_client = client is None
    client = client or PoliteClient(s.user_agent, s.delay_seconds, timeout=s.timeout_seconds)
    results: list[SourceResult] = []
    fresh: list[Job] = []
    try:
        with ThreadPoolExecutor(max_workers=max(1, s.workers)) as pool:
            futures = {pool.submit(collect_one, src, client, s, today): src for src in sources}
            for n, fut in enumerate(as_completed(futures), 1):
                res, jobs = fut.result()
                results.append(res)
                fresh.extend(jobs)
                mark = {"ok": "ok     ", "empty": "empty  ", "failed": "FAILED ", "blocked": "blocked"}[res.status]
                log(f"[{n:>4}/{len(sources)}] {mark} {res.company[:28]:28} {res.found:>4} found, {res.kept:>3} shown"
                    + (f"  ({res.error[:70]})" if res.error and res.status != "ok" else ""))
    finally:
        if own_client:
            client.close()
    for row, value, why in excel.skipped:
        results.append(SourceResult(row=row, company="", url=value, status="skipped", error=why))
    if db is not None:
        from .match import match_candidates
        from .sync import save_jobs
        jobs = save_jobs(db, fresh, results, today, s.keep_unseen_days, s.max_age_days)
    else:
        jobs = merge({}, fresh, results, today, s.keep_unseen_days, s.max_age_days)
    stats = save_report(s.data_dir, jobs, results, s.locations, now, saved_to_database=db is not None)
    secs = time.monotonic() - t0
    log(f"\nDone in {secs / 60:.1f} min: {stats['jobs']} open IT jobs in India from {stats['companies']} companies "
        f"({stats['new_today']} new today). Links: {stats['links_working']} working, {stats['links_empty']} no jobs "
        f"found, {stats['links_failed']} failed, {stats['links_blocked']} blocked"
        + (f", {stats['links_skipped']} skipped in the Excel file." if stats['links_skipped'] else "."))
    log(f"Link report: {s.data_dir / 'link_report.csv'}")
    if db is None:
        log("Jobs were NOT saved: the database is not set up yet (.env). This run only checked the links.")
    elif match_after:
        match_candidates(db, s, changed_only=False, today=today, log=log, download=download)
    return RunSummary(stats, results, jobs, secs)

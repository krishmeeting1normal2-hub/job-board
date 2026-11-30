"""Placement Job Board — command line.

    python -m jobboard check-excel [FILE]      check the Excel file without visiting any site
    python -m jobboard try URL                 show what one career page gives (nothing is saved)
    python -m jobboard collect [--limit 20]    collect jobs from every link, save them, prepare every board
    python -m jobboard collect --report-only   only check the links (nothing saved to the database)
    python -m jobboard match [--changed-only]  read new resumes, then prepare candidates' boards again
    python -m jobboard worker [--every 5]      keep reading new resumes / profile changes (local alternative to GitHub)
    python -m jobboard resume FILE             show what is read from one resume (PDF/DOCX; nothing is saved)
    python -m jobboard doctor                  check the database connection
    python -m jobboard configure-site          write site/config.js from .env (for the website)
    python -m jobboard serve                   open the portal on this computer (http://localhost:8000)
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path


def _resume(path: Path) -> int:
    from .resume import ResumeError, extract_text, parse_resume
    if not path.exists():
        print(f"Problem: file not found: {path}")
        return 2
    try:
        text = extract_text(path.read_bytes(), path.name)
    except ResumeError as err:
        print(f"Could not read the resume: {err}")
        return 1
    r = parse_resume(text)
    src = {"dates": "from the work-history dates", "stated": "as written in the resume", "none": "none found"}
    print(f"Resume: {path.name} ({r.chars} characters of text)")
    print(f"  Level:            {r.level}")
    print(f"  Experience:       {r.years:g} years ({src.get(r.years_source, r.years_source)})")
    print(f"  Suggested roles:  {', '.join(r.target_roles) or '-'}")
    print(f"  Previous roles:   {', '.join(r.previous_roles) or '-'}")
    print(f"  Skills ({len(r.skills):>2}):       {', '.join(r.skills) or '-'}")
    print(f"  Tools:            {', '.join(r.tools) or '-'}")
    print(f"  Education:        {', '.join(r.degrees) or '-'}" + (f" (graduated {r.grad_year})" if r.grad_year else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jobboard", description="Placement Job Board")
    ap.add_argument("--settings", type=Path, help="settings file (default config/settings.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="collect jobs from every link in the Excel file")
    c.add_argument("--limit", type=int, help="only the first N links (for a quick test)")
    c.add_argument("--workers", type=int, help="sites collected at the same time")
    c.add_argument("--report-only", action="store_true", help="only check links; save nothing to the database")
    m = sub.add_parser("match", help="prepare candidates' job boards from the saved jobs")
    m.add_argument("--changed-only", action="store_true", help="only candidates who changed their profile")
    w = sub.add_parser("worker", help="keep reading new resumes and profile changes")
    w.add_argument("--every", type=float, default=5, help="minutes between checks (default 5)")
    rs = sub.add_parser("resume", help="show what is read from one resume file")
    rs.add_argument("file", type=Path)
    sub.add_parser("doctor", help="check the database connection")
    sub.add_parser("configure-site", help="write site/config.js from .env")
    t = sub.add_parser("try", help="test one career page")
    t.add_argument("url")
    e = sub.add_parser("check-excel", help="check the Excel file")
    e.add_argument("file", nargs="?", type=Path)
    sv = sub.add_parser("serve", help="show the board on this computer")
    sv.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)

    from .settings import load_settings
    s = load_settings(a.settings)
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles
        except Exception:  # noqa: BLE001
            pass

    from .settings import SetupError, require_database

    def open_db():
        from .db import DB
        require_database(s)
        return DB(s.supabase_url, s.supabase_service_key)

    if a.cmd == "collect":
        from .collect import run
        if a.workers:
            s.workers = a.workers
        db = None
        if not a.report_only:
            if s.supabase_url and s.supabase_service_key:
                db = open_db()
            else:
                print("Database not set up yet (.env missing): checking links only, nothing will be saved.\n")
        try:
            from .resumes import storage_downloader
            summary = run(s, limit=a.limit, db=db, download=storage_downloader(s) if db else None)
        except (FileNotFoundError, ValueError) as err:
            print(f"Problem with the Excel file: {err}")
            return 2
        except SetupError as err:
            print(f"Problem: {err}")
            return 2
        finally:
            if db:
                db.close()
        return 0 if summary.stats["links_working"] or not summary.results else 1

    if a.cmd in ("match", "doctor"):
        try:
            db = open_db()
        except SetupError as err:
            print(f"Problem: {err}")
            return 2
        from .db import DBError
        try:
            if a.cmd == "doctor":
                c = db.select("candidates", "id", limit="1000")
                j = db.select("jobs", "id", status="eq.active", limit="1000")
                print(f"OK: connected to {s.supabase_url}. Candidates: {len(c)}{'+' if len(c) == 1000 else ''}, "
                      f"open jobs: {len(j)}{'+' if len(j) == 1000 else ''}.")
                return 0
            from .match import match_candidates
            from .resumes import storage_downloader
            match_candidates(db, s, changed_only=a.changed_only, download=storage_downloader(s))
            return 0
        except DBError as err:
            print(f"Database problem: {err}\nCheck SUPABASE_URL / SUPABASE_SERVICE_KEY and that supabase/schema.sql was run.")
            return 2
        finally:
            db.close()

    if a.cmd == "resume":
        return _resume(a.file)

    if a.cmd == "worker":
        import time
        try:
            db = open_db()
        except SetupError as err:
            print(f"Problem: {err}")
            return 2
        from .db import DBError
        from .match import match_candidates
        from .resumes import storage_downloader
        dl = storage_downloader(s)
        print(f"Watching for new resumes and profile changes every {a.every:g} min. Press Ctrl+C to stop.")
        try:
            while True:
                try:
                    match_candidates(db, s, changed_only=True, download=dl,
                                     log=lambda m: print(dt.datetime.now().strftime("%H:%M ") + m))
                except DBError as err:
                    print(f"Database problem (will retry): {err}")
                time.sleep(a.every * 60)
        except KeyboardInterrupt:
            print("Stopped.")
            return 0
        finally:
            db.close()

    if a.cmd == "configure-site":
        from .siteconfig import write_site_config
        try:
            path = write_site_config(s)
        except SetupError as err:
            print(f"Problem: {err}")
            return 2
        print(f"Wrote {path}. The website now talks to {s.supabase_url}.")
        return 0

    if a.cmd == "try":
        return _try(a.url, s)

    if a.cmd == "check-excel":
        from .classify import classify_url
        from .excel import read_sources
        path = a.file or s.excel_file
        try:
            r = read_sources(path, s.excel_sheet if not a.file else "", s.url_column, s.company_column)
        except (FileNotFoundError, ValueError) as err:
            print(f"Problem: {err}")
            return 2
        kinds: dict[str, int] = {}
        for src in r.sources:
            k = classify_url(src.url).ats_kind
            kinds[k] = kinds.get(k, 0) + 1
        print(f"{len(r.sources)} career links ready, {len(r.skipped)} skipped.")
        for row, value, why in r.skipped:
            print(f"  Excel row {row}: {why}: {value}")
        print("By type: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda x: -x[1])))
        return 0

    if a.cmd == "serve":
        from .server import serve
        serve(s.site_dir, a.port)
        return 0

    return 0


def _try(url: str, s) -> int:
    import time
    from .collectors import collect
    from .excel import company_from_url
    from .http import FetchError, PoliteClient
    from .normalize import clean
    today = dt.date.today()
    source = {"url": url, "company": company_from_url(url), "_deadline": time.monotonic() + s.max_seconds_per_site,
              "_follow": s.follow_links_per_site}
    with PoliteClient(s.user_agent, s.delay_seconds, timeout=s.timeout_seconds) as client:
        try:
            raws, how = collect(source, client, max_jobs=s.max_jobs_per_site)
        except FetchError as e:
            print(f"Could not read this page: {e}")
            return 1
    print(f"{source['company']}: read as '{how}', {len(raws)} job(s) found\n")
    shown = 0
    for raw in raws[:60]:
        job, why = clean(raw, url, today, india_only=s.india_only, it_only=s.it_jobs_only,
                         exclude_internships=s.exclude_internships, max_age_days=s.max_age_days)
        if job:
            shown += 1
            print(f"SHOW  {job.title[:48]:48} | {job.location[:26]:26} | {','.join(job.tags):18} | {job.level}")
        else:
            print(f"DROP  {raw.title[:48]:48} | {raw.location[:26]:26} | {why}")
    if not raws:
        print("No job listings found. The page may load jobs with JavaScript or need a login. "
              "Look for a link to the company's job search (Workday, Greenhouse, Lever...) and use that instead.")
    else:
        print(f"\n{shown} of {min(len(raws), 60)} would be shown on the board.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

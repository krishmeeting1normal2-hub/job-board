# Placement Job Board

A job portal for the placement team's candidates.

1. **Sign up and log in.** A candidate signs up with their email, enters the 6-digit code sent to that
   email, sets a password, and from then on logs in with email and password. Forgotten passwords use the
   same code flow.
2. **Resume and profile.** The candidate uploads their resume (PDF or Word, up to 2 MB). The agent reads
   their technical skills, tools, total years of experience (from the work-history dates), previous job
   roles and education, and suggests roles. The candidate can check and correct this on the profile page,
   or fill in roles, skills and experience by hand instead.
3. **Their own jobs.** Every morning the agent visits the company career pages in
   `config/career_links.xlsx`, collects the IT openings in India, and matches them to every candidate's
   resume and profile. On login the board opens with the newest jobs first and says how many are new today. A Java candidate sees only Java-related jobs. Each candidate sees only their own list; the
   database enforces this.
4. **Filter and apply.** Location buttons (**Bangalore, Chennai, Coimbatore, Hyderabad, Other India**),
   posting date (today, 3, 7, 30 days), work mode, and sorting (newest or best match). Every job has an
   *Apply* button that opens it on the company's own site.

Matching is flexible, as agreed: missing two or three skills does not hide a job, and a candidate up to
about 1.5 years below the asked experience still sees it (further below: shown as a *Possible match*;
more than 3 years below: not shown). Unrelated roles are never shown.

Everything runs on free services: Supabase (logins and database), GitHub (daily collection),
Cloudflare Pages (the website), Brevo (the code emails).

## Get started

Follow **`docs/SETUP.md`**. In short:

| Step | What | Time |
| --- | --- | --- |
| 1 | Install Python, run `setup.bat` | 10 min |
| 2 | Test your career links (no database needed): `collect.bat --report-only` | 30 min (runs by itself) |
| 3 | Create the Supabase project, run `supabase/schema.sql`, set up code emails | 40 min |
| 4 | Fill `.env`, run `configure-site`, then `serve.bat` and sign up as a test candidate | 15 min |
| 5 | `collect.bat` to load real jobs and prepare boards | 30 min |
| 6 | Put it online: GitHub (daily runs) and Cloudflare Pages (website) | 40 min |

## Folder contents

| Path | What it is |
| --- | --- |
| `config/career_links.xlsx` | Your list of career pages (sheet *Working Links*, column *Career URL*) |
| `config/settings.toml` | Location buttons, filters (India only, IT only), matching flexibility, collection speed |
| `.env` (you create it from `.env.example`) | Supabase address and keys. Never share or commit it |
| `jobboard/` | The agent (Python): Excel reading, collectors, cleaning, saving jobs, reading resumes (`resume.py`, `resumes.py`), matching candidates |
| `jobboard/matching_engine/` | The flexible matching rules (role, skills, experience) |
| `site/` | The portal: `login.html`, `profile.html`, `index.html` (my jobs), `status.html` (link report for the team) |
| `supabase/schema.sql` | Database tables, the private resume storage, and the security rules that keep each candidate's data private |
| `supabase/upgrade_add_resumes.sql` | Only if you ran an earlier `schema.sql` before resumes were added |
| `supabase/functions/refresh-my-jobs/` | Starts resume reading and matching as soon as a candidate uploads a resume or saves their profile |
| `.github/workflows/` | Daily collection (06:00 India time), hourly matching for changed profiles, tests |
| `tests/` | 114 Python tests, 14 database security checks, 25 website tests; sample resumes in `tests/resumes/` |
| `*.bat` | Double-click helpers for Windows |
| `docs/` | `SETUP.md` (step by step), `HOW_IT_WORKS.md` (details, settings, limits) |

## Commands

```
python -m jobboard check-excel              check the Excel file without visiting any site
python -m jobboard try URL                  what one career page gives (nothing saved)
python -m jobboard collect --report-only    check every link; save nothing
python -m jobboard collect [--limit N]      collect jobs, save them, prepare every candidate's board
python -m jobboard match [--changed-only]   read new resumes, prepare boards again
python -m jobboard resume FILE              what is read from one resume (PDF/DOCX; nothing saved)
python -m jobboard worker                   keep reading new resumes every 5 min on this PC (instead of GitHub)
python -m jobboard doctor                   check the database connection
python -m jobboard configure-site           write site/config.js from .env
python -m jobboard serve                    open the portal at http://localhost:8000
```

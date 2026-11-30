# How the job board works

## The flow

```
config/career_links.xlsx ──► collect (every morning) ──► Supabase: jobs ──► match ──► Supabase: matches
                              visits sites, cleans                             │ per candidate profile
                                                                               ▼
     candidate ──► login.html (email + code + password) ──► profile.html ──► index.html (my jobs)
                                               upload resume / save profile starts reading + matching
                                               (refresh-my-jobs → match: read new resumes, then match)
```

Candidates only ever read through Supabase with their own login. The database's row-level security
returns a candidate's own profile, their own matches, and only the jobs matched to them. Even someone who
edits the page's code in their browser cannot read another candidate's jobs or profile.

1. **Read the Excel file** (`jobboard/excel.py`). Sheet *Working Links*, column *Career URL*. Invalid
   addresses and repeated links are skipped and listed in the report with their Excel row number.
   An optional *Company* column sets the company name.
2. **Visit each site** (`jobboard/collect.py`), 16 at a time. Each site is handled on its own: one slow or
   broken site never stops the run. Each site has a 2-minute time limit.
3. **Read the jobs** (`jobboard/collectors/`). The collector picks the right method for each link:

| Kind of site | How jobs are read |
| --- | --- |
| Workday (`myworkdayjobs.com`) | Workday's public job search, searching for India first |
| Greenhouse, Lever, SmartRecruiters, Ashby | Their public job board feeds |
| Oracle Recruiting (`/sites/CX_1`) | Oracle's public job search |
| Eightfold (`careers?pid=...`) | Eightfold's public job search, filtered to India |
| Phenom (`.../search-results`) | Job data embedded in the page |
| Company page with an embedded Greenhouse / Lever / Ashby / SmartRecruiters / Workday board | Detected in the page, then read from that board |
| Company page with schema.org job data | Read from the page |
| Other company pages | Links that look like job pages are opened (up to 12 per site) and read |
| Naukri, LinkedIn and similar portals | Not collected (their terms do not allow it); marked **Blocked** |

4. **Clean and filter** (`jobboard/normalize.py`, `jobboard/locations.py`). For each job: tidy the title,
   find skills and experience in the text, decide *fresher* or *experienced*, find the work mode, and tag
   the location. Jobs are **dropped** (and counted in the report) when they are outside India, not an IT
   role, internships, posted more than 30 days ago, past their deadline, or marked closed.
5. **Merge with yesterday** (`jobboard/store.py`). Each job keeps the date the board **first saw** it.
   Jobs that disappeared from a site that was read successfully are removed (filled or closed). If a site
   could not be read today, its jobs stay for 3 more days. The same job found on two sites is shown once.
6. **Save** the open jobs to the database (`jobboard/sync.py`); jobs that closed are marked closed and
   leave every board. The link report is written to `site/data/` for the team.
7. **Match** (`jobboard/match.py`): every candidate with a complete profile gets their list (below).

## Reading resumes

When a candidate uploads a resume, the file goes to the private `resumes` storage folder
(`<candidate id>/resume-<time>.pdf`). The next matching run (started at once by `refresh-my-jobs`, or the
hourly run) reads it first (`jobboard/resumes.py`, `jobboard/resume.py`):

1. **Text.** PDF (first 12 pages) with *pypdf*, Word `.docx` (paragraphs and tables) with *python-docx*.
   Scanned images, damaged files, old `.doc` files and files over 2 MB get a clear message on the profile page.
2. **Sections.** Headings such as *Experience*, *Internships*, *Education*, *Skills*, *Projects* split the text.
3. **Experience in years.** Date ranges in the work-experience section (`Jun 2021 – Present`,
   `07/2019 - 05/2021`, `2018 - 2020`) are added up; overlapping jobs count once; internships and
   academic projects are left out. If there are no dates, a sentence like *4.5 years of experience* is
   used. Rounded to the nearest half year. Under half a year means *fresher*.
4. **Skills and tools** from the same skills list the job cleaner uses (so the words match the jobs).
5. **Previous roles** (job titles in the experience section) and **education** (B.E, B.Tech, MCA,
   M.Sc... and the graduation year).
6. **Suggested roles.** From the previous titles and skills (for example a Spring Boot developer →
   *Java Developer*).

Only this summary is saved (`candidates.resume_data`); the file is read in memory and never copied
elsewhere. No AI service is used for this, so nothing leaves your Supabase and GitHub.

**What matching uses:** the candidate's own answers on the profile page come first; the resume fills
whatever they left empty. Skills are the resume's and the profile's together. So a candidate can rely on
the resume alone, or correct it (for example change the years) and their answer wins.

## How each candidate's jobs are chosen

From the resume and profile: roles (up to 3), skills, and fresher (graduation year) or experienced (years).

1. **Role first.** Each role on the profile list belongs to a role family (Java backend, Python backend,
   QA automation, DevOps / cloud, data analyst...). A candidate sees jobs of their families and closely
   related ones only: a *Java Developer* also sees *Java Full Stack* and generic *Software Engineer* jobs
   whose skills point to Java, but never Python, testing or data jobs. Unrelated roles are never shown,
   however many skills overlap.
2. **Skills.** The score rises with the share of the job's skills the candidate has. Related skills count
   partly (MySQL for SQL). Missing two or three skills lowers the score but does not hide the job; a job is
   hidden only when less than 40% of its skills are covered.
3. **Experience.** Up to 1.5 years below the asked experience costs little. Further below is shown as a
   *Possible match*; more than 3 years below is not shown. Freshers see fresher jobs and entry-level jobs
   (0–1 or 0–2 years) only; candidates with up to 1.5 years also see fresher jobs.
4. **Freshers' batch.** If a job names graduation years (for example "2025 / 2026 batch"), only those
   graduates see it.
5. **Strength label** on every job: *Strong match* (85+), *Good match* (70–84), *Possible match* (55–69).
   *Best match first* sorting uses this score.

Location and work mode do not decide which jobs a candidate gets; candidates use the location buttons and
work mode filter on the board instead.

When a candidate saves their profile, the portal calls `refresh-my-jobs`, which starts the *Match
candidates* workflow; their list is ready in a few minutes. Without that function, the hourly matching
run picks the change up.

The flexibility is set in `config/settings.toml` under `[matching]` (`show_from_score`,
`experience_tolerance_years`, `max_experience_gap_years`, `fresher_batch_window`). After changing it run
`python -m jobboard match` (or wait for the next morning).

## Location buttons

| Button | Jobs shown |
| --- | --- |
| Bangalore | Bengaluru / Bangalore, including areas such as Whitefield, Electronic City, Manyata |
| Chennai | Chennai, including Sholinganallur, Siruseri, Guindy, Taramani, Perungudi |
| Coimbatore | Coimbatore |
| Hyderabad | Hyderabad and Secunderabad, including HITEC City, Gachibowli, Madhapur |
| Other India | Any other Indian city or state, "India", "Multiple locations" in India, and remote jobs for India |

A job listed for several cities appears under each of them. Candidates can select several buttons at
once (for example Chennai and Coimbatore). When a job gives no location, the address of the career page is
used as a hint (for example `/location/bengaluru-jobs/`); if there is still no hint, the job is left out.

To change the buttons, edit `locations` in `config/settings.toml`, for example
`locations = ["Bangalore", "Chennai", "Coimbatore", "Hyderabad", "Pune"]`. Spellings that the collector
recognises for each city are in `jobboard/locations.py` (`CITY_ALIASES`); add a new city there too.

## The dates candidates see

A candidate's board lists each job under the date the company posted it. When a site does not give a posting date,
the job is listed under the day the board first found it. "New" marks jobs first found today.
The date buttons (Today, 3, 7, 30 days) use the same date.

## Settings (`config/settings.toml`)

| Setting | Default | Meaning |
| --- | --- | --- |
| `workers` | 16 | Websites collected at the same time |
| `delay_seconds` | 1.5 | Pause between two requests to the same website (politeness) |
| `max_seconds_per_site` | 120 | Give up on a slow site after this long |
| `follow_links_per_site` | 12 | For plain company pages: job pages opened per site |
| `max_jobs_per_site` | 150 | Upper limit per site (large employers list thousands worldwide) |
| `india_only` | true | Keep only jobs in India (and remote for India) |
| `it_jobs_only` | true | Keep only IT and software roles. Set to false to include every role |
| `exclude_internships` | true | Leave out internships |
| `max_age_days` | 30 | Hide jobs older than this |
| `keep_unseen_days` | 3 | Keep a site's jobs this long when the site cannot be reached |
| `[matching] show_from_score` | 55 | Lowest match score shown on a board |
| `[matching] experience_tolerance_years` | 1.5 | Experience gap that costs little |
| `[matching] max_experience_gap_years` | 3 | Beyond this gap a job is not shown |
| `[matching] fresher_batch_window` | 2 | Freshers: graduated this year or up to this many years before |

## Improving coverage

After a full run, open the **Career link report** and filter by **No jobs found**. For each such company:

1. Open the link in a browser and click through to the list of open positions.
2. Look at the address bar. If it contains `myworkdayjobs.com`, `greenhouse.io`, `lever.co`,
   `smartrecruiters.com`, `ashbyhq.com`, `/sites/CX`, `careers?pid=` or ends in `search-results`, put
   **that** address in the Excel file instead.
3. Test it: `try.bat NEW-ADDRESS`. If jobs appear, save the Excel file.

Sites that only show jobs after logging in (for example some Darwinbox portals) cannot be collected.

## Being a good visitor

The collector identifies itself, obeys each site's `robots.txt`, waits between requests to the same site,
does not log in, and does not try to get around blocks. When a site says no, the link is marked
**Blocked** and skipped.

## Tests

* `python -m pytest` — 114 tests, including 12 on resume reading (Word and PDF files, scanned and
  oversized files, overlapping jobs, internships, stated years, a resume-only candidate getting the right
  jobs), including the 50 tests of the flexible matching rules, plus: reading your real Excel file, company names, location tags, every
  collector type (saved copies of each platform's data format, so no internet is needed), cleaning
  rules, full collection runs on consecutive days, and matching: a Java candidate gets only Java jobs, a
  Python candidate only Python jobs, freshers only fresher and entry-level jobs, and a profile change
  replaces the old list.
* `tests/db/rls_test.sql` — 14 database security checks on a real Postgres: sign-up creates a profile, a
  candidate sees only their own matched open jobs, cannot read another candidate's jobs or profile,
  cannot add matches or change matching fields, can upload a resume only into their own folder, cannot
  mark it as read themselves, a read resume alone completes the profile, and logged-out visitors see nothing.
* `cd tests/js && npm install && npm test` — 25 website tests (5 on resume upload: file type and size
  checks, upload and the *Reading...* state, filling empty fields without overwriting the candidate's
  answers, replacing a resume, unreadable files, and the board waiting for a resume) in a simulated browser: logged-out visitors
  go to login, sign-up with the 6-digit code, wrong code / weak password messages, login errors,
  forgot password, profile checks and saving, the board showing only the candidate's jobs, location /
  date / work mode / sort filters, safe apply links, and log out.

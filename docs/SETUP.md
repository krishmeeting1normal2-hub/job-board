# Setup guide

Six parts, in order. Each step says **what**, **how** and **why**. Everything is free; do not add a
payment card anywhere. Use the placement team's shared email for every account, so access does not depend
on one person.

---

## Part 1 — Install and prepare (10 minutes)

1. **Python 3.12** from python.org. On the first installer screen tick **"Add python.exe to PATH"**.
2. Unzip the project, for example to `C:\Projects\job-board`.
3. Double-click **`setup.bat`**. It creates a private Python environment (`.venv`), installs the
   packages, and checks the Excel file. Expected: `1168 career links ready, 10 skipped`.

Mac / Linux: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt`,
then use the `python -m jobboard ...` commands instead of the `.bat` files.

## Part 2 — Test your career links (no database needed)

Open a Command Prompt in the folder and run:

```
collect.bat --report-only
```

It visits every link (16 websites at a time, 20–40 minutes) and writes a report, but saves no jobs.
Then run `serve.bat` and open **http://localhost:8000/status.html**, or open `site\data\link_report.csv`
in Excel. For each link it shows *Working*, *No jobs found*, *Failed*, *Blocked* or *Skipped*, how many
jobs were found and kept, and what to do about problems.

**Why first:** you can improve the Excel list (see *Improving coverage* in `HOW_IT_WORKS.md`) while you set
up the rest. To test one link: `try.bat https://careers.example.com/jobs`.

## Part 3 — Database and logins (Supabase, 40 minutes)

### 3a. Create the project
1. supabase.com → sign up → **New project**. Name `job-board`, region **Mumbai**, save the database
   password somewhere safe.
2. **SQL Editor → New query** → paste everything from `supabase/schema.sql` → **Run**. Expect "Success".

*Why:* this creates the candidates, jobs and matches tables, a **private** storage folder called
`resumes` (each candidate can upload and open only their own file; PDF or .docx, up to 2 MB), and the
security rules that let each candidate read only their own profile, resume and jobs.

Check: **Storage** in the left menu now shows a bucket named `resumes` marked *Private*.

(Already ran an older `schema.sql` from an earlier version of this project? Run
`supabase/upgrade_add_resumes.sql` instead of running `schema.sql` again.)

### 3b. Email for the 6-digit codes (Brevo)
Supabase's built-in email is only for testing (a few emails an hour), so connect a free email service:

1. brevo.com → sign up (free plan: 300 emails a day).
2. **Senders, Domains & Dedicated IPs → Senders → Add a sender** with the placement team's email, and
   click the confirmation link Brevo emails you.
3. **SMTP & API → SMTP** tab: note the *login* and click **Generate a new SMTP key**. Copy it now.
4. In Supabase: **Authentication → Emails → SMTP Settings → Enable custom SMTP**:
   host `smtp-relay.brevo.com`, port `587`, username = Brevo SMTP login, password = SMTP key,
   sender email = the verified sender, sender name `Placement Job Board`.
5. **Authentication → Rate Limits**: set *emails sent per hour* to 100.

### 3c. Sign-up settings
1. **Authentication → Sign In / Providers → Email**: Email enabled; *Confirm email* on;
   **Email OTP length 6**; **Email OTP expiration 600** seconds (10 minutes).
2. **Authentication → Emails → Templates**: in **both** *Confirm signup* and *Magic Link*, replace the
   message with the text below (so candidates get a code, not a link). Subject: `Your Placement Job Board code`.

```html
<h2>Your verification code</h2>
<p>Enter this code on the Placement Job Board:</p>
<p style="font-size:28px;font-weight:bold;letter-spacing:6px">{{ .Token }}</p>
<p>The code expires in 10 minutes. If you did not ask for it, ignore this email.</p>
```

3. **Authentication → URL Configuration → Site URL**: `http://localhost:8000` for now (change it in Part 6).

*Who can sign up:* anyone who has the portal's address. To close sign-ups later (for example after all
candidates have joined), turn off *Allow new users to sign up* on the same Supabase page.

### 3d. Keys
**Project Settings → API**. You need three values: the **Project URL**, the **anon public** key and the
**service_role** key (secret).

## Part 4 — Connect and try it on your PC (15 minutes)

1. Copy `.env.example` to `.env` in the project folder and fill in the three values from 3d.
2. Command Prompt in the folder:
```
.venv\Scripts\activate
python -m jobboard doctor           (expect: OK: connected to ...)
python -m jobboard configure-site   (writes site\config.js for the website)
```
3. Double-click **`serve.bat`**. The browser opens the login page.
4. Click **Sign up**, use your own email, enter the code from the email, choose a password.
5. On the profile page click **Upload resume** and choose a PDF or Word resume. The page says
   *Reading...*. On your PC nothing reads it yet, so in a second Command Prompt run
   `python -m jobboard match --changed-only` (or leave `python -m jobboard worker` running). The page then
   shows what was found (experience, suggested roles, previous roles, skills, tools, education) and fills
   in the empty fields. Correct anything that is wrong and click **Save changes**.
6. The board says it is finding jobs. Load jobs now (Part 5), then refresh the page.

Want to see what the agent reads from a resume before candidates use it? Run
`python -m jobboard resume "C:\path\to\cv.pdf"`. Nothing is saved.

`.env` holds the secret key: it is listed in `.gitignore`, so Git never uploads it. `site/config.js`
holds only the public values and is meant to be published.

## Part 5 — Load real jobs (30 minutes, runs by itself)

Double-click **`collect.bat`** (or `collect.bat --limit 50` for a quick try). It collects from every link,
saves the jobs, then prepares every candidate's board. Refresh the portal to see your jobs.

To prepare boards again without collecting (for example after changing `[matching]` in
`config/settings.toml`): `python -m jobboard match`.

## Part 6 — Put it online (40 minutes, once)

### 6a. GitHub: daily collection with laptops off
1. github.com → **New repository** `job-board`, **Private**, no README.
2. Install Git (git-scm.com). In the project folder:
```
git init
git add .
git commit -m "Placement job board"
git branch -M main
git remote add origin https://github.com/YOUR-ACCOUNT/job-board.git
git push -u origin main
```
3. Repository **Settings → Secrets and variables → Actions → New repository secret**:
   `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` (same values as in `.env`).
4. **Settings → Actions → General → Workflow permissions → Read and write permissions** → Save.
5. **Actions** tab → enable workflows → **Collect jobs → Run workflow** (try `30` links first).

What runs automatically:

| Workflow | When | What |
| --- | --- | --- |
| Collect jobs | 06:00 India time daily | Collect from every link, save jobs, prepare every board, update the link report |
| Match candidates | Hourly 06:45–22:45, and right after a profile is saved | Prepare boards for candidates who changed their profile |
| Tests | Every change to the code | All tests |

Free limit for a private repository: 2,000 minutes a month. The daily collection uses about 20–40
minutes; each matching run about 1 minute. Check **Settings → Billing → Usage** after the first week.
If it gets close, change the hourly `cron` line in `.github/workflows/match.yml` to every 2 hours
(`"15 1-17/2 * * *"`).

### 6b. Jobs ready a few minutes after a profile is saved (Edge Function)
Without this step, new profiles still get their jobs at the next hourly run.

1. GitHub → your picture → **Settings → Developer settings → Fine-grained tokens → Generate new token**:
   only the `job-board` repository, permission **Actions: Read and write**, expiry 1 year (put a calendar
   reminder to renew it).
2. In the project folder (Node.js needed: nodejs.org, LTS):
```
npx supabase login
npx supabase link --project-ref YOUR-PROJECT-REF
npx supabase secrets set GH_REPO=YOUR-ACCOUNT/job-board GH_DISPATCH_TOKEN=github_pat_...
npx supabase functions deploy refresh-my-jobs
```
(`YOUR-PROJECT-REF` is the part before `.supabase.co` in your Project URL.)

### 6c. The website (Cloudflare Pages)
1. dash.cloudflare.com → sign up → **Workers & Pages → Create → Pages → Connect to Git** → choose
   `job-board`.
2. Build settings: **Framework preset** None, **Build command** empty, **Build output directory** `site`.
3. **Save and Deploy**. You get an address like `https://job-board.pages.dev`.
4. In Supabase **Authentication → URL Configuration**, set **Site URL** to that address.
5. Share `https://job-board.pages.dev/login.html` with candidates. The team's link report is at
   `https://job-board.pages.dev/status.html`.

Every push to GitHub (including the daily link report) republishes the site automatically.

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| The portal says it is not connected to its database | Run `python -m jobboard configure-site`, then refresh |
| No code email arrives | Check spam; check Brevo sender is verified; Supabase **Logs → Auth** shows the error |
| "That code is wrong or has expired" | Codes last 10 minutes; use *Send a new code* |
| "Too many attempts" | Supabase limits code emails per hour (3b step 5); wait a minute |
| Resume says *Reading...* for a long time | Nothing ran the matching yet: check **Actions → Match candidates** (6b makes it start at once), or run `python -m jobboard match --changed-only` |
| "This file looks like a scanned image" | The resume is a photo/scan with no text. Ask the candidate for the PDF exported from Word / Google Docs, or to fill the form by hand |
| Resume read but years or roles look wrong | The candidate corrects them on the profile page; their own answers always win over the resume |
| Upload fails with a permission error | `schema.sql` (or the upgrade file) was not run, so the `resumes` bucket or its rules are missing |
| Board keeps saying "Finding jobs" | No matching run happened: check **Actions → Match candidates**, or run `python -m jobboard match --changed-only` |
| A candidate sees no jobs | No open jobs fit their roles today. They can add related roles or skills; more links in the Excel file also help |
| `python -m jobboard doctor` says the database has a problem | `.env` values wrong, or `schema.sql` was not run |
| GitHub run fails at *Save the link report* | Part 6a step 4 (Read and write permissions) |
| Many links show *No jobs found* | See *Improving coverage* in `HOW_IT_WORKS.md` |

-- =====================================================================
-- Placement Job Board — database (Supabase). Run once: SQL Editor → paste → Run.
-- Candidates sign up with email + code, keep a profile, and see only the jobs
-- matched to that profile. The collector (Python, service key) writes jobs and matches.
-- =====================================================================

-- ---------- candidates (one row per login) ----------------------------
create table public.candidates (
  id                uuid primary key references auth.users(id) on delete cascade,
  email             text not null unique,
  full_name         text,
  phone             text,
  preferred_roles   text[] not null default '{}',
  skills            text[] not null default '{}',
  level             text check (level in ('fresher', 'experienced')),
  experience_years  numeric(4,1) not null default 0 check (experience_years between 0 and 50),
  grad_year         int check (grad_year between 1990 and 2100),
  degree            text,
  resume_path       text,                              -- resumes/<candidate id>/resume.pdf|docx
  resume_name       text,                              -- original file name, shown to the candidate
  resume_status     text not null default 'none' check (resume_status in ('none', 'pending', 'done', 'failed')),
  resume_error      text,
  resume_data       jsonb,                             -- what was read from the resume (skills, years, roles, education)
  resume_uploaded_at  timestamptz,
  resume_processed_at timestamptz,
  profile_complete  boolean not null default false,
  needs_match       boolean not null default true,      -- profile changed since the last matching
  matched_at        timestamptz,                         -- when this candidate's jobs were last prepared
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

-- A candidate row is created automatically when someone signs up.
create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.candidates (id, email) values (new.id, lower(new.email))
  on conflict (id) do nothing;
  return new;
end $$;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- Saving the profile (or uploading a resume) queues re-matching. A profile is complete when the
-- candidate gave roles + skills + fresher/experienced, or when their resume has been read.
create or replace function public.candidates_before_update()
returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  if new.resume_path is distinct from old.resume_path and new.resume_path is not null then
    new.resume_status := 'pending';
    new.resume_error := null;
    new.resume_uploaded_at := now();
    new.needs_match := true;
  end if;
  new.profile_complete := (coalesce(array_length(new.preferred_roles, 1), 0) > 0
                           and coalesce(array_length(new.skills, 1), 0) > 0
                           and new.level is not null)
                          or (new.resume_status = 'done'
                              and coalesce(jsonb_array_length(new.resume_data -> 'skills'), 0) > 0);
  if (new.preferred_roles, new.skills, new.level, new.experience_years, new.grad_year, new.degree)
     is distinct from (old.preferred_roles, old.skills, old.level, old.experience_years, old.grad_year, old.degree)
     and current_user <> 'service_role' then
    new.needs_match := true;
  end if;
  return new;
end $$;
create trigger candidates_before_update before update on public.candidates
  for each row execute function public.candidates_before_update();

-- ---------- jobs (written by the collector) ---------------------------
create table public.jobs (
  id           text primary key,                 -- stable fingerprint from the collector
  title        text not null,
  company      text not null,
  location     text,
  tags         text[] not null default '{}',     -- bangalore | chennai | coimbatore | hyderabad | other
  url          text not null,
  posted       date,
  found        date not null,
  seen         date not null,
  level        text not null check (level in ('fresher', 'experienced')),
  exp_min      numeric(4,1),
  exp_max      numeric(4,1),
  skills       text[] not null default '{}',
  batches      int[] not null default '{}',
  mode         text check (mode in ('remote', 'hybrid', 'onsite')),
  remote       boolean not null default false,
  role_family  text,
  source       text,
  extra_links  text[] not null default '{}',
  status       text not null default 'active' check (status in ('active', 'closed'))
);
create index jobs_status_idx on public.jobs (status);

-- ---------- matches (written by the collector) ------------------------
create table public.matches (
  candidate_id    uuid references public.candidates(id) on delete cascade,
  job_id          text references public.jobs(id) on delete cascade,
  score           numeric(5,1) not null,
  band            text not null,
  matched_skills  text[] not null default '{}',
  missing_skills  text[] not null default '{}',
  exp_required    text,
  reasons         text[] not null default '{}',
  created_at      timestamptz not null default now(),
  primary key (candidate_id, job_id)
);
create index matches_candidate_idx on public.matches (candidate_id, score desc);

-- What a candidate's board reads: their matched, still-open jobs.
create view public.my_jobs with (security_invoker = true) as
select m.job_id as id, m.score, m.band, m.matched_skills, m.missing_skills, m.exp_required, m.reasons,
       j.title, j.company, j.location, j.tags, j.url, j.posted, j.found, j.level, j.exp_min, j.exp_max,
       j.skills, j.mode, j.remote
from public.matches m
join public.jobs j on j.id = m.job_id and j.status = 'active'
where m.candidate_id = auth.uid();

-- ---------- small state table for the "prepare my jobs now" button ----
create table public.agent_state (
  key    text primary key,
  value  timestamptz
);

-- =====================================================================
-- Row-level security: a candidate can only ever read their own profile,
-- their own matches, and the jobs matched to them.
-- =====================================================================
alter table public.candidates  enable row level security;
alter table public.jobs        enable row level security;
alter table public.matches     enable row level security;
alter table public.agent_state enable row level security;

create policy candidates_read_own on public.candidates for select to authenticated
  using (id = auth.uid());
create policy candidates_update_own on public.candidates for update to authenticated
  using (id = auth.uid()) with check (id = auth.uid());
-- candidates may edit only their profile fields, never the matching bookkeeping
revoke update on public.candidates from authenticated, anon;
grant update (full_name, phone, preferred_roles, skills, level, experience_years, grad_year, degree,
              resume_path, resume_name)
  on public.candidates to authenticated;
-- a candidate may only point resume_path at their own folder
alter table public.candidates add constraint resume_in_own_folder
  check (resume_path is null or resume_path like id::text || '/%');

create policy matches_read_own on public.matches for select to authenticated
  using (candidate_id = auth.uid());

create policy jobs_read_matched on public.jobs for select to authenticated
  using (exists (select 1 from public.matches m where m.job_id = jobs.id and m.candidate_id = auth.uid()));
-- agent_state: no policies = no access for candidates (the service key bypasses RLS)

-- =====================================================================
-- Resume storage: private bucket, files at resumes/<candidate id>/resume.pdf or .docx (max 2 MB).
-- Only the owner can upload, replace, read or delete their file; the collector uses the service key.
-- =====================================================================
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('resumes', 'resumes', false, 2097152,
        array['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'])
on conflict (id) do nothing;

create policy resumes_own_read on storage.objects for select to authenticated
  using (bucket_id = 'resumes' and (storage.foldername(name))[1] = auth.uid()::text);
create policy resumes_own_insert on storage.objects for insert to authenticated
  with check (bucket_id = 'resumes' and (storage.foldername(name))[1] = auth.uid()::text);
create policy resumes_own_update on storage.objects for update to authenticated
  using (bucket_id = 'resumes' and (storage.foldername(name))[1] = auth.uid()::text)
  with check (bucket_id = 'resumes' and (storage.foldername(name))[1] = auth.uid()::text);
create policy resumes_own_delete on storage.objects for delete to authenticated
  using (bucket_id = 'resumes' and (storage.foldername(name))[1] = auth.uid()::text);

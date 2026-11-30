-- Security and flow checks for supabase/schema.sql on a plain Postgres (see supabase_stub.sql).
\set ON_ERROR_STOP 1
insert into auth.users (email) values ('Asha@Test.local'), ('ravi@test.local');
do $$ begin
  assert (select count(*) from public.candidates) = 2, 'candidate rows created on signup';
  assert (select email from public.candidates order by email limit 1) = 'asha@test.local', 'email lower-cased';
  raise notice 'PASS 1: signup creates a candidate row';
end $$;

-- the collector (service role) writes jobs and matches
insert into public.jobs (id, title, company, tags, url, found, seen, level, status) values
  ('j1', 'Java Developer', 'Acme', '{bangalore}', 'https://a/1', '2026-11-27', '2026-11-27', 'experienced', 'active'),
  ('j2', 'Python Developer', 'Beta', '{chennai}', 'https://b/1', '2026-11-27', '2026-11-27', 'experienced', 'active'),
  ('j3', 'Old Java Job', 'Acme', '{bangalore}', 'https://a/2', '2026-11-01', '2026-11-20', 'experienced', 'closed');
insert into public.matches (candidate_id, job_id, score, band)
  select id, 'j1', 88, 'Excellent' from public.candidates where email = 'asha@test.local';
insert into public.matches (candidate_id, job_id, score, band)
  select id, 'j3', 80, 'Good' from public.candidates where email = 'asha@test.local';
insert into public.matches (candidate_id, job_id, score, band)
  select id, 'j2', 90, 'Excellent' from public.candidates where email = 'ravi@test.local';
select set_config('test.ravi', (select id::text from auth.users where email = 'ravi@test.local'), false);

create or replace function pg_temp.login(p_email text) returns void language plpgsql as $$
begin perform set_config('request.jwt.claim.sub', (select id::text from auth.users where lower(email) = p_email), false); end $$;

select pg_temp.login('asha@test.local');
set role authenticated;
do $$ begin
  assert (select count(*) from public.my_jobs) = 1, 'asha sees one open job';
  assert (select title from public.my_jobs) = 'Java Developer', 'only her own match';
  assert (select count(*) from public.jobs) = 2, 'jobs limited to her matches (incl. closed one)';
  assert not exists (select 1 from public.jobs where id = 'j2'), 'cannot read another candidate''s job';
  assert (select count(*) from public.matches) = 2 and (select count(*) from public.candidates) = 1, 'own rows only';
  raise notice 'PASS 2: a candidate sees only their own matched, open jobs';
end $$;

update public.candidates set preferred_roles = '{Java Developer}', skills = '{Java,SQL}', level = 'experienced',
  experience_years = 2.5, full_name = 'Asha' where id = auth.uid();
do $$ begin
  assert (select profile_complete and needs_match from public.candidates where id = auth.uid()), 'complete + queued';
  raise notice 'PASS 3: saving the profile marks it complete and queues matching';
end $$;

do $$ begin
  update public.candidates set needs_match = false where id = auth.uid();
  raise exception 'FAIL: candidate changed matching bookkeeping';
exception when insufficient_privilege then raise notice 'PASS 4: candidates cannot change matching fields';
end $$;

do $$ declare n int; begin
  update public.candidates set full_name = 'x' where id = current_setting('test.ravi')::uuid;
  get diagnostics n = row_count; assert n = 0, 'edited another profile';
  raise notice 'PASS 5: cannot edit another candidate';
end $$;

do $$ begin
  insert into public.matches (candidate_id, job_id, score, band) values (auth.uid(), 'j2', 99, 'Excellent');
  raise exception 'FAIL: candidate wrote a match';
exception when others then
  if sqlerrm like 'FAIL%' then raise; end if;
  raise notice 'PASS 6: candidates cannot add matches';
end $$;
-- resume upload: own folder only; pointing resume_path at it queues reading
insert into storage.objects (bucket_id, name) values ('resumes', auth.uid()::text || '/resume.pdf');
do $$ begin
  insert into storage.objects (bucket_id, name) values ('resumes', current_setting('test.ravi') || '/resume.pdf');
  raise exception 'FAIL: uploaded into another candidate''s folder';
exception when insufficient_privilege then
  raise notice 'PASS 10: resumes can only be uploaded to the candidate''s own folder';
end $$;
update public.candidates set resume_path = auth.uid()::text || '/resume.pdf', resume_name = 'Asha CV.pdf' where id = auth.uid();
do $$ begin
  assert (select resume_status = 'pending' and needs_match and resume_uploaded_at is not null
          from public.candidates where id = auth.uid()), 'pending after upload';
  raise notice 'PASS 11: uploading a resume queues it for reading';
end $$;
do $$ begin
  update public.candidates set resume_path = current_setting('test.ravi') || '/resume.pdf' where id = auth.uid();
  raise exception 'FAIL: pointed at another folder';
exception when check_violation then raise notice 'PASS 12: resume path must be in the own folder';
end $$;
do $$ begin
  update public.candidates set resume_status = 'done' where id = auth.uid();
  raise exception 'FAIL: candidate marked own resume as read';
exception when insufficient_privilege then raise notice 'PASS 13: only the collector marks resumes as read';
end $$;
do $$ begin
  assert (select count(*) from public.agent_state) = 0, 'agent state hidden';
  raise notice 'PASS 7: internal tables are hidden';
end $$;
reset role;

set role anon;
do $$ begin
  assert (select count(*) from public.jobs) = 0 and (select count(*) from public.my_jobs) = 0
     and (select count(*) from public.candidates) = 0, 'anon sees nothing';
  raise notice 'PASS 8: logged-out visitors see nothing';
end $$;
reset role;

-- the collector clears the flag after matching; that must not re-queue
update public.candidates set needs_match = false, matched_at = now() where email = 'asha@test.local';
do $$ begin
  assert not (select needs_match from public.candidates where email = 'asha@test.local'), 'stays cleared';
  raise notice 'PASS 9: collector can clear the queue flag';
end $$;

-- the collector reads a resume for a candidate with no profile form filled: profile becomes complete
update public.candidates set resume_path = id::text || '/resume.docx' where email = 'ravi@test.local';
update public.candidates set resume_status = 'done', resume_data = '{"skills": ["python", "django"], "years": 2}'
  where email = 'ravi@test.local';
do $$ begin
  assert (select profile_complete from public.candidates where email = 'ravi@test.local'), 'resume-only complete';
  raise notice 'PASS 14: a read resume alone is enough to get jobs';
end $$;

-- Only for a database set up with an EARLIER version of schema.sql (before resume upload).
-- New installs: run schema.sql only. Safe to run more than once.
alter table public.candidates
  add column if not exists resume_path text,
  add column if not exists resume_name text,
  add column if not exists resume_status text not null default 'none',
  add column if not exists resume_error text,
  add column if not exists resume_data jsonb,
  add column if not exists resume_uploaded_at timestamptz,
  add column if not exists resume_processed_at timestamptz;
alter table public.candidates drop constraint if exists candidates_resume_status_check;
alter table public.candidates add constraint candidates_resume_status_check
  check (resume_status in ('none', 'pending', 'done', 'failed'));
alter table public.candidates drop constraint if exists resume_in_own_folder;
alter table public.candidates add constraint resume_in_own_folder
  check (resume_path is null or resume_path like id::text || '/%');
grant update (resume_path, resume_name) on public.candidates to authenticated;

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

drop policy if exists resumes_own_read on storage.objects;
drop policy if exists resumes_own_insert on storage.objects;
drop policy if exists resumes_own_update on storage.objects;
drop policy if exists resumes_own_delete on storage.objects;
-- -- Resume storage: private bucket, files at resumes/<candidate id>/resume.pdf or .docx (max 2 MB).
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

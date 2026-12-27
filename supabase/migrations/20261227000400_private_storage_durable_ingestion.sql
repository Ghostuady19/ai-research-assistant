-- Private original-document storage and recoverable ingestion job metadata.
-- Apply only to the dedicated AI Research Assistant Supabase project.
alter table public.research_documents
    add column if not exists storage_bucket text,
    add column if not exists storage_path text;

alter table public.research_ingestion_jobs
    add column if not exists available_at timestamptz not null default now(),
    add column if not exists locked_at timestamptz,
    add column if not exists locked_by text,
    add column if not exists max_attempts integer not null default 3
        check (max_attempts between 1 and 10);

create index if not exists research_jobs_claim_idx
    on public.research_ingestion_jobs(status, available_at, created_at)
    where status in ('queued', 'processing');

create unique index if not exists research_documents_storage_path_unique
    on public.research_documents(storage_bucket, storage_path)
    where storage_path is not null;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
    'research-documents',
    'research-documents',
    false,
    15728640,
    array[
        'text/plain',
        'text/markdown',
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    ]
)
on conflict (id) do update
set public = false,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "research_documents_storage_select_member" on storage.objects;
create policy "research_documents_storage_select_member"
    on storage.objects for select to authenticated
    using (
        bucket_id = 'research-documents'
        and (storage.foldername(name))[1] in (
            select workspace_id::text
            from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

drop policy if exists "research_documents_storage_insert_member" on storage.objects;
create policy "research_documents_storage_insert_member"
    on storage.objects for insert to authenticated
    with check (
        bucket_id = 'research-documents'
        and (storage.foldername(name))[1] in (
            select workspace_id::text
            from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

drop policy if exists "research_documents_storage_update_member" on storage.objects;
create policy "research_documents_storage_update_member"
    on storage.objects for update to authenticated
    using (
        bucket_id = 'research-documents'
        and (storage.foldername(name))[1] in (
            select workspace_id::text
            from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    )
    with check (
        bucket_id = 'research-documents'
        and (storage.foldername(name))[1] in (
            select workspace_id::text
            from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

drop policy if exists "research_documents_storage_delete_member" on storage.objects;
create policy "research_documents_storage_delete_member"
    on storage.objects for delete to authenticated
    using (
        bucket_id = 'research-documents'
        and (storage.foldername(name))[1] in (
            select workspace_id::text
            from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

drop policy if exists "research_jobs_update_creator" on public.research_ingestion_jobs;
create policy "research_jobs_update_creator"
    on public.research_ingestion_jobs for update to authenticated
    using (
        created_by = (select auth.uid())
        and workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    )
    with check (
        created_by = (select auth.uid())
        and workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

grant update on public.research_ingestion_jobs to authenticated;

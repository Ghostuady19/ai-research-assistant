-- Service-only queue claiming, retry recovery, and research history indexes.
-- The worker must keep SUPABASE_SERVICE_ROLE_KEY server-side only.
create index if not exists research_jobs_available_idx
    on public.research_ingestion_jobs(status, available_at, created_at);

create or replace function public.claim_research_ingestion_jobs(
    p_worker_id text,
    p_limit integer default 2,
    p_lease_seconds integer default 300
)
returns setof public.research_ingestion_jobs
language plpgsql
security definer
set search_path = ''
as $$
begin
    if p_worker_id is null or length(btrim(p_worker_id)) = 0 then
        raise exception 'worker id is required';
    end if;

    with exhausted as (
        update public.research_ingestion_jobs
           set status = 'failed',
               error_message = coalesce(error_message, 'Worker lease expired after maximum attempts'),
               finished_at = clock_timestamp(),
               locked_at = null,
               locked_by = null
         where status = 'processing'
           and locked_at < clock_timestamp()
               - pg_catalog.make_interval(secs => greatest(30, least(p_lease_seconds, 3600)))
           and attempts >= max_attempts
        returning document_id
    )
    update public.research_documents as document
       set status = 'failed'
     where document.id in (select document_id from exhausted where document_id is not null);

    return query
    with candidates as (
        select id
          from public.research_ingestion_jobs
         where (
             status = 'queued' and available_at <= clock_timestamp()
         ) or (
             status = 'processing'
             and locked_at < clock_timestamp()
                 - pg_catalog.make_interval(secs => greatest(30, least(p_lease_seconds, 3600)))
             and attempts < max_attempts
         )
         order by available_at, created_at
         for update skip locked
         limit greatest(1, least(p_limit, 10))
    )
    update public.research_ingestion_jobs as job
       set status = 'processing',
           attempts = job.attempts + 1,
           locked_at = clock_timestamp(),
           locked_by = p_worker_id,
           started_at = coalesce(job.started_at, clock_timestamp()),
           error_message = null
      from candidates
     where job.id = candidates.id
    returning job.*;
end;
$$;

revoke all on function public.claim_research_ingestion_jobs(text, integer, integer)
    from public, anon, authenticated;
grant execute on function public.claim_research_ingestion_jobs(text, integer, integer)
    to service_role;

create index if not exists research_runs_creator_created_idx
    on public.research_runs(created_by, created_at desc);
create index if not exists research_audit_actor_created_idx
    on public.research_audit_events(actor_id, created_at desc);

-- Cover foreign keys identified by Supabase's database linter.
create index if not exists research_documents_created_by_idx
    on public.research_documents(created_by);
create index if not exists research_chunks_document_workspace_idx
    on public.research_document_chunks(document_id, workspace_id);
create index if not exists research_jobs_created_by_idx
    on public.research_ingestion_jobs(created_by);
create index if not exists research_jobs_document_idx
    on public.research_ingestion_jobs(document_id);
create index if not exists research_runs_created_by_idx
    on public.research_runs(created_by);
create index if not exists research_audit_actor_idx
    on public.research_audit_events(actor_id);

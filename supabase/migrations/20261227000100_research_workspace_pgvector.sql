-- AI Research Assistant: multi-tenant Postgres + pgvector foundation.
-- Apply only to a dedicated Supabase project. Do not apply to unrelated projects.
create extension if not exists vector with schema extensions;

create table if not exists public.research_workspaces (
    id uuid primary key default gen_random_uuid(),
    name text not null check (char_length(btrim(name)) between 2 and 120),
    owner_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.research_workspace_members (
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null default 'member' check (role in ('owner', 'admin', 'member')),
    created_at timestamptz not null default now(),
    primary key (workspace_id, user_id)
);

create table if not exists public.research_documents (
    id uuid primary key default gen_random_uuid(),
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    created_by uuid not null references auth.users(id) default auth.uid(),
    filename text not null check (char_length(btrim(filename)) between 1 and 512),
    content_hash text not null,
    media_type text,
    byte_size bigint not null default 0 check (byte_size >= 0),
    status text not null default 'ready' check (status in ('queued', 'processing', 'ready', 'failed')),
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (workspace_id, content_hash),
    unique (id, workspace_id)
);

create table if not exists public.research_document_chunks (
    id bigint generated always as identity primary key,
    document_id uuid not null references public.research_documents(id) on delete cascade,
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    chunk_index integer not null check (chunk_index >= 0),
    content text not null,
    token_count integer check (token_count is null or token_count >= 0),
    embedding_1536 extensions.vector(1536),
    embedding_768 extensions.vector(768),
    embedding_provider text,
    embedding_model text,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    unique (document_id, chunk_index),
    foreign key (document_id, workspace_id)
        references public.research_documents(id, workspace_id) on delete cascade,
    check (embedding_1536 is null or embedding_768 is null)
);

create table if not exists public.research_ingestion_jobs (
    id uuid primary key default gen_random_uuid(),
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    document_id uuid references public.research_documents(id) on delete set null,
    created_by uuid not null references auth.users(id) default auth.uid(),
    status text not null default 'queued' check (status in ('queued', 'processing', 'completed', 'failed', 'cancelled')),
    attempts integer not null default 0 check (attempts >= 0),
    error_message text,
    started_at timestamptz,
    finished_at timestamptz,
    created_at timestamptz not null default now()
);

create table if not exists public.research_runs (
    id uuid primary key default gen_random_uuid(),
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    created_by uuid not null references auth.users(id) default auth.uid(),
    question text not null check (char_length(btrim(question)) between 1 and 20000),
    answer text,
    provider text,
    model text,
    status text not null default 'completed' check (status in ('queued', 'processing', 'completed', 'failed')),
    sources jsonb not null default '[]'::jsonb,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create table if not exists public.research_audit_events (
    id bigint generated always as identity primary key,
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    actor_id uuid references auth.users(id) on delete set null default auth.uid(),
    event_type text not null check (char_length(btrim(event_type)) between 1 and 100),
    resource_type text,
    resource_id text,
    details jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists research_workspaces_owner_idx
    on public.research_workspaces(owner_id);
create index if not exists research_workspace_members_user_idx
    on public.research_workspace_members(user_id, workspace_id);
create index if not exists research_documents_workspace_created_idx
    on public.research_documents(workspace_id, created_at desc);
create index if not exists research_chunks_workspace_idx
    on public.research_document_chunks(workspace_id, document_id);
create index if not exists research_chunks_embedding_1536_hnsw
    on public.research_document_chunks using hnsw (embedding_1536 extensions.vector_cosine_ops)
    where embedding_1536 is not null;
create index if not exists research_chunks_embedding_768_hnsw
    on public.research_document_chunks using hnsw (embedding_768 extensions.vector_cosine_ops)
    where embedding_768 is not null;
create index if not exists research_jobs_workspace_status_idx
    on public.research_ingestion_jobs(workspace_id, status, created_at);
create index if not exists research_runs_workspace_created_idx
    on public.research_runs(workspace_id, created_at desc);
create index if not exists research_audit_workspace_created_idx
    on public.research_audit_events(workspace_id, created_at desc);

alter table public.research_workspaces enable row level security;
alter table public.research_workspace_members enable row level security;
alter table public.research_documents enable row level security;
alter table public.research_document_chunks enable row level security;
alter table public.research_ingestion_jobs enable row level security;
alter table public.research_runs enable row level security;
alter table public.research_audit_events enable row level security;

-- Workspace owners can see their workspace; members can see only workspaces
-- for which they have a self-membership row. Membership reads are self-only,
-- avoiding mutually recursive RLS policies.
create policy "research_workspaces_select_member_or_owner"
    on public.research_workspaces for select to authenticated
    using (
        owner_id = (select auth.uid())
        or id in (
            select workspace_id
            from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

create policy "research_workspaces_insert_owner"
    on public.research_workspaces for insert to authenticated
    with check (owner_id = (select auth.uid()));

create policy "research_workspaces_update_owner"
    on public.research_workspaces for update to authenticated
    using (owner_id = (select auth.uid()))
    with check (owner_id = (select auth.uid()));

create policy "research_workspaces_delete_owner"
    on public.research_workspaces for delete to authenticated
    using (owner_id = (select auth.uid()));

create policy "research_members_select_self"
    on public.research_workspace_members for select to authenticated
    using (user_id = (select auth.uid()));

-- A workspace owner may add only themselves as its initial owner membership.
-- Invitation/admin flows will be implemented through a separately audited
-- server-side workflow, not by trusting client-supplied role values.
create policy "research_members_insert_initial_owner"
    on public.research_workspace_members for insert to authenticated
    with check (
        user_id = (select auth.uid())
        and role = 'owner'
        and exists (
            select 1 from public.research_workspaces w
            where w.id = workspace_id and w.owner_id = (select auth.uid())
        )
    );

create policy "research_members_update_owner"
    on public.research_workspace_members for update to authenticated
    using (
        exists (
            select 1 from public.research_workspaces w
            where w.id = workspace_id and w.owner_id = (select auth.uid())
        )
    )
    with check (
        exists (
            select 1 from public.research_workspaces w
            where w.id = workspace_id and w.owner_id = (select auth.uid())
        )
    );

create policy "research_members_delete_owner"
    on public.research_workspace_members for delete to authenticated
    using (
        exists (
            select 1 from public.research_workspaces w
            where w.id = workspace_id and w.owner_id = (select auth.uid())
        )
        and user_id <> (select auth.uid())
    );

-- The owner is also inserted as the initial 'owner' membership row.
create policy "research_documents_select_member"
    on public.research_documents for select to authenticated
    using (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );
create policy "research_documents_insert_member"
    on public.research_documents for insert to authenticated
    with check (
        created_by = (select auth.uid())
        and workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );
create policy "research_documents_update_member"
    on public.research_documents for update to authenticated
    using (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    )
    with check (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );
create policy "research_documents_delete_member"
    on public.research_documents for delete to authenticated
    using (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

create policy "research_chunks_select_member"
    on public.research_document_chunks for select to authenticated
    using (
        exists (
            select 1 from public.research_documents d
            where d.id = document_id and d.workspace_id = workspace_id
        )
    );
create policy "research_chunks_insert_member"
    on public.research_document_chunks for insert to authenticated
    with check (
        exists (
            select 1 from public.research_documents d
            where d.id = document_id and d.workspace_id = workspace_id
        )
    );
create policy "research_chunks_delete_member"
    on public.research_document_chunks for delete to authenticated
    using (
        exists (
            select 1 from public.research_documents d
            where d.id = document_id and d.workspace_id = workspace_id
        )
    );

create policy "research_jobs_select_member"
    on public.research_ingestion_jobs for select to authenticated
    using (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );
create policy "research_jobs_insert_member"
    on public.research_ingestion_jobs for insert to authenticated
    with check (
        created_by = (select auth.uid())
        and workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

create policy "research_runs_select_member"
    on public.research_runs for select to authenticated
    using (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );
create policy "research_runs_insert_member"
    on public.research_runs for insert to authenticated
    with check (
        created_by = (select auth.uid())
        and workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

create policy "research_audit_select_member"
    on public.research_audit_events for select to authenticated
    using (
        workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );
create policy "research_audit_insert_actor"
    on public.research_audit_events for insert to authenticated
    with check (
        actor_id = (select auth.uid())
        and workspace_id in (
            select workspace_id from public.research_workspace_members
            where user_id = (select auth.uid())
        )
    );

-- Expose only the table privileges required by the authenticated API.
revoke all on public.research_workspaces, public.research_workspace_members,
    public.research_documents, public.research_document_chunks,
    public.research_ingestion_jobs, public.research_runs,
    public.research_audit_events from anon, authenticated;
grant select, insert, update, delete on public.research_workspaces to authenticated;
grant select, insert, update, delete on public.research_workspace_members to authenticated;
grant select, insert, update, delete on public.research_documents to authenticated;
grant select, insert, delete on public.research_document_chunks to authenticated;
grant select, insert on public.research_ingestion_jobs to authenticated;
grant select, insert on public.research_runs to authenticated;
grant select, insert on public.research_audit_events to authenticated;
grant usage, select on sequence public.research_document_chunks_id_seq to authenticated;
grant usage, select on sequence public.research_ingestion_jobs_id_seq to authenticated;
grant usage, select on sequence public.research_audit_events_id_seq to authenticated;

-- Workspace invitations are managed only by the trusted API using its server-side service-role key.
-- No invitation table privileges are granted to browser/authenticated clients.
create table if not exists public.research_workspace_invitations (
    id uuid primary key default gen_random_uuid(),
    workspace_id uuid not null references public.research_workspaces(id) on delete cascade,
    email text not null check (
        char_length(email) between 3 and 320
        and email = lower(btrim(email))
        and position('@' in email) > 1
    ),
    role text not null default 'member' check (role in ('admin', 'member')),
    status text not null default 'pending' check (status in ('pending', 'accepted', 'revoked')),
    invited_by uuid not null references auth.users(id) on delete cascade,
    accepted_by uuid references auth.users(id) on delete set null,
    accepted_at timestamptz,
    expires_at timestamptz not null default (now() + interval '1 hour'),
    created_at timestamptz not null default now(),
    check (
        (status = 'accepted' and accepted_at is not null)
        or status <> 'accepted'
    )
);

create index if not exists research_workspace_invitations_workspace_status_idx
    on public.research_workspace_invitations(workspace_id, status, created_at desc);

create unique index if not exists research_workspace_invitations_pending_email_idx
    on public.research_workspace_invitations(workspace_id, email)
    where status = 'pending';

alter table public.research_workspace_invitations enable row level security;

revoke all on public.research_workspace_invitations from anon, authenticated;
grant all on public.research_workspace_invitations to service_role;

-- Membership mutations are handled by the trusted API after checking the actor's role.
-- Browser clients may read their own membership and create only the initial owner row.
drop policy if exists "research_members_update_owner" on public.research_workspace_members;
drop policy if exists "research_members_delete_owner" on public.research_workspace_members;
revoke update, delete on public.research_workspace_members from authenticated;

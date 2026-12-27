-- Explicitly document the browser-side default-deny posture for private invitation records.
create policy "research_workspace_invitations_deny_authenticated"
    on public.research_workspace_invitations
    for all to authenticated
    using (false)
    with check (false);

-- Cover both auth.users foreign keys for efficient account deletion and lookup maintenance.
create index if not exists research_workspace_invitations_invited_by_idx
    on public.research_workspace_invitations(invited_by);

create index if not exists research_workspace_invitations_accepted_by_idx
    on public.research_workspace_invitations(accepted_by)
    where accepted_by is not null;

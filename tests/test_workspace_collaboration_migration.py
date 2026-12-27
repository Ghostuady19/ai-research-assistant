from pathlib import Path


def test_workspace_invitation_table_is_private_and_tenant_scoped():
    migration = (
        Path(__file__).parents[1]
        / "supabase"
        / "migrations"
        / "20261227000600_workspace_collaboration.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(migration.lower().split())
    assert "create table if not exists public.research_workspace_invitations" in normalized
    assert "workspace_id uuid not null references public.research_workspaces(id) on delete cascade" in normalized
    assert "email = lower(btrim(email))" in normalized
    assert "role in ('admin', 'member')" in normalized
    assert "status in ('pending', 'accepted', 'revoked')" in normalized
    assert "alter table public.research_workspace_invitations enable row level security" in normalized
    assert "revoke all on public.research_workspace_invitations from anon, authenticated" in normalized
    assert "grant all on public.research_workspace_invitations to service_role" in normalized
    assert "grant all on public.research_workspace_invitations to authenticated" not in normalized

def test_membership_mutations_are_not_granted_to_browser_clients():
    migration = (
        Path(__file__).parents[1]
        / "supabase"
        / "migrations"
        / "20261227000600_workspace_collaboration.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(migration.lower().split())
    assert 'drop policy if exists "research_members_update_owner"' in normalized
    assert 'drop policy if exists "research_members_delete_owner"' in normalized
    assert "revoke update, delete on public.research_workspace_members from authenticated" in normalized

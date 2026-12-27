from pathlib import Path


def test_invitation_table_has_explicit_deny_policy_and_fk_indexes():
    migration = (
        Path(__file__).parents[1]
        / "supabase"
        / "migrations"
        / "20261227000700_workspace_invitation_hardening.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(migration.lower().split())
    assert 'create policy "research_workspace_invitations_deny_authenticated"' in normalized
    assert "for all to authenticated using (false) with check (false)" in normalized
    assert "research_workspace_invitations_invited_by_idx" in normalized
    assert "research_workspace_invitations_accepted_by_idx" in normalized

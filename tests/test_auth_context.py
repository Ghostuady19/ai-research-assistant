from types import SimpleNamespace

from research_assistant import auth


def test_auth_context_includes_verified_email(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="sb_publishable_test",
            database_backend="supabase",
        ),
    )
    monkeypatch.setattr(
        auth,
        "verify_supabase_access_token",
        lambda token: {
            "id": "user-123",
            "email": "member@example.com",
            "email_confirmed_at": "2026-12-27T10:00:00Z",
        },
    )
    context = auth.get_auth_context("Bearer user-token", "workspace-123")
    assert context.user_id == "user-123"
    assert context.email == "member@example.com"
    assert context.email_verified is True
    assert context.workspace_id == "workspace-123"


def test_auth_context_does_not_mark_unconfirmed_email_verified(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="sb_publishable_test",
            database_backend="supabase",
        ),
    )
    monkeypatch.setattr(
        auth,
        "verify_supabase_access_token",
        lambda token: {"id": "user-123", "email": "member@example.com"},
    )
    context = auth.get_auth_context("Bearer user-token")
    assert context.email_verified is False


def test_phone_confirmation_does_not_verify_email_for_invitation(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="sb_publishable_test",
            database_backend="supabase",
        ),
    )
    monkeypatch.setattr(
        auth,
        "verify_supabase_access_token",
        lambda token: {
            "id": "user-123",
            "email": "member@example.com",
            "confirmed_at": "2026-12-27T10:00:00Z",
            "email_confirmed_at": None,
        },
    )
    context = auth.get_auth_context("Bearer user-token")
    assert context.email_verified is False

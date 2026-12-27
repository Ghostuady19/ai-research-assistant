from types import SimpleNamespace

import pytest

from research_assistant import supabase_admin
from research_assistant.supabase_admin import SupabaseAdminRepository


def settings():
    return SimpleNamespace(
        supabase_url="https://example.supabase.co",
        supabase_secret_key=None,
        supabase_service_role_key="legacy-service-role-jwt",
        public_app_url="https://research.example.com",
    )


def repository(monkeypatch, membership):
    monkeypatch.setattr(supabase_admin, "get_settings", settings)
    repo = SupabaseAdminRepository()
    monkeypatch.setattr(repo, "_request", lambda method, path, payload=None: (
        membership if method == "GET" and "research_workspace_members?" in path
        else [{"id": "invite-123", "email": "reader@example.com", "role": "member",
               "status": "pending", "expires_at": "2099-01-01T00:00:00+00:00"}]
        if method == "POST" and path.startswith("research_workspace_invitations")
        else [{"id": "invite-123"}] if method == "PATCH" else []
    ))
    return repo


def test_non_member_cannot_list_workspace_members(monkeypatch):
    repo = repository(monkeypatch, [])
    with pytest.raises(PermissionError, match="not a member"):
        repo.list_members("user-outsider", "workspace-1")


def test_regular_member_cannot_invite(monkeypatch):
    repo = repository(monkeypatch, [{"role": "member"}])
    with pytest.raises(PermissionError, match="owners and admins"):
        repo.invite_member("user-member", "workspace-1", "reader@example.com", "member")


def test_admin_cannot_promote_invitee_to_admin(monkeypatch):
    repo = repository(monkeypatch, [{"role": "admin"}])
    with pytest.raises(PermissionError, match="cannot promote admins"):
        repo.invite_member("user-admin", "workspace-1", "reader@example.com", "admin")


def test_owner_invitation_sends_auth_email_with_invitation_redirect(monkeypatch):
    repo = repository(monkeypatch, [{"role": "owner"}])
    calls = []
    monkeypatch.setattr(
        repo, "_auth_admin_request",
        lambda method, path, payload: calls.append((method, path, payload)) or {"id": "new-user"},
    )
    invitation = repo.invite_member(
        "user-owner", "workspace-1", " Reader@Example.com ", "member"
    )
    assert invitation["id"] == "invite-123"
    assert calls[0][0] == "POST"
    assert "redirect_to=" in calls[0][1]
    assert "invitation%3Dinvite-123" in calls[0][1]
    assert calls[0][2] == {"email": "reader@example.com"}


def test_invitation_acceptance_requires_matching_verified_email(monkeypatch):
    repo = repository(monkeypatch, [])
    monkeypatch.setattr(
        repo, "_request",
        lambda method, path, payload=None: [{
            "id": "invite-123",
            "workspace_id": "workspace-1",
            "email": "reader@example.com",
            "role": "member",
            "status": "pending",
            "expires_at": "2099-01-01T00:00:00+00:00",
        }] if method == "GET" else (_ for _ in ()).throw(AssertionError("Must not mutate invitation")),
    )
    with pytest.raises(PermissionError, match="email address"):
        repo.accept_invitation("invite-123", "another-user", "other@example.com", True)


def test_unverified_email_cannot_accept_invitation(monkeypatch):
    repo = repository(monkeypatch, [])
    with pytest.raises(PermissionError, match="verified email"):
        repo.accept_invitation("invite-123", "user-1", "reader@example.com", False)


def test_owner_cannot_change_own_role(monkeypatch):
    repo = repository(monkeypatch, [{"role": "owner"}])
    with pytest.raises(ValueError, match="cannot change their own role"):
        repo.set_member_role("user-owner", "workspace-1", "user-owner", "member")


def test_admin_cannot_remove_member(monkeypatch):
    repo = repository(monkeypatch, [{"role": "admin"}])
    with pytest.raises(PermissionError, match="Only the workspace owner"):
        repo.remove_member("user-admin", "workspace-1", "user-member")


def test_existing_user_gets_magic_link_without_creating_an_account(monkeypatch):
    repo = repository(monkeypatch, [{"role": "owner"}])
    calls = []

    def send(method, path, payload):
        calls.append((method, path, payload))
        if path.startswith("invite?"):
            raise ValueError("Supabase Auth could not send the invitation: User already registered")
        return {"message": "Magic link sent"}

    monkeypatch.setattr(repo, "_auth_admin_request", send)
    invitation = repo.invite_member(
        "user-owner", "workspace-1", "existing@example.com", "member"
    )
    assert invitation["delivery"] == "existing_user_magic_link"
    assert len(calls) == 2
    assert calls[1][0] == "POST"
    assert calls[1][1].startswith("otp?")
    assert calls[1][2] == {"email": "existing@example.com", "create_user": False}


def test_modern_secret_key_is_preferred_over_legacy_jwt(monkeypatch):
    monkeypatch.setattr(
        supabase_admin,
        "get_settings",
        lambda: SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret_modern",
            supabase_service_role_key="legacy-service-role-jwt",
            public_app_url="https://research.example.com",
        ),
    )
    repo = SupabaseAdminRepository()
    assert repo.key == "sb_secret_modern"
    assert repo.use_bearer is False


def test_legacy_service_role_jwt_uses_bearer_header(monkeypatch):
    repo = repository(monkeypatch, [])
    assert repo.key == "legacy-service-role-jwt"
    assert repo.use_bearer is True


def test_modern_secret_key_is_sent_as_apikey_without_bearer(monkeypatch):
    monkeypatch.setattr(
        supabase_admin,
        "get_settings",
        lambda: SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret_modern",
            supabase_service_role_key="legacy-service-role-jwt",
            public_app_url="https://research.example.com",
        ),
    )
    repo = SupabaseAdminRepository()
    captured = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return b"[]"

    def fake_urlopen(request, timeout):
        captured.append(request)
        return Response()

    monkeypatch.setattr(supabase_admin, "urlopen", fake_urlopen)
    repo._request("GET", "research_workspace_members")
    assert captured[0].get_header("Apikey") == "sb_secret_modern"
    assert captured[0].get_header("Authorization") is None

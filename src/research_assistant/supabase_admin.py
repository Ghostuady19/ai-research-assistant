"""Server-only collaboration operations for Supabase workspaces.

This module requires a server-only Supabase secret key and must never be imported by browser code.
Every operation first checks the caller's workspace membership and role.
"""
import json
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from research_assistant.config import get_settings


class SupabaseAdminRepository:
    def __init__(self):
        settings = get_settings()
        if not settings.supabase_url or not (settings.supabase_secret_key or settings.supabase_service_role_key):
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SECRET_KEY (or legacy SUPABASE_SERVICE_ROLE_KEY) are required for workspace administration"
            )
        self.base_url = settings.supabase_url.rstrip("/")
        self.key = settings.supabase_secret_key or settings.supabase_service_role_key
        self.use_bearer = not bool(settings.supabase_secret_key)
        self.public_app_url = (settings.public_app_url or "").rstrip("/")

    def _request(self, method: str, path: str, payload: object | None = None) -> object:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {
            "apikey": self.key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Prefer": "return=representation",
        }
        if self.use_bearer:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(
            f"{self.base_url}/rest/v1/{path}",
            data=body,
            method=method,
            headers=headers,
        )
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code in {400, 409, 422}:
                raise ValueError(f"Supabase rejected the collaboration request: {detail}") from exc
            raise RuntimeError(f"Supabase collaboration request failed ({exc.code}): {detail}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("Supabase collaboration service is temporarily unavailable") from exc

    def _auth_admin_request(self, method: str, path: str, payload: object | None = None) -> object:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {
            "apikey": self.key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.use_bearer:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(
            f"{self.base_url}/auth/v1/{path}",
            data=body,
            method=method,
            headers=headers,
        )
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code in {400, 409, 422}:
                raise ValueError(f"Supabase Auth could not send the invitation: {detail}") from exc
            raise RuntimeError(f"Supabase Auth admin request failed ({exc.code}): {detail}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("Supabase Auth is temporarily unavailable") from exc

    def _membership(self, actor_id: str, workspace_id: str) -> dict:
        query = urlencode({
            "select": "workspace_id,user_id,role",
            "workspace_id": f"eq.{workspace_id}",
            "user_id": f"eq.{actor_id}",
            "limit": "1",
        })
        rows = self._request("GET", f"research_workspace_members?{query}")
        if not rows:
            raise PermissionError("You are not a member of this workspace")
        return rows[0]

    def _require_manager(self, actor_id: str, workspace_id: str) -> dict:
        membership = self._membership(actor_id, workspace_id)
        if membership["role"] not in {"owner", "admin"}:
            raise PermissionError("Only workspace owners and admins can manage invitations")
        return membership

    def _require_owner(self, actor_id: str, workspace_id: str) -> dict:
        membership = self._membership(actor_id, workspace_id)
        if membership["role"] != "owner":
            raise PermissionError("Only the workspace owner can change member roles or remove members")
        return membership

    def _audit(self, actor_id: str, workspace_id: str, event_type: str, resource_id: str, details: dict) -> None:
        self._request(
            "POST",
            "research_audit_events",
            {
                "workspace_id": workspace_id,
                "actor_id": actor_id,
                "event_type": event_type,
                "resource_type": "workspace",
                "resource_id": resource_id,
                "details": details,
            },
        )

    def list_members(self, actor_id: str, workspace_id: str) -> list[dict]:
        self._require_manager(actor_id, workspace_id)
        query = urlencode({
            "select": "user_id,role,created_at",
            "workspace_id": f"eq.{workspace_id}",
            "order": "created_at.asc",
        })
        return self._request("GET", f"research_workspace_members?{query}")

    def list_invitations(self, actor_id: str, workspace_id: str) -> list[dict]:
        self._require_manager(actor_id, workspace_id)
        query = urlencode({
            "select": "id,email,role,status,expires_at,created_at",
            "workspace_id": f"eq.{workspace_id}",
            "status": "eq.pending",
            "expires_at": f"gt.{datetime.now(UTC).isoformat()}",
            "order": "created_at.desc",
        })
        return self._request("GET", f"research_workspace_invitations?{query}")

    def invite_member(self, actor_id: str, workspace_id: str, email: str, role: str) -> dict:
        actor = self._require_manager(actor_id, workspace_id)
        email = email.strip().lower()
        if not email or len(email) > 320 or "@" not in email:
            raise ValueError("Enter a valid email address")
        if role not in {"member", "admin"}:
            raise ValueError("Invitation role must be member or admin")
        if actor["role"] != "owner" and role != "member":
            raise PermissionError("Workspace admins can invite members but cannot promote admins")
        if not self.public_app_url:
            raise RuntimeError("PUBLIC_APP_URL must be configured before sending workspace invitations")

        expired_query = urlencode({
            "workspace_id": f"eq.{workspace_id}",
            "email": f"eq.{email}",
            "status": "eq.pending",
            "expires_at": f"lte.{datetime.now(UTC).isoformat()}",
        })
        self._request(
            "PATCH",
            f"research_workspace_invitations?{expired_query}",
            {"status": "revoked"},
        )
        invitation = self._request(
            "POST",
            "research_workspace_invitations?select=id,email,role,status,expires_at,created_at",
            {
                "workspace_id": workspace_id,
                "email": email,
                "role": role,
                "invited_by": actor_id,
                "status": "pending",
            },
        )[0]
        redirect_to = f"{self.public_app_url}/?invitation={invitation['id']}"
        delivery = "invite"
        try:
            try:
                self._auth_admin_request(
                    "POST",
                    "invite?" + urlencode({"redirect_to": redirect_to}),
                    {"email": email},
                )
            except ValueError as exc:
                message = str(exc).lower()
                if "already registered" not in message and "already exists" not in message:
                    raise
                self._auth_admin_request(
                    "POST",
                    "otp?" + urlencode({"redirect_to": redirect_to}),
                    {"email": email, "create_user": False},
                )
                delivery = "existing_user_magic_link"
        except Exception:
            self._request(
                "DELETE",
                f"research_workspace_invitations?id=eq.{invitation['id']}",
            )
            raise
        self._audit(
            actor_id, workspace_id, "workspace.invitation_sent", invitation["id"],
            {"email": email, "role": role, "delivery": delivery},
        )
        invitation["delivery"] = delivery
        return invitation

    def accept_invitation(self, invitation_id: str, user_id: str, email: str, email_verified: bool) -> dict:
        if not email or not email_verified:
            raise PermissionError("A verified email address is required to accept a workspace invitation")
        query = urlencode({
            "select": "id,workspace_id,email,role,status,expires_at",
            "id": f"eq.{invitation_id}",
            "status": "eq.pending",
            "limit": "1",
        })
        rows = self._request("GET", f"research_workspace_invitations?{query}")
        if not rows:
            raise ValueError("This invitation is invalid, expired, or already used")
        invitation = rows[0]
        if invitation["email"].strip().lower() != email.strip().lower():
            raise PermissionError("Sign in with the email address that received this invitation")
        expires_at = datetime.fromisoformat(invitation["expires_at"].replace("Z", "+00:00"))
        if expires_at <= datetime.now(UTC):
            raise ValueError("This workspace invitation has expired")

        claimed = self._request(
            "PATCH",
            "research_workspace_invitations?" + urlencode({
                "id": f"eq.{invitation_id}",
                "status": "eq.pending",
                "expires_at": f"gt.{datetime.now(UTC).isoformat()}",
                "select": "id",
            }),
            {
                "status": "accepted",
                "accepted_by": user_id,
                "accepted_at": datetime.now(UTC).isoformat(),
            },
        )
        if not claimed:
            raise ValueError("This invitation was already accepted, revoked, or expired")
        try:
            self._request(
                "POST",
                "research_workspace_members",
                {
                    "workspace_id": invitation["workspace_id"],
                    "user_id": user_id,
                    "role": invitation["role"],
                },
            )
        except Exception:
            self._request(
                "PATCH",
                "research_workspace_invitations?" + urlencode({
                    "id": f"eq.{invitation_id}",
                    "status": "eq.accepted",
                    "accepted_by": f"eq.{user_id}",
                }),
                {"status": "pending", "accepted_by": None, "accepted_at": None},
            )
            raise
        self._audit(
            user_id, invitation["workspace_id"], "workspace.invitation_accepted", invitation_id,
            {"role": invitation["role"]},
        )
        return {"workspace_id": invitation["workspace_id"], "role": invitation["role"]}

    def revoke_invitation(self, actor_id: str, workspace_id: str, invitation_id: str) -> bool:
        self._require_manager(actor_id, workspace_id)
        rows = self._request(
            "PATCH",
            "research_workspace_invitations?" + urlencode({
                "id": f"eq.{invitation_id}",
                "workspace_id": f"eq.{workspace_id}",
                "status": "eq.pending",
                "select": "id",
            }),
            {"status": "revoked"},
        )
        if rows:
            self._audit(actor_id, workspace_id, "workspace.invitation_revoked", invitation_id, {})
        return bool(rows)

    def set_member_role(self, actor_id: str, workspace_id: str, member_id: str, role: str) -> bool:
        self._require_owner(actor_id, workspace_id)
        if role not in {"admin", "member"}:
            raise ValueError("A member role must be admin or member")
        if member_id == actor_id:
            raise ValueError("The workspace owner cannot change their own role")
        rows = self._request(
            "PATCH",
            "research_workspace_members?" + urlencode({
                "workspace_id": f"eq.{workspace_id}",
                "user_id": f"eq.{member_id}",
                "role": "neq.owner",
                "select": "user_id",
            }),
            {"role": role},
        )
        if not rows:
            raise ValueError("Member not found or the target is the workspace owner")
        self._audit(actor_id, workspace_id, "workspace.member_role_changed", member_id, {"role": role})
        return True

    def remove_member(self, actor_id: str, workspace_id: str, member_id: str) -> bool:
        self._require_owner(actor_id, workspace_id)
        if member_id == actor_id:
            raise ValueError("The workspace owner cannot remove themselves")
        rows = self._request(
            "DELETE",
            "research_workspace_members?" + urlencode({
                "workspace_id": f"eq.{workspace_id}",
                "user_id": f"eq.{member_id}",
                "role": "neq.owner",
                "select": "user_id",
            }),
        )
        if not rows:
            raise ValueError("Member not found or the target is the workspace owner")
        self._audit(actor_id, workspace_id, "workspace.member_removed", member_id, {})
        return True

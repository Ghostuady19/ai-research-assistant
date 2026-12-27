import json
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import Header, HTTPException

from research_assistant.config import get_settings


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    access_token: str | None = None
    workspace_id: str | None = None
    email: str | None = None
    email_verified: bool = False


def verify_supabase_access_token(token: str) -> dict:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(status_code=503, detail="Supabase authentication is not configured")
    request = Request(
        f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
        headers={"Authorization": f"Bearer {token}", "apikey": settings.supabase_publishable_key,
                 "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            user = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code in {400, 401, 403}:
            raise HTTPException(status_code=401, detail="Invalid or expired access token") from exc
        raise HTTPException(status_code=502, detail="Authentication provider unavailable") from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=502, detail="Authentication provider unavailable") from exc
    if not isinstance(user.get("id"), str) or not user["id"]:
        raise HTTPException(status_code=401, detail="Authentication provider returned no user")
    return user


def get_current_user(authorization: str | None = Header(default=None)) -> str:
    settings = get_settings()
    configured = bool(settings.supabase_url and settings.supabase_publishable_key)
    if not configured:
        if settings.app_env.lower() == "production":
            raise HTTPException(status_code=503, detail="Supabase authentication is not configured")
        return "local"
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in to access your workspace")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to access your workspace")
    return verify_supabase_access_token(token)["id"]


def get_auth_context(
    authorization: str | None = Header(default=None),
    x_research_workspace_id: str | None = Header(default=None),
) -> AuthContext:
    settings = get_settings()
    configured = bool(settings.supabase_url and settings.supabase_publishable_key)
    if not configured:
        user_id = get_current_user(authorization)
        if settings.database_backend.lower() == "supabase":
            raise HTTPException(status_code=401, detail="Sign in to access your workspace")
        return AuthContext(user_id=user_id, workspace_id=x_research_workspace_id)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in to access your workspace")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to access your workspace")
    user = verify_supabase_access_token(token)
    return AuthContext(
        user_id=user["id"],
        access_token=token,
        workspace_id=x_research_workspace_id,
        email=user.get("email"),
        email_verified=bool(user.get("email_confirmed_at") or user.get("confirmed_at")),
    )

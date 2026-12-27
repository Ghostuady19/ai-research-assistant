import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from research_assistant.auth import AuthContext, get_auth_context
from research_assistant.config import get_settings
from research_assistant.database import connection, initialize_database
from research_assistant.ingestion import SUPPORTED_SUFFIXES, ingest_bytes, ingest_folder
from research_assistant.models import (
    AskRequest,
    AskResponse,
    IngestResponse,
    ResearchRequest,
    ResearchResponse,
)
from research_assistant.research import run_research
from research_assistant.retrieval import search_chunks
from research_assistant.services import build_grounded_answer
from research_assistant.supabase_admin import SupabaseAdminRepository
from research_assistant.supabase_repository import SupabaseRepository


class WorkspaceInvitationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: Literal["member", "admin"] = "member"


class WorkspaceMemberRoleRequest(BaseModel):
    role: Literal["member", "admin"]


STATIC_DIR = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parents[2] / "static"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.app_env.lower() == "production" and (
        not settings.supabase_url or not settings.supabase_publishable_key
    ):
        raise RuntimeError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY are required in production")
    if settings.database_backend.lower() == "supabase":
        if not settings.supabase_url or not settings.supabase_publishable_key:
            raise RuntimeError("Supabase database mode requires SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY")
    elif settings.database_backend.lower() == "sqlite":
        initialize_database()
    else:
        raise RuntimeError("DATABASE_BACKEND must be sqlite or supabase")
    yield


app = FastAPI(
    title="AI Research Assistant",
    description="Multi-user hybrid RAG research platform with Supabase Auth and tenant-scoped Postgres.",
    version="0.5.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(PermissionError)
async def workspace_permission_error(_: Request, exc: PermissionError):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/client-config")
def client_config():
    settings = get_settings()
    return {
        "supabase_url": settings.supabase_url,
        "supabase_publishable_key": settings.supabase_publishable_key,
        "auth_enabled": bool(settings.supabase_url and settings.supabase_publishable_key),
        "collaboration_enabled": bool(
            settings.supabase_url
            and (settings.supabase_secret_key or settings.supabase_service_role_key)
            and settings.public_app_url
        ),
    }


@app.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "generation_provider": settings.generation_provider,
        "embedding_provider": settings.embedding_provider,
        "database_backend": settings.database_backend,
        "auth_enabled": bool(settings.supabase_url and settings.supabase_publishable_key),
    }


@app.post("/ingest/file", response_model=IngestResponse)
async def ingest_uploaded_file(
    file: Annotated[UploadFile, File(...)],
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    filename = Path(file.filename or "upload.txt").name
    if Path(filename).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=415, detail="Supported formats: .txt, .md, .pdf, .docx")
    raw = await file.read(get_settings().max_upload_mb * 1_000_000 + 1)
    if len(raw) > get_settings().max_upload_mb * 1_000_000:
        raise HTTPException(status_code=413, detail="File exceeds upload size limit")
    try:
        doc_id, count = ingest_bytes(filename, raw, auth.user_id, auth.access_token, auth.workspace_id)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return IngestResponse(
        filename=filename,
        chunks_created=count,
        document_id=doc_id,
        status="queued" if get_settings().database_backend.lower() == "supabase" else "completed",
    )


@app.post("/ingest/folder")
def ingest_inbox(auth: Annotated[AuthContext, Depends(get_auth_context)]):
    try:
        results = ingest_folder(get_settings().inbox_path, auth.user_id, auth.access_token, auth.workspace_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "files_processed": len(results),
        "documents": [
            {"filename": name, "document_id": doc_id, "chunks_created": count}
            for name, doc_id, count in results
        ],
    }


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, auth: Annotated[AuthContext, Depends(get_auth_context)]):
    try:
        sources = search_chunks(request.question, request.top_k, auth.user_id, auth.access_token, auth.workspace_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    answer, mode = build_grounded_answer(request.question, sources, request.provider)
    return AskResponse(answer=answer, mode=mode, sources=sources)


@app.post("/research", response_model=ResearchResponse)
def research(request: ResearchRequest, auth: Annotated[AuthContext, Depends(get_auth_context)]):
    try:
        subquestions, synthesis, sources, web_sources = run_research(
            request.question, request.top_k, request.include_web, auth.user_id, auth.access_token, auth.workspace_id
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    run_id = None
    if get_settings().database_backend.lower() == "supabase":
        try:
            repository = SupabaseRepository(auth.access_token or "", auth.user_id, auth.workspace_id)
            run_id = repository.create_research_run(
                request.question,
                synthesis,
                [source.model_dump() for source in sources],
                {"subquestions": subquestions, "web_sources": web_sources},
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    return ResearchResponse(
        question=request.question,
        subquestions=subquestions,
        synthesis=synthesis,
        sources=sources,
        web_sources=web_sources,
        run_id=run_id,
    )


@app.get("/workspaces")
def list_workspaces(auth: Annotated[AuthContext, Depends(get_auth_context)]):
    if get_settings().database_backend.lower() != "supabase":
        return {"workspaces": [{"id": "local", "name": "Local Workspace", "role": "owner"}]}
    try:
        workspaces = SupabaseRepository(
            auth.access_token or "", auth.user_id, auth.workspace_id
        ).list_workspaces()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"workspaces": workspaces}


def _workspace_admin() -> SupabaseAdminRepository:
    settings = get_settings()
    if settings.database_backend.lower() != "supabase":
        raise HTTPException(status_code=404, detail="Workspace collaboration is available in Supabase mode")
    try:
        return SupabaseAdminRepository()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/workspaces/{workspace_id}/members")
def workspace_members(
    workspace_id: UUID,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        members = _workspace_admin().list_members(auth.user_id, str(workspace_id))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"members": members}


@app.get("/workspaces/{workspace_id}/invitations")
def workspace_invitations(
    workspace_id: UUID,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        invitations = _workspace_admin().list_invitations(auth.user_id, str(workspace_id))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"invitations": invitations}


@app.post("/workspaces/{workspace_id}/invitations")
def invite_workspace_member(
    workspace_id: UUID,
    request: WorkspaceInvitationRequest,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        invitation = _workspace_admin().invite_member(
            auth.user_id, str(workspace_id), request.email, request.role
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"invitation": invitation, "message": "Invitation email sent"}


@app.delete("/workspaces/{workspace_id}/invitations/{invitation_id}")
def revoke_workspace_invitation(
    workspace_id: UUID,
    invitation_id: UUID,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        revoked = _workspace_admin().revoke_invitation(
            auth.user_id, str(workspace_id), str(invitation_id)
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not revoked:
        raise HTTPException(status_code=404, detail="Pending invitation not found")
    return {"revoked": True}


@app.post("/workspaces/invitations/{invitation_id}/accept")
def accept_workspace_invitation(
    invitation_id: UUID,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        result = _workspace_admin().accept_invitation(
            str(invitation_id), auth.user_id, auth.email or "", auth.email_verified
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"accepted": True, **result}


@app.patch("/workspaces/{workspace_id}/members/{member_id}")
def update_workspace_member_role(
    workspace_id: UUID,
    member_id: UUID,
    request: WorkspaceMemberRoleRequest,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        _workspace_admin().set_member_role(
            auth.user_id, str(workspace_id), str(member_id), request.role
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"updated": True, "role": request.role}


@app.delete("/workspaces/{workspace_id}/members/{member_id}")
def remove_workspace_member(
    workspace_id: UUID,
    member_id: UUID,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
):
    try:
        _workspace_admin().remove_member(
            auth.user_id, str(workspace_id), str(member_id)
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"removed": True}


@app.get("/research/history")
def research_history(auth: Annotated[AuthContext, Depends(get_auth_context)], limit: int = 50):
    if get_settings().database_backend.lower() != "supabase":
        return {"runs": []}
    try:
        runs = SupabaseRepository(auth.access_token or "", auth.user_id, auth.workspace_id).list_research_runs(limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"runs": runs}


@app.get("/ingestion/jobs")
def ingestion_jobs(auth: Annotated[AuthContext, Depends(get_auth_context)], limit: int = 50):
    if get_settings().database_backend.lower() != "supabase":
        return {"jobs": []}
    try:
        jobs = SupabaseRepository(auth.access_token or "", auth.user_id, auth.workspace_id).list_ingestion_jobs(limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"jobs": jobs}


@app.get("/audit/events")
def audit_events(auth: Annotated[AuthContext, Depends(get_auth_context)], limit: int = 50):
    if get_settings().database_backend.lower() != "supabase":
        return {"events": []}
    try:
        events = SupabaseRepository(auth.access_token or "", auth.user_id, auth.workspace_id).list_audit_events(limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"events": events}


@app.get("/documents")
def list_documents(auth: Annotated[AuthContext, Depends(get_auth_context)]):
    if get_settings().database_backend.lower() == "supabase":
        try:
            documents = SupabaseRepository(auth.access_token or "", auth.user_id, auth.workspace_id).list_documents()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"documents": documents}
    initialize_database()
    with connection() as conn:
        rows = conn.execute("""
            SELECT d.id, d.filename, d.created_at, COUNT(c.id) AS chunk_count,
                   SUM(CASE WHEN c.embedding IS NOT NULL THEN 1 ELSE 0 END) AS embedded_chunks
            FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
            WHERE d.user_id = ?
            GROUP BY d.id ORDER BY d.created_at DESC
        """, (auth.user_id,)).fetchall()
    return {"documents": [dict(row) for row in rows]}

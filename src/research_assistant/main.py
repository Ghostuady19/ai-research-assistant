import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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

STATIC_DIR = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parents[2] / "static"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.app_env.lower() == "production" and not settings.api_key:
        raise RuntimeError("API_KEY must be set when APP_ENV=production")
    initialize_database()
    yield


app = FastAPI(
    title="AI Research Assistant",
    description="Hybrid RAG research platform with OpenAI and Ollama provider support.",
    version="0.2.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def require_api_key(authorization: Annotated[str | None, Header()] = None):
    expected = get_settings().api_key
    if expected and authorization != f"Bearer {expected}":
        raise HTTPException(status_code=401, detail="A valid bearer API key is required")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "generation_provider": settings.generation_provider,
        "embedding_provider": settings.embedding_provider,
    }


@app.post("/ingest/file", response_model=IngestResponse, dependencies=[Depends(require_api_key)])
async def ingest_uploaded_file(file: Annotated[UploadFile, File(...)]):
    filename = Path(file.filename or "upload.txt").name
    if Path(filename).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=415, detail="Supported formats: .txt, .md, .pdf, .docx")
    raw = await file.read(get_settings().max_upload_mb * 1_000_000 + 1)
    if len(raw) > get_settings().max_upload_mb * 1_000_000:
        raise HTTPException(status_code=413, detail="File exceeds upload size limit")
    try:
        doc_id, count = ingest_bytes(filename, raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IngestResponse(filename=filename, chunks_created=count, document_id=doc_id)


@app.post("/ingest/folder", dependencies=[Depends(require_api_key)])
def ingest_inbox():
    results = ingest_folder(get_settings().inbox_path)
    return {
        "files_processed": len(results),
        "documents": [
            {"filename": name, "document_id": doc_id, "chunks_created": count}
            for name, doc_id, count in results
        ],
    }


@app.post("/ask", response_model=AskResponse, dependencies=[Depends(require_api_key)])
def ask(request: AskRequest):
    sources = search_chunks(request.question, request.top_k)
    answer, mode = build_grounded_answer(request.question, sources, request.provider)
    return AskResponse(answer=answer, mode=mode, sources=sources)


@app.post("/research", response_model=ResearchResponse, dependencies=[Depends(require_api_key)])
def research(request: ResearchRequest):
    subquestions, synthesis, sources, web_sources = run_research(
        request.question, request.top_k, request.include_web
    )
    return ResearchResponse(
        question=request.question,
        subquestions=subquestions,
        synthesis=synthesis,
        sources=sources,
        web_sources=web_sources,
    )


@app.get("/documents", dependencies=[Depends(require_api_key)])
def list_documents():
    initialize_database()
    with connection() as conn:
        rows = conn.execute("""
            SELECT d.id, d.filename, d.created_at, COUNT(c.id) AS chunk_count,
                   SUM(CASE WHEN c.embedding IS NOT NULL THEN 1 ELSE 0 END) AS embedded_chunks
            FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
            GROUP BY d.id ORDER BY d.created_at DESC
        """).fetchall()
    return {"documents": [dict(row) for row in rows]}

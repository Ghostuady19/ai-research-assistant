from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile

from research_assistant.config import get_settings
from research_assistant.database import connection, initialize_database
from research_assistant.ingestion import ingest_folder, ingest_text
from research_assistant.models import AskRequest, AskResponse, IngestResponse
from research_assistant.retrieval import search_chunks
from research_assistant.services import build_grounded_answer


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="AI Research Assistant",
    description="Local-first document ingestion and evidence-grounded research API.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok", "service": get_settings().app_name}


@app.post("/ingest/file", response_model=IngestResponse)
async def ingest_uploaded_file(file: Annotated[UploadFile, File(...)]):
    filename = Path(file.filename or "upload.txt").name
    if Path(filename).suffix.lower() not in {".txt", ".md"}:
        raise HTTPException(status_code=415, detail="Only .txt and .md files are supported")
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise HTTPException(status_code=413, detail="File exceeds 2 MB upload limit")
    try:
        text = raw.decode("utf-8")
        doc_id, count = ingest_text(filename, text)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="File must be UTF-8 encoded") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IngestResponse(filename=filename, chunks_created=count, document_id=doc_id)


@app.post("/ingest/folder")
def ingest_inbox():
    results = ingest_folder(get_settings().inbox_path)
    return {
        "files_processed": len(results),
        "documents": [
            {"filename": name, "document_id": doc_id, "chunks_created": count}
            for name, doc_id, count in results
        ],
    }


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest):
    sources = search_chunks(request.question, request.top_k)
    answer, mode = build_grounded_answer(request.question, sources)
    return AskResponse(answer=answer, mode=mode, sources=sources)


@app.get("/documents")
def list_documents():
    initialize_database()
    with connection() as conn:
        rows = conn.execute("""
            SELECT d.id, d.filename, d.created_at, COUNT(c.id) AS chunk_count
            FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
            GROUP BY d.id ORDER BY d.created_at DESC
        """).fetchall()
    return {"documents": [dict(row) for row in rows]}

import hashlib
import io
import json
import mimetypes
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from research_assistant.config import get_settings
from research_assistant.database import connection, initialize_database
from research_assistant.embeddings import embed_text
from research_assistant.supabase_repository import SupabaseRepository

SUPPORTED_SUFFIXES = {".txt", ".md", ".pdf", ".docx"}


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError("Require size >= 1 and 0 <= overlap < size")
    chunks, start = [], 0
    while start < len(cleaned):
        end = min(start + size, len(cleaned))
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(cleaned):
            break
        start = end - overlap
    return chunks


def extract_text(filename: str, raw: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md"}:
        return raw.decode("utf-8")
    if suffix == ".pdf":
        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(raw)).pages)
    if suffix == ".docx":
        return "\n".join(p.text for p in Document(io.BytesIO(raw)).paragraphs)
    raise ValueError("Supported formats are .txt, .md, .pdf, and .docx")


def ingest_text(
    filename: str, text: str, user_id: str = "local", access_token: str | None = None,
    raw_bytes: bytes | None = None, media_type: str | None = None,
    workspace_id: str | None = None,
) -> tuple[int | str, int]:
    settings = get_settings()
    backend = getattr(settings, "database_backend", "sqlite").lower()
    if backend == "supabase":
        if not access_token:
            raise RuntimeError("A verified Supabase access token is required for Postgres storage")
        payload = raw_bytes if raw_bytes is not None else text.encode("utf-8")
        return SupabaseRepository(access_token, user_id, workspace_id).enqueue_document(
            Path(filename).name,
            payload,
            media_type or mimetypes.guess_type(filename)[0] or "application/octet-stream",
            workspace_id,
        )
    if backend != "sqlite":
        raise ValueError("DATABASE_BACKEND must be sqlite or supabase")
    if not text.strip():
        raise ValueError("Document is empty or contains no extractable text")
    chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)

    digest = hashlib.sha256(f"{user_id}:{text}".encode()).hexdigest()
    initialize_database()
    with connection() as conn:
        existing = conn.execute(
            "SELECT id FROM documents WHERE content_hash = ? AND user_id = ?", (digest, user_id)
        ).fetchone()
        if existing:
            return int(existing["id"]), 0
        cursor = conn.execute(
            "INSERT INTO documents(filename, content_hash, user_id) VALUES (?, ?, ?)",
            (Path(filename).name, digest, user_id),
        )
        doc_id = int(cursor.lastrowid)
        rows = []
        for index, chunk in enumerate(chunks):
            try:
                vector = embed_text(chunk)
            except (RuntimeError, ValueError):
                vector = None
            rows.append((doc_id, index, chunk, json.dumps(vector) if vector else None))
        conn.executemany(
            "INSERT INTO chunks(document_id, chunk_index, content, embedding) VALUES (?, ?, ?, ?)", rows
        )
    return doc_id, len(chunks)


def ingest_bytes(
    filename: str, raw: bytes, user_id: str = "local", access_token: str | None = None,
    workspace_id: str | None = None,
) -> tuple[int | str, int]:
    settings = get_settings()
    if getattr(settings, "database_backend", "sqlite").lower() == "supabase":
        if not access_token:
            raise RuntimeError("A verified Supabase access token is required for Postgres storage")
        return SupabaseRepository(access_token, user_id).enqueue_document(
            Path(filename).name,
            raw,
            mimetypes.guess_type(filename)[0] or "application/octet-stream",
            workspace_id,
        )
    return ingest_text(
        filename,
        extract_text(filename, raw),
        user_id,
        access_token,
        raw,
        mimetypes.guess_type(filename)[0] or "application/octet-stream",
        workspace_id,
    )


def ingest_file(
    path: Path, user_id: str = "local", access_token: str | None = None,
    workspace_id: str | None = None,
) -> tuple[int | str, int]:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported document format")
    return ingest_bytes(path.name, path.read_bytes(), user_id, access_token, workspace_id)


def ingest_folder(
    folder: Path, user_id: str = "local", access_token: str | None = None,
    workspace_id: str | None = None,
):
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            doc_id, count = ingest_file(path, user_id, access_token, workspace_id)
            results.append((path.name, doc_id, count))
    return results

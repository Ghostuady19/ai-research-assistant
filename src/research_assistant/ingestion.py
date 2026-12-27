import hashlib
import io
import json
from pathlib import Path
from docx import Document
from pypdf import PdfReader
from research_assistant.config import get_settings
from research_assistant.database import connection, initialize_database
from research_assistant.embeddings import embed_text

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

def ingest_text(filename: str, text: str, user_id: str = "local") -> tuple[int, int]:
    if not text.strip():
        raise ValueError("Document is empty or contains no extractable text")
    settings = get_settings()
    chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
    digest = hashlib.sha256(f"{user_id}:{text}".encode("utf-8")).hexdigest()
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

def ingest_bytes(filename: str, raw: bytes, user_id: str = "local") -> tuple[int, int]:
    return ingest_text(filename, extract_text(filename, raw), user_id)

def ingest_file(path: Path, user_id: str = "local") -> tuple[int, int]:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported document format")
    return ingest_bytes(path.name, path.read_bytes(), user_id)

def ingest_folder(folder: Path, user_id: str = "local"):
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            doc_id, count = ingest_file(path, user_id)
            results.append((path.name, doc_id, count))
    return results

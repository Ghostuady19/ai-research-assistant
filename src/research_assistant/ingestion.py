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
        reader = PdfReader(io.BytesIO(raw))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        document = Document(io.BytesIO(raw))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)
    raise ValueError("Supported formats are .txt, .md, .pdf, and .docx")


def ingest_text(filename: str, text: str) -> tuple[int, int]:
    if not text.strip():
        raise ValueError("Document is empty or contains no extractable text")
    settings = get_settings()
    chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    initialize_database()
    with connection() as conn:
        existing = conn.execute(
            "SELECT id FROM documents WHERE content_hash = ?", (digest,)
        ).fetchone()
        if existing:
            return int(existing["id"]), 0
        cursor = conn.execute(
            "INSERT INTO documents(filename, content_hash) VALUES (?, ?)",
            (Path(filename).name, digest),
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
            "INSERT INTO chunks(document_id, chunk_index, content, embedding) "
            "VALUES (?, ?, ?, ?)",
            rows,
        )
    return doc_id, len(chunks)


def ingest_bytes(filename: str, raw: bytes) -> tuple[int, int]:
    return ingest_text(filename, extract_text(filename, raw))


def ingest_file(path: Path) -> tuple[int, int]:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported document format")
    return ingest_bytes(path.name, path.read_bytes())


def ingest_folder(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            doc_id, count = ingest_file(path)
            results.append((path.name, doc_id, count))
    return results

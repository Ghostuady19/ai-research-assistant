import hashlib
from pathlib import Path

from research_assistant.config import get_settings
from research_assistant.database import connection, initialize_database

SUPPORTED_SUFFIXES = {".txt", ".md"}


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


def ingest_text(filename: str, text: str) -> tuple[int, int]:
    if not text.strip():
        raise ValueError("Document is empty")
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
        conn.executemany(
            "INSERT INTO chunks(document_id, chunk_index, content) VALUES (?, ?, ?)",
            [(doc_id, i, chunk) for i, chunk in enumerate(chunks)],
        )
    return doc_id, len(chunks)


def ingest_file(path: Path) -> tuple[int, int]:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Only .txt and .md files are supported")
    return ingest_text(path.name, path.read_text(encoding="utf-8"))


def ingest_folder(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            doc_id, count = ingest_file(path)
            results.append((path.name, doc_id, count))
    return results

from research_assistant.database import connection, initialize_database
from research_assistant.models import Source


def search_chunks(query: str, top_k: int = 4) -> list[Source]:
    terms = [term.replace('"', '""') for term in query.split() if term.strip()]
    if not terms:
        return []
    match_query = " OR ".join(f'"{term}"' for term in terms[:20])
    initialize_database()
    with connection() as conn:
        rows = conn.execute("""
            SELECT d.id AS document_id, d.filename, c.chunk_index, c.content,
                   bm25(chunks_fts) AS rank
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN documents d ON d.id = c.document_id
            WHERE chunks_fts MATCH ?
            ORDER BY rank
            LIMIT ?
        """, (match_query, top_k)).fetchall()
    return [
        Source(document_id=row["document_id"], filename=row["filename"],
               chunk_index=row["chunk_index"], text=row["content"],
               score=float(-row["rank"]))
        for row in rows
    ]

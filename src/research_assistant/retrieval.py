import json

from research_assistant.database import connection, initialize_database
from research_assistant.embeddings import cosine_similarity, embed_text
from research_assistant.models import Source


def search_chunks(query: str, top_k: int = 5) -> list[Source]:
    terms = [term.replace('"', '""') for term in query.split() if term.strip()]
    if not terms:
        return []
    match_query = " OR ".join(f'"{term}"' for term in terms[:20])
    initialize_database()
    with connection() as conn:
        lexical_rows = conn.execute(
            """
            SELECT d.id AS document_id, d.filename, c.chunk_index, c.content,
                   c.embedding, bm25(chunks_fts) AS rank
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN documents d ON d.id = c.document_id
            WHERE chunks_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (match_query, max(top_k * 5, 20)),
        ).fetchall()
        vector_rows = conn.execute(
            """
            SELECT d.id AS document_id, d.filename, c.chunk_index, c.content, c.embedding
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE c.embedding IS NOT NULL
            """
        ).fetchall()

    scores: dict[tuple[int, int], dict] = {}
    for rank, row in enumerate(lexical_rows, 1):
        key = (row["document_id"], row["chunk_index"])
        scores[key] = {"row": row, "score": 1.0 / (60 + rank), "method": "keyword"}
    try:
        query_vector = embed_text(query)
    except (RuntimeError, ValueError):
        query_vector = None
    if query_vector:
        ranked = []
        for row in vector_rows:
            try:
                vector = json.loads(row["embedding"])
                similarity = cosine_similarity(query_vector, vector)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if similarity > 0:
                ranked.append((similarity, row))
        ranked.sort(key=lambda item: item[0], reverse=True)
        for rank, (_, row) in enumerate(ranked[: max(top_k * 5, 20)], 1):
            key = (row["document_id"], row["chunk_index"])
            if key not in scores:
                scores[key] = {"row": row, "score": 0.0, "method": "semantic"}
            scores[key]["score"] += 1.0 / (60 + rank)
            scores[key]["method"] = "hybrid"

    ordered = sorted(scores.values(), key=lambda item: item["score"], reverse=True)
    return [
        Source(
            document_id=item["row"]["document_id"],
            filename=item["row"]["filename"],
            chunk_index=item["row"]["chunk_index"],
            text=item["row"]["content"],
            score=round(item["score"], 6),
            retrieval=item["method"],
        )
        for item in ordered[:top_k]
    ]

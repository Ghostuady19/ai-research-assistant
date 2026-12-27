# Architecture

## MVP components
- **FastAPI**: HTTP validation and API routes.
- **Ingestion**: UTF-8 validation, normalization, chunking and content hashing.
- **Storage**: SQLite persistence and FTS5 index.
- **Retrieval**: lexical full-text search and ranked passages.
- **Answer service**: evidence-only response or optional LLM synthesis.

## Data flow
1. Accept a Markdown or text document.
2. Hash its content to avoid duplicate indexing.
3. Split text into overlapping character chunks.
4. Persist chunks in SQLite; FTS5 triggers maintain the search index.
5. Convert the question into a parameterized FTS query.
6. Return ranked passages and source metadata.
7. Optionally send retrieved evidence to an LLM with instructions to cite sources.

## Known limitations
- Character chunking is not token-aware and does not preserve document structure.
- FTS5 is lexical, not semantic search.
- No authentication, multi-user isolation, or production observability exists yet.
- LLM mode transmits retrieved text to the configured provider.
- Keep the API local until security controls are added.

## Next design increments
1. PDF/DOCX parser interface with strict size and type validation.
2. Embedding interface and vector-store adapter.
3. Hybrid lexical + semantic retrieval and reranking.
4. Evaluation corpus with Recall@k, MRR, citation accuracy and human review.
5. Authentication, per-user authorization and audit logs.
6. Background ingestion, metrics, backups and deployment hardening.

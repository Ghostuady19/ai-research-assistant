# AI Research Assistant

A full-stack, local-first research workspace with hybrid retrieval-augmented generation (RAG), document intelligence, optional web research, and interchangeable OpenAI/Ollama providers.

## Capabilities

- PDF, DOCX, TXT and Markdown extraction, deduplication and overlapping chunking.
- Hybrid retrieval: SQLite FTS5 keyword search plus cosine-similarity vector ranking when embeddings are configured; reciprocal-rank fusion combines results.
- OpenAI cloud models or local Ollama chat and embedding models. Evidence-only mode works without either.
- Grounded answers with evidence citations and prompt-injection resistance for retrieved document text.
- Research workflow with a structured plan, local knowledge-base search and optional Tavily web-search leads.
- Web dashboard for uploads, questions, research and document inventory.
- FastAPI/OpenAPI, optional bearer API key, Docker and GitHub Actions CI.

## Quick start (Python 3.11+ / Windows PowerShell)

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install -e ".[dev]"
    Copy-Item .env.example .env
    uvicorn research_assistant.main:app --reload

Open http://127.0.0.1:8000 for the dashboard and /docs for the API.

## Provider configuration

Set GENERATION_PROVIDER and EMBEDDING_PROVIDER independently to none, openai or ollama. Configure OPENAI_API_KEY for OpenAI. For Ollama, install it and pull models:

    ollama pull llama3.2
    ollama pull nomic-embed-text

Set OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL and OLLAMA_EMBEDDING_MODEL as needed. OpenAI generation and embeddings can be enabled independently. If embeddings are disabled or unavailable during ingestion, keyword retrieval remains available. Re-ingest existing documents after enabling embeddings to populate their vectors.

Optional Tavily web research requires TAVILY_API_KEY. API_KEY enables shared bearer-token protection; APP_ENV=production requires API_KEY.

## SaaS authentication foundation

The app supports Supabase Auth email/password sessions. Configure `SUPABASE_URL` and
`SUPABASE_PUBLISHABLE_KEY`; the dashboard signs users in through Supabase and sends
their access token to the API. The API validates each token with Supabase Auth and
uses the verified user ID to scope document ingestion, retrieval, research and listing.
Production startup fails closed if these settings are missing. Local development
without Supabase uses the isolated `local` development identity.

**Current storage boundary:** the FastAPI application still uses SQLite. A first
Postgres/pgvector multi-tenant schema is now defined in
[`supabase/migrations/20261227000100_research_workspace_pgvector.sql`](supabase/migrations/20261227000100_research_workspace_pgvector.sql),
with RLS policies for workspaces, members, documents, chunks, jobs, research runs and
audit events. It is a schema foundation only; the application has not yet been migrated
to the Postgres repository. See [the migration guide](docs/postgres-migration.md).

The previously connected Supabase project contains unrelated application tables and
must not be used for this app. No migration has been applied to any hosted database.
A dedicated Supabase project is required before end-to-end database integration.

## API

- GET / — web dashboard
- GET /health — health and configured provider status
- POST /ingest/file — upload PDF/DOCX/TXT/Markdown
- POST /ingest/folder — index supported files in inbox
- POST /ask — hybrid retrieval and grounded answer
- POST /research — research plan, knowledge-base search and optional web leads
- GET /documents — indexed document inventory

Protected endpoints accept Authorization: Bearer <API_KEY> when API_KEY is configured.

## Quality checks

    pytest -q
    ruff check .
    python -m compileall -q src tests
    docker build -t ai-research-assistant .

## Architecture and production limitations

The app uses FastAPI, SQLite/FTS5, optional persisted embeddings, reciprocal-rank fusion and interchangeable model providers. Research planning is deterministic; Tavily adds external search leads when configured. The app has a Supabase Auth and SQLite user-scoping foundation; the Postgres schema now defines tenant-aware RLS but is not yet wired into the FastAPI runtime. OCR for scanned PDFs, streaming, background ingestion and autonomous multi-tool agents remain future work. The shared API key is not a multi-user identity system.

Before public exposure, configure a strong API_KEY and APP_ENV=production, HTTPS, secret management, per-user authorization, rate limiting, monitoring and backups. LLM providers receive retrieved passages when synthesis is enabled. Review their data policies before indexing confidential information. Never commit API keys or local databases.

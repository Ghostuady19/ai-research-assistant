# Postgres and pgvector storage

AI Research Assistant supports two storage modes:

- `DATABASE_BACKEND=sqlite` (default): local-first development and tests.
- `DATABASE_BACKEND=supabase`: tenant-scoped Supabase Postgres through PostgREST using the caller's verified Supabase access token.

## Dedicated project

The hosted database is the dedicated AI Research Assistant Supabase project. The unrelated project in the same organization was not modified.

The following migrations are applied to the dedicated project:

- `20261227000100_research_workspace_pgvector.sql`: seven tenant-aware tables and RLS policies.
- `20261227000200_research_foreign_key_indexes.sql`: foreign-key supporting indexes.
- `20261227000300_research_vector_search.sql`: RLS-invoker pgvector search functions for 1536- and 768-dimension embeddings.

## Data model

- `research_workspaces`: personal/shared workspace ownership.
- `research_workspace_members`: per-user membership and role.
- `research_documents`: document metadata, tenant-scoped content hash and ingestion status.
- `research_document_chunks`: chunk text and vector embeddings.
- `research_ingestion_jobs`: durable ingestion job state.
- `research_runs`: research questions, synthesized answers and source metadata.
- `research_audit_events`: workspace-scoped audit trail.

All seven tables enable RLS. API requests use the user's verified JWT and publishable key; the repository does not use a service-role key. The first authenticated request creates a personal workspace and owner membership if the user has none. Workspace membership reads are self-only to avoid recursive RLS policy graphs. Invitation and role-management workflows are not exposed yet.

## Embedding dimensions

OpenAI `text-embedding-3-small` defaults to 1536 dimensions; Ollama `nomic-embed-text` commonly returns 768. The schema has separate nullable vector columns and HNSW cosine indexes for those two dimensions. The repository selects the matching column and dimension-specific SQL function.

If you select a different embedding model or dimensions, add a migration and matching index/function rather than coercing vectors into the wrong dimension.

## Configure Supabase mode

Set these in the server's private `.env` (never commit credentials):

```dotenv
APP_ENV=production
DATABASE_BACKEND=supabase
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
```

The dashboard signs users in with Supabase Auth. API routes validate the bearer token, then use that same JWT for every PostgREST request. RLS therefore remains active for workspace creation, document ingestion, listing, and retrieval. Do not place a service-role or database password in the browser or public environment variables.

To use local storage, keep `DATABASE_BACKEND=sqlite`; no Supabase credentials are needed for development mode.

## Current limitations

This milestone wires document metadata, chunk ingestion, document listing, keyword retrieval and pgvector retrieval to Postgres. The SQLite path remains available. The Postgres path has unit tests with mocked PostgREST responses, but live multi-user RLS integration tests still require two real authenticated test users. File bytes are not yet stored in Supabase Storage; extracted text and chunks are stored in Postgres. Durable ingestion workers, invitation flows, audit event emission and research-run persistence remain future work.

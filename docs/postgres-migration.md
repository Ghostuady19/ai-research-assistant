# Postgres and pgvector foundation

This migration adds the first durable, multi-tenant storage schema for AI Research Assistant.

## Safety boundary

**Apply this migration only to a dedicated Supabase project created for AI Research Assistant.** The previously connected Supabase project contains unrelated EnrollFlow tables and must not be used for this app. No migration has been applied to that project.

Migration: `supabase/migrations/20261227000100_research_workspace_pgvector.sql`

## Data model

- `research_workspaces`: personal/shared workspace ownership.
- `research_workspace_members`: per-user membership and role.
- `research_documents`: document metadata, tenant-scoped content hash and ingestion status.
- `research_document_chunks`: chunk text and vector embeddings.
- `research_ingestion_jobs`: durable ingestion job state.
- `research_runs`: research questions, synthesized answers and source metadata.
- `research_audit_events`: workspace-scoped audit trail.

All seven tables enable RLS. Client access is restricted to the authenticated role and policies require workspace membership. Workspace membership reads are self-only to avoid recursive RLS policy graphs. The first-owner membership is inserted after workspace creation. Invitation and role-management workflows are deliberately not exposed yet.

## Embedding dimensions

OpenAI `text-embedding-3-small` defaults to 1536 dimensions; Ollama `nomic-embed-text` commonly returns 768. The schema has separate nullable vector columns and HNSW cosine indexes for those two dimensions. A chunk must populate at most one embedding column. Provider/model metadata is stored beside each vector.

If you select a different embedding model or dimensions, add a migration and matching index rather than coercing vectors into the wrong dimension.

## Current limitations

This is the database schema foundation, not yet the running application storage adapter. The FastAPI code still uses SQLite. The next implementation stage must add a Postgres repository, workspace-aware API contracts, upload object storage, background job execution, and end-to-end RLS tests before production use.

The migration has not been applied to any hosted database. A separate Supabase project is required, and its estimated cost must be reviewed before creation.

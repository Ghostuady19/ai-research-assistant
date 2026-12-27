from pathlib import Path

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20261227000100_research_workspace_pgvector.sql"
)


def test_every_research_table_has_row_level_security():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    tables = [
        "research_workspaces",
        "research_workspace_members",
        "research_documents",
        "research_document_chunks",
        "research_ingestion_jobs",
        "research_runs",
        "research_audit_events",
    ]
    for table in tables:
        assert f"alter table public.{table} enable row level security" in sql
        assert f"on public.{table} for " in sql


def test_vectors_support_both_default_embedding_dimensions():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "embedding_1536 extensions.vector(1536)" in sql
    assert "embedding_768 extensions.vector(768)" in sql
    assert "research_chunks_embedding_1536_hnsw" in sql
    assert "research_chunks_embedding_768_hnsw" in sql


def test_tenant_scoped_document_deduplication_and_chunk_integrity():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "unique (workspace_id, content_hash)" in sql
    assert "unique (document_id, workspace_id)" in sql
    assert "foreign key (document_id, workspace_id)" in sql


def test_no_public_or_anonymous_data_policies_or_definer_functions():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "to anon" not in sql
    assert "to public" not in sql
    assert "security definer" not in sql
    assert "grant select, insert, update, delete on public.research_documents to authenticated" in sql


def test_initial_workspace_membership_cannot_self_assign_privileged_roles():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    policy = sql.split('create policy "research_members_insert_initial_owner"', 1)[1]
    policy = policy.split(");", 1)[0]
    assert "user_id = (select auth.uid())" in policy
    assert "role = 'owner'" in policy
    assert "w.owner_id = (select auth.uid())" in policy

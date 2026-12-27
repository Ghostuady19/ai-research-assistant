from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "supabase" / "migrations" / "20261227000100_research_workspace_pgvector.sql"
INDEX_MIGRATION = ROOT / "supabase" / "migrations" / "20261227000200_research_foreign_key_indexes.sql"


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
    assert "unique (id, workspace_id)" in sql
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


def test_foreign_key_indexes_cover_supabase_linter_findings():
    sql = INDEX_MIGRATION.read_text(encoding="utf-8").lower()
    expected_indexes = [
        "research_documents_created_by_idx",
        "research_chunks_document_workspace_idx",
        "research_jobs_created_by_idx",
        "research_jobs_document_idx",
        "research_runs_created_by_idx",
        "research_audit_actor_idx",
    ]
    for index in expected_indexes:
        assert f"create index if not exists {index}" in sql



def test_worker_claim_function_is_service_role_only_and_lease_based():
    migration = (
        ROOT / "supabase" / "migrations" / "20261227000500_worker_queue_research_history.sql"
    ).read_text(encoding="utf-8").lower()
    assert "for update skip locked" in migration
    assert "security definer" in migration
    assert "set search_path = ''" in migration
    assert "revoke all on function public.claim_research_ingestion_jobs" in migration
    assert "from public, anon, authenticated" in migration
    assert "to service_role" in migration
    assert "attempts < max_attempts" in migration
    assert "locked_at" in migration


def test_worker_and_research_history_routes_are_present():
    from research_assistant.main import app

    paths = {route.path for route in app.routes}
    assert "/research/history" in paths
    assert "/ingestion/jobs" in paths
    assert "/audit/events" in paths

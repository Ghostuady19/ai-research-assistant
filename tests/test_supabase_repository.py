from types import SimpleNamespace

from research_assistant import supabase_repository
from research_assistant.supabase_repository import SupabaseRepository


def settings():
    return SimpleNamespace(
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
        embedding_provider="ollama",
        ollama_embedding_model="nomic-embed-text",
        openai_embedding_model="text-embedding-3-small",
        generation_provider="ollama",
        openai_model="gpt-4.1-mini",
        ollama_chat_model="llama3.2",
    )


def test_workspace_is_created_and_owner_membership_is_inserted(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    repository = SupabaseRepository("user-jwt", "user-123")
    calls = []

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET" and "research_workspace_members" in path:
            return []
        if method == "GET" and "research_workspaces" in path:
            return []
        if method == "POST" and "research_workspaces" in path:
            return [{"id": "workspace-123"}]
        return []

    monkeypatch.setattr(repository, "_request", fake_request)

    assert repository.workspace_id() == "workspace-123"
    assert calls[-1] == (
        "POST",
        "research_workspace_members",
        {"workspace_id": "workspace-123", "user_id": "user-123", "role": "owner"},
    )


def test_vector_search_uses_dimension_specific_rpc_and_returns_sources(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    monkeypatch.setattr(supabase_repository, "embed_text", lambda _text: [0.5] * 768)
    repository = SupabaseRepository("user-jwt", "user-123")
    monkeypatch.setattr(repository, "workspace_id", lambda: "workspace-123")
    calls = []

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        if "research_documents?" in path:
            return [{"id": "document-123", "filename": "notes.md"}]
        if "research_document_chunks?" in path:
            return []
        if path == "rpc/search_research_chunks_768":
            return [{
                "document_id": "document-123",
                "filename": "notes.md",
                "chunk_index": 0,
                "content": "A relevant research passage",
                "similarity": 0.91,
            }]
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(repository, "_request", fake_request)

    results = repository.search_chunks("research question", top_k=3)

    assert calls[-1][1] == "rpc/search_research_chunks_768"
    assert results[0].document_id == "document-123"
    assert results[0].filename == "notes.md"
    assert results[0].retrieval == "semantic"




def test_supabase_ingestion_uploads_and_enqueues_without_embedding(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    repository = SupabaseRepository("user-jwt", "user-123")
    monkeypatch.setattr(repository, "workspace_id", lambda: "workspace-123")
    requests = []
    uploads = []

    def fake_request(method, path, payload=None):
        requests.append((method, path, payload))
        if method == "GET":
            return []
        if path == "research_ingestion_jobs?select=id":
            return [{"id": "job-123"}]
        return []

    def fake_storage(method, path, raw=None, media_type="application/octet-stream"):
        uploads.append((method, path, raw, media_type))
        return {}

    monkeypatch.setattr(repository, "_request", fake_request)
    monkeypatch.setattr(repository, "_storage_request", fake_storage)

    document_id, count = repository.enqueue_document("notes.md", b"# hello world", "text/markdown")

    assert document_id
    assert count == 0
    assert uploads[0][0] == "POST"
    assert uploads[0][1].startswith("object/research-documents/workspace-123/")
    assert uploads[0][2] == b"# hello world"
    assert uploads[0][3] == "text/markdown"
    document_insert = next(payload for method, path, payload in requests if path == "research_documents")
    assert document_insert["status"] == "queued"
    job_insert = next(payload for method, path, payload in requests if path == "research_ingestion_jobs?select=id")
    assert job_insert["status"] == "queued"
    assert job_insert["document_id"] == document_id
    assert not any(path == "research_document_chunks" for _, path, _ in requests)


def test_research_run_persists_sources_and_emits_audit_event(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    repository = SupabaseRepository("user-jwt", "user-123")
    monkeypatch.setattr(repository, "workspace_id", lambda: "workspace-123")
    calls = []

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "research_runs?select=id":
            return [{"id": "run-123"}]
        return []

    monkeypatch.setattr(repository, "_request", fake_request)
    run_id = repository.create_research_run(
        "What is RAG?", "A grounded synthesis.", [{"document_id": "doc-1"}], {"subquestions": ["q1"]}
    )
    assert run_id == "run-123"
    assert calls[0][2]["sources"] == [{"document_id": "doc-1"}]
    assert calls[1][1] == "research_audit_events"
    assert calls[1][2]["event_type"] == "research.completed"


def test_selected_workspace_requires_verified_membership(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    repository = SupabaseRepository("user-jwt", "user-123", "11111111-1111-4111-8111-111111111111")
    calls = []

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        return []

    monkeypatch.setattr(repository, "_request", fake_request)
    try:
        repository.workspace_id()
    except PermissionError as exc:
        assert "not a member" in str(exc)
    else:
        raise AssertionError("A non-member must not select another workspace")
    assert len(calls) == 1
    assert "workspace_id=eq.11111111-1111-4111-8111-111111111111" in calls[0][1]
    assert "user_id=eq.user-123" in calls[0][1]


def test_selected_workspace_is_used_after_membership_check(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    repository = SupabaseRepository("user-jwt", "user-123", "22222222-2222-4222-8222-222222222222")
    calls = []

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        return [{"workspace_id": "22222222-2222-4222-8222-222222222222"}]

    monkeypatch.setattr(repository, "_request", fake_request)
    assert repository.workspace_id() == "22222222-2222-4222-8222-222222222222"
    assert repository.workspace_id() == "22222222-2222-4222-8222-222222222222"
    assert len(calls) == 1


def test_malformed_workspace_id_is_rejected_before_database_request(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    repository = SupabaseRepository("user-jwt", "user-123", "not-a-uuid")
    monkeypatch.setattr(
        repository, "_request",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("database should not be queried")),
    )
    try:
        repository.workspace_id()
    except PermissionError as exc:
        assert "invalid" in str(exc)
    else:
        raise AssertionError("Malformed workspace IDs must be rejected")

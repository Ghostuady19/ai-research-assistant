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


def test_ingestion_persists_768_dimension_ollama_embeddings(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    monkeypatch.setattr(supabase_repository, "embed_text", lambda _text: [0.25] * 768)
    repository = SupabaseRepository("user-jwt", "user-123")
    monkeypatch.setattr(repository, "workspace_id", lambda: "workspace-123")
    inserted_chunks = []
    requests = []

    def fake_request(method, path, payload=None):
        requests.append((method, path, payload))
        if method == "GET":
            return []
        if path == "research_ingestion_jobs?select=id":
            return [{"id": "job-123"}]
        if path == "research_document_chunks":
            inserted_chunks.extend(payload)
            return []
        return []

    monkeypatch.setattr(repository, "_request", fake_request)
    monkeypatch.setattr(repository, "_storage_request", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(repository, "_delete_storage_object", lambda _path: None)

    document_id, count = repository.ingest_document("notes.md", "hello world", ["hello world"])

    assert document_id
    assert count == 1
    assert len(inserted_chunks[0]["embedding_768"].strip("[]").split(",")) == 768
    assert "embedding_1536" not in inserted_chunks[0]
    assert inserted_chunks[0]["workspace_id"] == "workspace-123"
    assert any(
        path.startswith("research_ingestion_jobs?id=eq.job-123")
        and payload.get("status") == "completed"
        for _, path, payload in requests
        if payload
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



def test_supabase_ingestion_uploads_original_and_tracks_job(monkeypatch):
    monkeypatch.setattr(supabase_repository, "get_settings", settings)
    monkeypatch.setattr(supabase_repository, "embed_text", lambda _text: [0.1] * 768)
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
    monkeypatch.setattr(repository, "_delete_storage_object", lambda _path: None)

    document_id, count = repository.ingest_document(
        "notes.md", "hello world", ["hello world"], b"# hello world", "text/markdown"
    )

    assert document_id
    assert count == 1
    assert uploads[0][0] == "POST"
    assert uploads[0][1].startswith("object/research-documents/workspace-123/")
    assert uploads[0][2] == b"# hello world"
    assert uploads[0][3] == "text/markdown"
    assert any("research_ingestion_jobs" in path and payload.get("status") == "completed"
               for _, path, payload in requests if payload)

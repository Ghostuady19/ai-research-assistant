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

    def fake_request(method, path, payload=None):
        if method == "GET":
            return []
        if path == "research_documents?select=id":
            return [{"id": "document-123"}]
        if path == "research_document_chunks":
            inserted_chunks.extend(payload)
            return []
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(repository, "_request", fake_request)

    document_id, count = repository.ingest_document("notes.md", "hello world", ["hello world"])

    assert document_id == "document-123"
    assert count == 1
    assert len(inserted_chunks[0]["embedding_768"].strip("[]").split(",")) == 768
    assert "embedding_1536" not in inserted_chunks[0]
    assert inserted_chunks[0]["workspace_id"] == "workspace-123"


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

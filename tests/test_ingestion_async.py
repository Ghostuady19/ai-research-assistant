from types import SimpleNamespace

from research_assistant import ingestion


def test_supabase_upload_skips_extraction_and_chunking(monkeypatch):
    captured = {}

    class FakeRepository:
        def __init__(self, access_token, user_id, workspace_id=None):
            captured["auth"] = (access_token, user_id)

        def enqueue_document(self, filename, raw, media_type):
            captured["upload"] = (filename, raw, media_type)
            return "doc-123", 0

    monkeypatch.setattr(
        ingestion, "get_settings", lambda: SimpleNamespace(database_backend="supabase")
    )
    monkeypatch.setattr(ingestion, "SupabaseRepository", FakeRepository)

    def unexpected_extract(*_args, **_kwargs):
        raise AssertionError("API must not parse uploaded bytes")

    monkeypatch.setattr(ingestion, "extract_text", unexpected_extract)
    monkeypatch.setattr(
        ingestion, "chunk_text",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("API must not chunk")),
    )

    result = ingestion.ingest_bytes("notes.txt", b"raw document bytes", "user-1", "verified-jwt")

    assert result == ("doc-123", 0)
    assert captured["auth"] == ("verified-jwt", "user-1")
    assert captured["upload"] == ("notes.txt", b"raw document bytes", "text/plain")


def test_supabase_ingest_text_queues_text_without_chunking(monkeypatch):
    captured = {}

    class FakeRepository:
        def __init__(self, access_token, user_id, workspace_id=None):
            pass

        def enqueue_document(self, filename, raw, media_type):
            captured["upload"] = (filename, raw, media_type)
            return "doc-456", 0

    monkeypatch.setattr(
        ingestion, "get_settings", lambda: SimpleNamespace(database_backend="supabase")
    )
    monkeypatch.setattr(ingestion, "SupabaseRepository", FakeRepository)
    monkeypatch.setattr(
        ingestion, "chunk_text",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("API must not chunk")),
    )

    result = ingestion.ingest_text("notes.md", "# notes", "user-1", "verified-jwt")

    assert result == ("doc-456", 0)
    assert captured["upload"] == ("notes.md", b"# notes", "text/markdown")

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from research_assistant import auth, database, ingestion, retrieval


def test_development_identity_is_local(monkeypatch):
    settings = SimpleNamespace(app_env="development", supabase_url=None, supabase_publishable_key=None)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    assert auth.get_current_user(None) == "local"

def test_production_requires_bearer_token(monkeypatch):
    settings = SimpleNamespace(app_env="production", supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test")
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    with pytest.raises(HTTPException) as error:
        auth.get_current_user(None)
    assert error.value.status_code == 401

def test_production_fails_closed_without_supabase(monkeypatch):
    settings = SimpleNamespace(app_env="production", supabase_url=None, supabase_publishable_key=None)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    with pytest.raises(HTTPException) as error:
        auth.get_current_user(None)
    assert error.value.status_code == 503

def test_user_documents_are_isolated(tmp_path, monkeypatch):
    settings = SimpleNamespace(database_path=tmp_path / "tenants.db", chunk_size=300, chunk_overlap=20)
    monkeypatch.setattr(database, "get_settings", lambda: settings)
    monkeypatch.setattr(ingestion, "get_settings", lambda: settings)
    monkeypatch.setattr(retrieval, "embed_text", lambda _text: None)
    text = "Private workspace research about distributed AI systems."
    first_id, _ = ingestion.ingest_text("private.txt", text, "user-a")
    second_id, _ = ingestion.ingest_text("private.txt", text, "user-b")
    assert first_id != second_id
    assert retrieval.search_chunks("distributed AI", 5, "user-a")
    assert retrieval.search_chunks("distributed AI", 5, "user-b")
    assert retrieval.search_chunks("distributed AI", 5, "user-c") == []

def test_duplicate_detection_is_scoped_to_user(tmp_path, monkeypatch):
    settings = SimpleNamespace(database_path=tmp_path / "dedupe.db", chunk_size=300, chunk_overlap=20)
    monkeypatch.setattr(database, "get_settings", lambda: settings)
    monkeypatch.setattr(ingestion, "get_settings", lambda: settings)
    monkeypatch.setattr(retrieval, "embed_text", lambda _text: None)
    first, count = ingestion.ingest_text("same.txt", "Shared words in separate accounts.", "a")
    duplicate, duplicate_count = ingestion.ingest_text("same.txt", "Shared words in separate accounts.", "a")
    other, other_count = ingestion.ingest_text("same.txt", "Shared words in separate accounts.", "b")
    assert first == duplicate
    assert count == 1 and duplicate_count == 0
    assert other != first and other_count == 1

from types import SimpleNamespace

from research_assistant import database, ingestion, retrieval


def test_ingest_deduplicate_and_retrieve(tmp_path, monkeypatch):
    settings = SimpleNamespace(
        database_path=tmp_path / "test.db",
        chunk_size=200,
        chunk_overlap=10,
    )
    monkeypatch.setattr(database, "get_settings", lambda: settings)
    monkeypatch.setattr(ingestion, "get_settings", lambda: settings)

    document_id, chunks_created = ingestion.ingest_text(
        "research.md",
        "Retrieval augmented generation uses evidence retrieval to ground language model answers.",
    )

    duplicate_id, duplicate_chunks = ingestion.ingest_text(
        "duplicate.md",
        "Retrieval augmented generation uses evidence retrieval to ground language model answers.",
    )

    results = retrieval.search_chunks("evidence retrieval", top_k=3)

    assert document_id == duplicate_id
    assert chunks_created == 1
    assert duplicate_chunks == 0
    assert results
    assert results[0].filename == "research.md"
    assert "evidence retrieval" in results[0].text

from types import SimpleNamespace

from research_assistant import worker


def test_worker_processes_queued_document_and_completes_job(monkeypatch):
    settings = SimpleNamespace(
        chunk_size=900,
        chunk_overlap=100,
        embedding_provider="ollama",
        ollama_embedding_model="nomic-embed-text",
        openai_embedding_model="text-embedding-3-small",
    )
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "embed_text", lambda _text: [0.5] * 768)
    instance = worker.IngestionWorker.__new__(worker.IngestionWorker)
    calls = []

    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET":
            return [{
                "id": "doc-1",
                "workspace_id": "ws-1",
                "filename": "notes.txt",
                "storage_bucket": "research-documents",
                "storage_path": "ws-1/doc-1/notes.txt",
            }]
        return []

    monkeypatch.setattr(instance, "_request", fake_request)
    monkeypatch.setattr(instance, "_download", lambda _bucket, _path: b"RAG research content")

    instance.process({
        "id": "job-1",
        "document_id": "doc-1",
        "workspace_id": "ws-1",
        "attempts": 1,
        "max_attempts": 3,
    })

    chunk_insert = next(payload for method, path, payload in calls if path == "research_document_chunks")
    assert chunk_insert[0]["embedding_768"].startswith("[")
    assert any(path == "research_documents?id=eq.doc-1" and payload["status"] == "ready"
               for _, path, payload in calls if payload)
    assert any(path == "research_ingestion_jobs?id=eq.job-1" and payload["status"] == "completed"
               for _, path, payload in calls if payload)
    assert any(
        path == "research_audit_events" and payload.get("event_type") == "document.ingestion_completed"
        for _, path, payload in calls
        if payload
    )


def test_worker_failure_schedules_bounded_retry(monkeypatch):
    instance = worker.IngestionWorker.__new__(worker.IngestionWorker)
    calls = []
    def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        return []

    monkeypatch.setattr(instance, "_request", fake_request)
    instance._finish_failure({
        "id": "job-2",
        "document_id": "doc-2",
        "workspace_id": "ws-1",
        "attempts": 1,
        "max_attempts": 3,
    }, "temporary provider outage")
    job_update = next(payload for _, path, payload in calls if path == "research_ingestion_jobs?id=eq.job-2")
    assert job_update["status"] == "queued"
    assert job_update["locked_at"] is None
    assert job_update["available_at"]

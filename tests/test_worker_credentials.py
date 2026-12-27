from types import SimpleNamespace

from research_assistant import worker


def settings(secret_key=None, legacy_key=None):
    return SimpleNamespace(
        supabase_url="https://example.supabase.co",
        supabase_secret_key=secret_key,
        supabase_service_role_key=legacy_key,
        worker_id="test-worker",
        worker_batch_size=1,
        worker_lease_seconds=60,
    )


def test_worker_uses_secret_key_without_authorization_bearer(monkeypatch):
    monkeypatch.setattr(
        worker, "get_settings",
        lambda: settings(secret_key="sb_secret_modern", legacy_key="legacy-service-role-jwt"),
    )
    instance = worker.IngestionWorker()
    captured = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return b"[]"

    def fake_urlopen(request, timeout):
        captured.append(request)
        return Response()

    monkeypatch.setattr(worker, "urlopen", fake_urlopen)
    instance._request("GET", "research_ingestion_jobs")
    instance._download("private-research-sources", "workspace/document.txt")
    assert len(captured) == 2
    for request in captured:
        assert request.get_header("Apikey") == "sb_secret_modern"
        assert request.get_header("Authorization") is None


def test_worker_retains_legacy_service_role_jwt_fallback(monkeypatch):
    monkeypatch.setattr(
        worker, "get_settings",
        lambda: settings(legacy_key="legacy-service-role-jwt"),
    )
    instance = worker.IngestionWorker()
    assert instance.key == "legacy-service-role-jwt"
    assert instance.use_bearer is True

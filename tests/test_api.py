from fastapi.testclient import TestClient

from research_assistant.main import app


def test_health():
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_upload_rejects_unsupported_extension():
    with TestClient(app) as client:
        response = client.post(
            "/ingest/file",
            files={"file": ("payload.exe", b"nope", "application/octet-stream")},
        )
    assert response.status_code == 415

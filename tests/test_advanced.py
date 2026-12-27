from fastapi.testclient import TestClient

from research_assistant.config import get_settings
from research_assistant.database import connection, initialize_database
from research_assistant.embeddings import cosine_similarity
from research_assistant.ingestion import chunk_text, extract_text
from research_assistant.main import app
from research_assistant.research import plan_subquestions


def test_cosine_similarity():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0


def test_chunking_rejects_invalid_overlap():
    try:
        chunk_text("hello", 10, 10)
    except ValueError as exc:
        assert "overlap" in str(exc)
    else:
        raise AssertionError("Expected invalid overlap to fail")


def test_extract_text_formats():
    assert extract_text("notes.txt", b"research notes") == "research notes"


def test_research_plan_has_three_angles():
    questions = plan_subquestions("AI safety evaluation")
    assert len(questions) == 3
    assert any("limitations" in item for item in questions)


def test_database_migrates_embedding_column(tmp_path):
    settings = get_settings()
    original = settings.database_path
    settings.database_path = tmp_path / "test.db"
    try:
        initialize_database()
        with connection() as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(chunks)")}
        assert "embedding" in columns
    finally:
        settings.database_path = original


def test_api_health_and_dashboard():
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/").status_code == 200

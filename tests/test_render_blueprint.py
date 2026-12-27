from pathlib import Path


def test_render_blueprint_defines_separate_api_and_worker_services():
    blueprint = Path("render.yaml").read_text(encoding="utf-8")

    assert "name: ai-research-assistant-api" in blueprint
    assert "name: ai-research-assistant-worker" in blueprint
    assert "type: web" in blueprint
    assert "type: worker" in blueprint
    assert "healthCheckPath: /health" in blueprint
    assert "uvicorn research_assistant.main:app" in blueprint
    assert "python -m research_assistant.worker" in blueprint


def test_render_blueprint_keeps_credentials_out_of_source():
    blueprint = Path("render.yaml").read_text(encoding="utf-8")

    for key in (
        "SUPABASE_URL",
        "SUPABASE_PUBLISHABLE_KEY",
        "SUPABASE_SECRET_KEY",
        "OPENAI_API_KEY",
    ):
        assert f"key: {key}\n        sync: false" in blueprint

    assert "sb_secret_" not in blueprint
    assert "key: PUBLIC_APP_URL\n        fromService:" in blueprint
    assert "envVarKey: RENDER_EXTERNAL_URL" in blueprint
    assert "eyJ" not in blueprint


def test_render_blueprint_uses_supabase_and_safe_provider_defaults():
    blueprint = Path("render.yaml").read_text(encoding="utf-8")

    assert blueprint.count("key: DATABASE_BACKEND\n        value: supabase") == 2
    assert blueprint.count("key: APP_ENV\n        value: production") == 2
    assert blueprint.count("key: GENERATION_PROVIDER\n        value: none") == 2
    assert blueprint.count("key: EMBEDDING_PROVIDER\n        value: none") == 2

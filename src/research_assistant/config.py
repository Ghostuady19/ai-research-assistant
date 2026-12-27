from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Research Assistant"
    app_env: str = "development"
    database_backend: str = "sqlite"
    database_path: Path = Path("data/research.db")
    inbox_path: Path = Path("data/inbox")
    chunk_size: int = 900
    chunk_overlap: int = 150
    default_top_k: int = 5
    generation_provider: str = "none"
    embedding_provider: str = "none"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.2"
    ollama_embedding_model: str = "nomic-embed-text"
    tavily_api_key: str | None = None
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_secret_key: str | None = None
    supabase_service_role_key: str | None = None
    public_app_url: str | None = None
    worker_id: str = "research-worker"
    worker_poll_seconds: float = 3.0
    worker_batch_size: int = 2
    worker_lease_seconds: int = 300
    max_upload_mb: int = 15
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

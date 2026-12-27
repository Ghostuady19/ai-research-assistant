import json
import math
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from research_assistant.config import get_settings


def _post_json(url: str, payload: dict, headers: dict | None = None) -> dict:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Embedding provider request failed: {exc}") from exc


def embed_text(text: str) -> list[float] | None:
    settings = get_settings()
    provider = settings.embedding_provider.lower()
    if provider == "none":
        return None
    if provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAI embeddings")
        result = _post_json(
            "https://api.openai.com/v1/embeddings",
            {"model": settings.openai_embedding_model, "input": text},
            {"Authorization": f"Bearer {settings.openai_api_key}"},
        )
        return result["data"][0]["embedding"]
    if provider == "ollama":
        result = _post_json(
            f"{settings.ollama_base_url.rstrip('/')}/api/embed",
            {"model": settings.ollama_embedding_model, "input": text},
        )
        return result["embeddings"][0]
    raise ValueError("EMBEDDING_PROVIDER must be none, openai, or ollama")


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)

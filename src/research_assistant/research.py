import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from research_assistant.config import get_settings
from research_assistant.models import Source
from research_assistant.retrieval import search_chunks
from research_assistant.services import build_grounded_answer


def plan_subquestions(question: str) -> list[str]:
    clean = question.strip().rstrip("?. ")
    return [
        f"What are the core concepts and definitions related to {clean}?",
        f"What evidence, examples, and practical applications address {clean}?",
        f"What limitations, risks, and unresolved questions concern {clean}?",
    ]


def web_search(query: str) -> list[dict[str, str]]:
    key = get_settings().tavily_api_key
    if not key:
        return []
    payload = json.dumps(
        {"api_key": key, "query": query, "search_depth": "basic", "max_results": 5}
    ).encode("utf-8")
    request = Request(
        "https://api.tavily.com/search",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return []
    return [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content", ""),
        }
        for item in data.get("results", [])
    ]


def run_research(question: str, top_k: int, include_web: bool):
    subquestions = plan_subquestions(question)
    found: dict[tuple[int, int], Source] = {}
    for subquestion in [question, *subquestions]:
        for source in search_chunks(subquestion, top_k):
            found[(source.document_id, source.chunk_index)] = source
    sources = list(found.values())[: top_k * 2]
    web_sources = web_search(question) if include_web else []
    answer, _ = build_grounded_answer(question, sources)
    if web_sources:
        web_context = "\n".join(
            f"- {item['title']}: {item['content']} ({item['url']})" for item in web_sources
        )
        answer += (
            "\n\nWeb research leads (verify original pages before relying on them):\n"
            + web_context
        )
    return subquestions, answer, sources, web_sources

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=15)
    provider: str | None = Field(default=None, pattern="^(none|openai|ollama)$")


class Source(BaseModel):
    document_id: int | str
    filename: str
    chunk_index: int
    text: str
    score: float
    retrieval: str = "keyword"


class AskResponse(BaseModel):
    answer: str
    mode: str
    sources: list[Source]


class IngestResponse(BaseModel):
    filename: str
    chunks_created: int
    document_id: int | str
    status: str = "completed"


class ResearchRequest(BaseModel):
    question: str = Field(min_length=8, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=10)
    include_web: bool = False


class ResearchResponse(BaseModel):
    question: str
    subquestions: list[str]
    synthesis: str
    sources: list[Source]
    web_sources: list[dict[str, str]] = []
    run_id: str | None = None

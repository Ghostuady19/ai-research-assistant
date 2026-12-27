from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    top_k: int = Field(default=4, ge=1, le=10)


class Source(BaseModel):
    document_id: int
    filename: str
    chunk_index: int
    text: str
    score: float


class AskResponse(BaseModel):
    answer: str
    mode: str
    sources: list[Source]


class IngestResponse(BaseModel):
    filename: str
    chunks_created: int
    document_id: int

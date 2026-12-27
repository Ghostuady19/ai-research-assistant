# AI Research Assistant

A local-first research workspace for indexing Markdown/text documents, retrieving relevant evidence, and optionally generating grounded answers with an LLM.

## Features
- Ingest `.txt` and `.md` files through an API or local inbox.
- Split documents into overlapping chunks and persist them in SQLite.
- Retrieve evidence with SQLite FTS5 full-text search.
- Return source filenames and passages with each answer.
- Optional OpenAI synthesis; the baseline works without an API key.
- FastAPI, tests, Docker, and GitHub Actions CI.

## Quick start (Python 3.11+)

```bash
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
cp .env.example .env
uvicorn research_assistant.main:app --reload
```

Open http://127.0.0.1:8000/docs for interactive API documentation.

## Try it

Copy `examples/sample_research.md` into `data/inbox/`, then:

```bash
curl -X POST http://127.0.0.1:8000/ingest/folder
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"What is RAG and what are its limitations?","top_k":4}'
```

Optional LLM mode: set `OPENAI_API_KEY` and `OPENAI_MODEL` in `.env`. Never commit credentials.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/ingest/file` | Upload one text/Markdown document |
| POST | `/ingest/folder` | Index supported files in the inbox |
| POST | `/ask` | Retrieve evidence and answer a question |
| GET | `/documents` | List indexed documents |

## Architecture

```text
Client -> FastAPI -> Ingestion -> Chunking -> SQLite + FTS5
                 -> Ask -> FTS5 Retrieval -> Evidence
                                      -> Optional LLM -> Answer + Sources
```

See [docs/architecture.md](docs/architecture.md) for design and limitations.

## Quality checks

```bash
pytest
ruff check .
ruff format --check .
```

## Security and privacy
This is an early local-development MVP, not a hardened public service. Keep it local until authentication, authorization, rate limiting, TLS, upload controls, and monitoring are implemented. LLM mode sends retrieved document text to the configured provider; review its data policies before indexing sensitive information. Local databases and `.env` are excluded from Git.

## Roadmap
- [x] Text/Markdown ingestion, chunking, SQLite persistence and FTS5 retrieval
- [x] Evidence-based baseline and optional LLM synthesis
- [x] API, tests, CI and Dockerfile
- [ ] PDF/DOCX parsing
- [ ] Embeddings, vector retrieval, hybrid search and reranking
- [ ] Retrieval and answer evaluation suite
- [ ] Authentication, web UI, observability and deployment hardening

## License
MIT. See [LICENSE](LICENSE).

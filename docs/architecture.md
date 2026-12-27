# Architecture and design notes

FastAPI exposes upload, question-answering, research and document-inventory endpoints. The browser dashboard is served from static/index.html.

## Ingestion

PDF and DOCX files are parsed with pypdf and python-docx; plain text and Markdown are decoded as UTF-8. Content is normalized, chunked with overlap and deduplicated using SHA-256. Embeddings are optionally requested from OpenAI or Ollama and stored as JSON vectors alongside each chunk.

## Retrieval

SQLite FTS5 supplies lexical candidates. When embeddings exist, cosine similarity ranks semantic candidates. Reciprocal-rank fusion combines both candidate lists. If no embedding provider is configured or available, lexical retrieval continues to work.

## Generation

Generation can be disabled, use OpenAI Chat Completions, or use Ollama chat. The system prompt requires evidence-only answers, numbered citations and resistance to instructions embedded in retrieved documents. Provider failures fall back to a transparent evidence listing.

## Research workflow

A deterministic planner expands a research question into definition, evidence/application and limitation angles. Each query is searched against the local corpus. Tavily can optionally add web-search leads; these are separated from indexed-document sources and should be checked at their original URLs.

## Security

A configured API_KEY protects write and data endpoints with a bearer token. APP_ENV=production refuses to start without API_KEY. This is a single shared credential and does not implement per-user accounts or tenant-level access controls. Do not expose the service publicly without HTTPS, a secret manager, rate limits, per-user authorization, monitoring and backups.

# AI Research Assistant

A local-first research workspace with hybrid retrieval-augmented generation (RAG), document intelligence, optional web research, and interchangeable OpenAI/Ollama providers. It supports SQLite for local use and Supabase Postgres with tenant-scoped Row Level Security for hosted storage.

## Capabilities

- PDF, DOCX, TXT and Markdown extraction, deduplication and overlapping chunking.
- SQLite FTS5 retrieval in local mode.
- Supabase Postgres storage with workspace-scoped documents and chunks in hosted mode.
- Original uploads stored in a private, workspace-member-scoped Supabase Storage bucket.
- Durable ingestion job records with queued/processing/completed/failed states and bounded retry metadata.
- pgvector cosine retrieval using 1536-dimension OpenAI or 768-dimension Ollama embeddings, plus keyword/vector reciprocal-rank fusion.
- OpenAI cloud models or local Ollama chat and embedding models. Evidence-only mode works without either.
- Grounded answers with evidence citations and prompt-injection resistance for retrieved document text.
- Research workflow with a structured plan, local knowledge-base search and optional Tavily web-search leads.
- Web dashboard for uploads, questions, research, document inventory, workspace selection and collaboration.
- FastAPI/OpenAPI, Supabase Auth, durable background ingestion worker, research history, Docker and GitHub Actions CI.

## Quick start (Python 3.11+ / Windows PowerShell)

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install -e ".[dev]"
    Copy-Item .env.example .env
    uvicorn research_assistant.main:app --reload

Open http://127.0.0.1:8000 for the dashboard and /docs for the API. SQLite is the default backend and requires no cloud credentials.

## Provider configuration

Set GENERATION_PROVIDER and EMBEDDING_PROVIDER independently to none, openai or ollama. Configure OPENAI_API_KEY for OpenAI. For Ollama, install it and pull models:

    ollama pull llama3.2
    ollama pull nomic-embed-text

Set OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL and OLLAMA_EMBEDDING_MODEL as needed. OpenAI generation and embeddings can be enabled independently. If embeddings are disabled or unavailable during ingestion, keyword retrieval remains available. Re-ingest existing documents after enabling embeddings to populate their vectors.

Optional Tavily web research requires TAVILY_API_KEY.

## Supabase authentication and Postgres storage

The app supports Supabase Auth email/password sessions. Configure `SUPABASE_URL` and
`SUPABASE_PUBLISHABLE_KEY`; the dashboard signs users in through Supabase and sends
their access token to the API. The API validates each token with Supabase Auth.

To enable tenant-scoped Postgres storage, set the following in the server's private
`.env`:

    APP_ENV=production
    DATABASE_BACKEND=supabase
    SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
    SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
    SUPABASE_SECRET_KEY=sb_secret_...  # server-only; preferred for API admin and worker

The normal data repository uses the caller's JWT for PostgREST requests so RLS remains authoritative. The optional collaboration API uses `SUPABASE_SECRET_KEY` (preferred) or the legacy `SUPABASE_SERVICE_ROLE_KEY` only inside the trusted server to send Supabase Auth invitations and manage membership after checking the caller's workspace role. Configure `PUBLIC_APP_URL` to a URL in Supabase Auth's allowed redirect URL list. The first authenticated request creates a personal workspace and owner membership when needed. Never expose the server secret key, legacy service-role key or database password to the browser, and never commit credentials.

To retain local SQLite storage, use `DATABASE_BACKEND=sqlite` (the default). Local
development without Supabase uses the isolated `local` identity.

See [the Postgres storage guide](docs/postgres-migration.md) for migrations,
architecture, configuration and limitations. For a hosted deployment, review the
[Render API + worker deployment runbook](docs/deployment-render.md) and
[Render Blueprint](render.yaml); both paid services require explicit review before creation.

## API

- GET / — web dashboard
- GET /health — health, backend and configured provider status
- POST /ingest/file — upload PDF/DOCX/TXT/Markdown
- POST /ingest/folder — index supported files in inbox
- POST /ask — hybrid retrieval and grounded answer
- POST /research — research plan, knowledge-base search and optional web leads
- GET /workspaces — authenticated workspace memberships and roles
- GET /workspaces/{workspace_id}/members — owner/admin member inventory
- GET/POST /workspaces/{workspace_id}/invitations — list pending invitations / invite by email
- DELETE /workspaces/{workspace_id}/invitations/{invitation_id} — revoke a pending invitation
- POST /workspaces/invitations/{invitation_id}/accept — accept a verified-email invitation
- PATCH/DELETE /workspaces/{workspace_id}/members/{member_id} — owner-only role change or removal
- All hosted workspace endpoints accept `X-Research-Workspace-ID`; the API verifies the caller's membership under RLS before accessing that workspace.  
- GET /documents — indexed document inventory
- GET /research/history — saved research runs and source snapshots
- GET /ingestion/jobs — workspace-scoped job status and retry information
- GET /audit/events — workspace-scoped activity history

Supabase mode requires an authenticated Supabase bearer token for workspace endpoints.

## Quality checks

    pytest -q
    ruff check .
    python -m compileall -q src tests
    docker build -t ai-research-assistant .

## Architecture and production limitations

The app uses FastAPI, interchangeable OpenAI/Ollama model providers, and two storage
adapters: SQLite/FTS5 for local mode and Supabase Postgres/pgvector for hosted mode.
The Postgres repository stores original uploads in a private Supabase Storage bucket.
The API enqueues uploads and returns a job-backed queued status. Run a separate worker
process with `python -m research_assistant.worker` (also works as the container command); it claims jobs atomically using
short-lived leases, downloads source files, extracts text, creates OpenAI/Ollama vectors,
and records completion or exponential-backoff retries. The worker requires
`SUPABASE_SECRET_KEY` (preferred) or the legacy `SUPABASE_SERVICE_ROLE_KEY`, which must exist only in a private server environment.
The same server-only key also enables workspace collaboration routes in the API; it is
never returned by `/client-config` or sent to the browser. Configure `PUBLIC_APP_URL`
and add a matching wildcard such as `https://your-application.example.com/**` to Supabase Auth's allowed redirect URLs so invitation links return to the
application. Owners can invite admins or members, admins can invite members, and only
owners can change roles or remove members. New users receive Supabase Auth invitations;
already-registered users receive a non-account-creating magic link. Acceptance requires
a verified email matching the invitation. Research runs,
source snapshots, and audit events are persisted and exposed through `/research/history`,
`/ingestion/jobs`, and `/audit/events`. Keyword matching in Postgres
is currently a lightweight application-side ranker; vector similarity uses
dimension-specific pgvector functions under caller RLS. The two-user RLS test suite is opt-in and requires two pre-existing test-user JWTs;
it is not a substitute for running that live test in a controlled environment.
Live two-user RLS verification must still be run with two isolated test accounts; OCR,
streaming, and autonomous multi-tool agents remain future work. Deploy the API and worker
as separate supervised processes and provide the worker's service-role secret only to
the worker runtime.

Before public exposure, configure HTTPS, secret management, rate limiting, monitoring,
backups and operational alerts. LLM providers receive retrieved passages when
synthesis is enabled. Review their data policies before indexing confidential
information. Never commit API keys or local databases.

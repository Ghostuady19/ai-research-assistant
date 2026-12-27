# Hosted deployment (Render + Supabase)

This repository includes a Render Blueprint for two independently supervised Docker services:

- **API web service** — FastAPI dashboard and authenticated API, with `/health` health checks.
- **Worker service** — durable ingestion queue consumer, started with `python -m research_assistant.worker`.

Both services use the repository Dockerfile. The database, Auth, private object storage and vector search remain in the dedicated Supabase project. The worker is deliberately not run inside the API web process: it must remain alive while the API scales or restarts.

## Before creating services

1. Confirm the target GitHub repository and Render workspace.
2. Review the current Render instance pricing and choose an appropriate region close to the Supabase project. The Blueprint uses the `starter` plan for both services; this is a paid configuration and can incur recurring charges. Do not create services until the costs and workspace are approved.
3. In Render, create a Blueprint from this repository and review the proposed API and worker resources before applying it.
4. Supply secrets directly in Render's protected environment-variable interface. Never paste them into chat, commit them, or add them to browser-visible variables.

Required API environment values:

| Variable | Value |
| --- | --- |
| `SUPABASE_URL` | URL of the dedicated AI Research Assistant Supabase project |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase publishable key |
| `SUPABASE_SECRET_KEY` | Modern server-only `sb_secret_...` key |
| `PUBLIC_APP_URL` | Automatically mapped from Render's `RENDER_EXTERNAL_URL` for the API service |
| `DATABASE_BACKEND` | `supabase` (set in Blueprint) |
| `APP_ENV` | `production` (set in Blueprint) |

Required worker environment values:

| Variable | Value |
| --- | --- |
| `SUPABASE_URL` | Same dedicated Supabase project URL |
| `SUPABASE_SECRET_KEY` | Same server-only key; worker requires it for queue and private Storage access |
| `DATABASE_BACKEND` | `supabase` (set in Blueprint) |

The API's secret key enables the trusted collaboration endpoints. The worker uses the same key for durable queue claims and private Storage downloads. The key must remain server-side in both services and must never be exposed to the browser.

## Finish Auth configuration

After Render assigns the API's HTTPS URL:

1. Confirm `PUBLIC_APP_URL` matches the API service's assigned HTTPS URL (the Blueprint maps Render's built-in `RENDER_EXTERNAL_URL` automatically).
2. In Supabase Auth URL configuration, add the URL and the required wildcard redirect path (for example, `https://your-api-host.example/**`) to the allowed redirect URLs.
3. Configure a production SMTP provider in Supabase Auth and verify email delivery before inviting real users.

## Model provider configuration

The Blueprint defaults generation and embedding to `none` so a deployment can boot without silently requiring a paid model key. Evidence-only answers and keyword retrieval remain available.

To enable OpenAI, set `GENERATION_PROVIDER=openai` and/or `EMBEDDING_PROVIDER=openai`, and add `OPENAI_API_KEY` to both services that need it (API for answering/research, worker for ingestion embeddings).

To use Ollama, run Ollama on a host reachable from the cloud services and set `OLLAMA_BASE_URL` to its private/restricted HTTPS endpoint; do not use `localhost` for a remote service. Set the corresponding provider variables to `ollama`. Keep the Ollama endpoint authenticated and network-restricted. Local Windows development can continue to use the normal local Ollama URL. OpenAI and Ollama remain independently selectable for generation and embeddings.

## Post-deployment verification checklist

- [ ] API deployment reaches **Live** and `GET /health` returns `status: ok` and `database_backend: supabase`.
- [ ] `GET /client-config` reports Auth enabled and collaboration enabled, without returning any secret.
- [ ] Supabase Auth redirects return to the deployed app; email confirmation and SMTP delivery work.
- [ ] Sign in with two disposable confirmed test accounts; run the opt-in two-user RLS integration suite from a trusted local environment.
- [ ] Upload a small TXT/MD/PDF/DOCX fixture; API returns a queued job.
- [ ] Worker claims the job, downloads the private object, processes it, and marks it completed.
- [ ] Confirm document inventory, vector/keyword retrieval, research history, and audit events for the test workspace.
- [ ] Test invitation, acceptance, role changes, and removal using disposable accounts only.
- [ ] Test OpenAI and Ollama separately after configuring credentials/endpoints.
- [ ] Review API and worker logs, Supabase advisors, backup/restore plan, rate limits, and alerting.

The repository's CI tests do not substitute for these live checks. Do not mark the service production-verified until the checklist has been exercised. Avoid using real user documents or accounts for initial tests.

## Cost and operational notes

Render's two `starter` services are paid resources. Confirm current pricing and estimated monthly cost in the Render dashboard before applying the Blueprint. Supabase usage, model API usage, SMTP, and any hosted Ollama compute/networking can add separate costs. The worker continuously polls the durable queue; keep it on a persistent worker service rather than a request-limited serverless function.

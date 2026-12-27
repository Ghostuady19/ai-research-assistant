# SaaS foundation: authentication and tenant isolation

## Current milestone

- Supabase Auth email/password sign-in is available in the browser dashboard.
- The API validates bearer access tokens against the Supabase Auth user endpoint. It does not decode unverified JWT claims or trust browser-supplied user IDs.
- The verified Supabase user UUID is used as the tenant key for ingestion, deduplication, lexical retrieval, semantic retrieval, research workflows and document listing.
- Existing local records are migrated with a `local` owner and remain available only in local development mode.
- Production startup fails closed unless both `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` are configured.
- Supabase publishable keys are designed for public clients; no service-role key is used in the browser.

## Configure Supabase

1. Restore/activate the existing Supabase project in its dashboard.
2. Copy its Project URL and publishable key from the Connect/API Keys panel.
3. Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in the deployment environment.
4. Enable email/password sign-in and configure allowed redirect URLs if you add OAuth later.
5. Set `APP_ENV=production`.

## Security boundaries and remaining work

This milestone provides per-user data isolation in the current SQLite backend. SQLite is local and not a durable shared database on serverless infrastructure. Do not deploy this version as a public multi-instance SaaS until the persistence migration is complete.

Next implementation tasks:
- Move documents, chunks, workspaces and membership into managed Postgres.
- Enable RLS on every exposed table and add ownership/membership policies.
- Use Postgres/pgvector for durable semantic retrieval and a transactional ingestion pipeline.
- Add workspace invitations, roles, audit events and quotas.
- Add rate limiting, request size limits at the edge, observability, backup/restore and deployment checks.

The app does not use user-editable JWT metadata for authorization. Authorization identity comes from the Auth server's validated user response.

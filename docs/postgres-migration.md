# Postgres and pgvector storage

AI Research Assistant supports two storage modes:

- `DATABASE_BACKEND=sqlite` (default): local-first development and tests.
- `DATABASE_BACKEND=supabase`: tenant-scoped Supabase Postgres through PostgREST using the caller's verified Supabase access token.

## Dedicated project and migrations

The hosted database is the dedicated AI Research Assistant Supabase project. The unrelated project in the same organization is not used by this application.

The migration sequence creates the seven research tables, indexes and RLS policies; adds supporting foreign-key indexes; installs dimension-specific vector search functions; configures private Storage and durable worker leases; and adds the collaboration invitation table. All seven research tables and the invitation table have RLS enabled. The invitation table has no grants for `anon` or `authenticated`; it is accessed only by the trusted server using its private service-role credential.

## Collaboration model

- Owners can invite members or admins, change a member's role, remove members, and revoke pending invitations.
- Admins can view members and pending invitations and invite members.
- Members cannot administer workspace membership.
- The workspace owner cannot demote or remove themselves.
- Invitations are stored with normalized email, workspace, role, status and expiry (one hour by default, matching Supabase Auth's default email-link lifetime). Expired pending invitations are retired before a replacement is created. Acceptance requires a verified Supabase Auth email that exactly matches the invitation.
- The normal research data API continues to use the caller's JWT and RLS. Only collaboration administration and the background worker use a server secret key, inside trusted server processes. Prefer the modern `SUPABASE_SECRET_KEY` (`sb_secret_...`); the legacy `SUPABASE_SERVICE_ROLE_KEY` JWT remains supported for existing environments.

## Configure Supabase mode

Set these in the private server environment (never commit credentials):

```dotenv
APP_ENV=production
DATABASE_BACKEND=supabase
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
SUPABASE_SECRET_KEY=sb_secret_...\n# Legacy fallback only: SUPABASE_SERVICE_ROLE_KEY=eyJ...
PUBLIC_APP_URL=https://your-application.example.com
```

Add a matching wildcard such as `https://your-application.example.com/**` to Supabase Auth's allowed redirect URLs. The Auth invitation link redirects to the application with an invitation ID; the signed-in recipient must use the same verified email address to accept. Do not place either server key in browser code, public environment variables, or source control.

To use local storage, keep `DATABASE_BACKEND=sqlite`; no Supabase credentials are needed for development mode.

## Live tenant-isolation test

The normal CI suite uses mocked repository responses and does not prove live RLS isolation. The opt-in integration suite creates a uniquely named workspace using test user A, checks that user B cannot read it or insert a document into it, verifies user A can still read it, and deletes only the fixture workspace.

Use a disposable Supabase test project and two pre-created, confirmed test accounts. Set the following variables in a local shell (do not commit them):

```powershell
$env:SUPABASE_URL = "https://YOUR_TEST_PROJECT.supabase.co"
$env:SUPABASE_PUBLISHABLE_KEY = "sb_publishable_..."
$env:SUPABASE_TEST_USER_A_ID = "..."
$env:SUPABASE_TEST_USER_A_TOKEN = "..."
$env:SUPABASE_TEST_USER_B_ID = "..."
$env:SUPABASE_TEST_USER_B_TOKEN = "..."
pytest -q -m integration tests/integration/test_supabase_workspace_rls.py
```

The live tests are skipped when credentials are absent. Do not use real user accounts or production data for this test.

## Embedding dimensions

OpenAI `text-embedding-3-small` defaults to 1536 dimensions; Ollama `nomic-embed-text` commonly returns 768. The schema has separate nullable vector columns and HNSW cosine indexes for those dimensions. The repository selects the matching column and dimension-specific SQL function.

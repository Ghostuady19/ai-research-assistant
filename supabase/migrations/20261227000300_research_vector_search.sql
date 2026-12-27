-- Authenticated, tenant-scoped pgvector retrieval through PostgREST.
-- SECURITY INVOKER keeps the caller's RLS policies in force.
create or replace function public.search_research_chunks_1536(
    p_workspace_id uuid,
    p_query_embedding extensions.vector(1536),
    p_match_count integer default 20
)
returns table (
    document_id uuid,
    filename text,
    chunk_index integer,
    content text,
    similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
    select d.id, d.filename, c.chunk_index, c.content,
           1 - (c.embedding_1536 <=> p_query_embedding) as similarity
    from public.research_document_chunks c
    join public.research_documents d
      on d.id = c.document_id and d.workspace_id = c.workspace_id
    where c.workspace_id = p_workspace_id
      and c.embedding_1536 is not null
    order by c.embedding_1536 <=> p_query_embedding
    limit least(greatest(p_match_count, 1), 100);
$$;

create or replace function public.search_research_chunks_768(
    p_workspace_id uuid,
    p_query_embedding extensions.vector(768),
    p_match_count integer default 20
)
returns table (
    document_id uuid,
    filename text,
    chunk_index integer,
    content text,
    similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
    select d.id, d.filename, c.chunk_index, c.content,
           1 - (c.embedding_768 <=> p_query_embedding) as similarity
    from public.research_document_chunks c
    join public.research_documents d
      on d.id = c.document_id and d.workspace_id = c.workspace_id
    where c.workspace_id = p_workspace_id
      and c.embedding_768 is not null
    order by c.embedding_768 <=> p_query_embedding
    limit least(greatest(p_match_count, 1), 100);
$$;

revoke all on function public.search_research_chunks_1536(uuid, extensions.vector, integer) from public, anon;
revoke all on function public.search_research_chunks_768(uuid, extensions.vector, integer) from public, anon;
grant execute on function public.search_research_chunks_1536(uuid, extensions.vector, integer) to authenticated;
grant execute on function public.search_research_chunks_768(uuid, extensions.vector, integer) to authenticated;

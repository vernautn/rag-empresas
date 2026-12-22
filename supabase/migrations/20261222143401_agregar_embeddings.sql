-- Embeddings de gemini-embedding-2 con 768 dimensiones.
-- Cambiar de modelo obliga a volver a generar los embeddings de todos los documentos.
alter table public.document_chunks
  add column embedding extensions.vector(768) not null;

-- Búsqueda exacta dentro de una empresa: usa el índice por company_id y no pierde resultados.
-- Si una empresa llega a tener muchos fragmentos, evaluar un índice HNSW.
create function public.match_document_chunks(
  p_company_id uuid,
  p_query_embedding extensions.vector(768),
  p_match_count integer
)
returns table (
  document_id uuid,
  filename text,
  page_number integer,
  content text,
  similarity double precision
)
language sql
stable
security invoker
set search_path = ''
as $$
  select
    c.document_id,
    d.filename,
    c.page_number,
    c.content,
    1 - (c.embedding operator(extensions.<=>) p_query_embedding)
  from public.document_chunks c
  join public.documents d on d.id = c.document_id and d.company_id = c.company_id
  where c.company_id = p_company_id and d.status = 'ready'
  order by c.embedding operator(extensions.<=>) p_query_embedding
  limit least(greatest(p_match_count, 1), 50);
$$;
revoke all on function public.match_document_chunks(uuid, extensions.vector, integer)
  from public, anon, authenticated;
grant execute on function public.match_document_chunks(uuid, extensions.vector, integer)
  to service_role;

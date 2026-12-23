-- Archivos armados por la IA. Se guarda el contenido, y el Word o Excel se genera al descargarlo.
create table public.exchange_files (
  exchange_id bigint primary key
    references public.conversation_exchanges (id) on delete cascade,
  name text not null,
  content jsonb not null,
  created_at timestamptz not null default now()
);

-- Sin políticas: solo accede el backend.
alter table public.exchange_files enable row level security;
revoke all on public.exchange_files from anon, authenticated;
grant select, insert, update, delete on public.exchange_files to service_role;

-- Documentos de la empresa, del más al menos relacionado con el pedido, con su extensión.
-- Sirve para elegir cuáles leer completos al armar un archivo.
create function public.rank_documents(
  p_company_id uuid,
  p_query_embedding extensions.vector(768)
)
returns table (
  document_id uuid,
  filename text,
  char_count bigint
)
language sql
stable
security invoker
set search_path = ''
as $$
  select c.document_id, d.filename, sum(length(c.content))
  from public.document_chunks c
  join public.documents d on d.id = c.document_id and d.company_id = c.company_id
  where c.company_id = p_company_id and d.status = 'ready'
  group by c.document_id, d.filename
  order by min(c.embedding operator(extensions.<=>) p_query_embedding), c.document_id;
$$;
revoke all on function public.rank_documents(uuid, extensions.vector)
  from public, anon, authenticated;
grant execute on function public.rank_documents(uuid, extensions.vector) to service_role;

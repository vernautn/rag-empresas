-- Chats guardados. Cada uno es privado de quien lo escribió, incluso dentro de la empresa.
create table public.conversations (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  title text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index conversations_owner_idx
  on public.conversations (company_id, user_id, updated_at desc);
create index conversations_user_id_idx on public.conversations (user_id);

create table public.conversation_exchanges (
  id bigint generated always as identity primary key,
  conversation_id uuid not null references public.conversations (id) on delete cascade,
  question text not null,
  answer text not null,
  created_at timestamptz not null default now()
);
create index conversation_exchanges_conversation_idx
  on public.conversation_exchanges (conversation_id, id);

-- Apunta al fragmento en vez de copiarlo: al borrar un documento, su texto no queda en los chats.
create table public.exchange_sources (
  exchange_id bigint not null references public.conversation_exchanges (id) on delete cascade,
  position smallint not null,
  chunk_id bigint not null references public.document_chunks (id) on delete cascade,
  primary key (exchange_id, position)
);
create index exchange_sources_chunk_id_idx on public.exchange_sources (chunk_id);

-- Sin políticas: solo accede el backend.
alter table public.conversations enable row level security;
alter table public.conversation_exchanges enable row level security;
alter table public.exchange_sources enable row level security;
revoke all on public.conversations, public.conversation_exchanges, public.exchange_sources
  from anon, authenticated;
grant select, insert, update, delete
  on public.conversations, public.conversation_exchanges, public.exchange_sources
  to service_role;

-- Guarda pregunta, respuesta y fuentes en una sola transacción.
-- Sin p_conversation_id empieza un chat. Si el chat ya no existe, no devuelve nada.
create function public.save_exchange(
  p_company_id uuid,
  p_user_id uuid,
  p_conversation_id uuid,
  p_question text,
  p_answer text,
  p_chunk_ids bigint[]
)
returns table (conversation_id uuid, exchange_id bigint)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_conversation_id uuid;
  v_exchange_id bigint;
begin
  if p_conversation_id is null then
    insert into public.conversations (company_id, user_id, title)
    values (p_company_id, p_user_id, left(p_question, 200))
    returning id into v_conversation_id;
  else
    update public.conversations c set updated_at = now()
    where c.id = p_conversation_id
      and c.company_id = p_company_id
      and c.user_id = p_user_id
    returning c.id into v_conversation_id;
    if v_conversation_id is null then
      return;
    end if;
  end if;

  insert into public.conversation_exchanges (conversation_id, question, answer)
  values (v_conversation_id, p_question, p_answer)
  returning id into v_exchange_id;

  -- Un documento pudo borrarse mientras se generaba la respuesta.
  insert into public.exchange_sources (exchange_id, position, chunk_id)
  select v_exchange_id, s.position, s.chunk_id
  from unnest(p_chunk_ids) with ordinality as s (chunk_id, position)
  join public.document_chunks c on c.id = s.chunk_id and c.company_id = p_company_id;

  return query select v_conversation_id, v_exchange_id;
end;
$$;
revoke all on function public.save_exchange(uuid, uuid, uuid, text, text, bigint[])
  from public, anon, authenticated;
grant execute on function public.save_exchange(uuid, uuid, uuid, text, text, bigint[])
  to service_role;

-- Se vuelve a crear para que también devuelva el identificador del fragmento.
drop function public.match_document_chunks(uuid, extensions.vector, integer);
create function public.match_document_chunks(
  p_company_id uuid,
  p_query_embedding extensions.vector(768),
  p_match_count integer
)
returns table (
  chunk_id bigint,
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
    c.id,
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

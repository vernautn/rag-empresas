-- Carpetas de documentos. Las restringidas solo las ven los administradores y las personas elegidas.
-- Los documentos sin carpeta los ve toda la empresa.
create table public.folders (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies (id) on delete cascade,
  name text not null check (length(trim(name)) between 1 and 80),
  restricted boolean not null default false,
  created_at timestamptz not null default now(),
  unique (id, company_id)
);
create unique index folders_company_name_idx on public.folders (company_id, lower(name));

-- Quien deja la empresa pierde también sus permisos.
create table public.folder_members (
  folder_id uuid not null,
  company_id uuid not null,
  user_id uuid not null,
  primary key (folder_id, user_id),
  foreign key (folder_id, company_id)
    references public.folders (id, company_id) on delete cascade,
  foreign key (company_id, user_id)
    references public.company_members (company_id, user_id) on delete cascade
);
create index folder_members_folder_company_idx on public.folder_members (folder_id, company_id);
create index folder_members_company_user_idx on public.folder_members (company_id, user_id);

-- Sin "on delete": no se puede borrar una carpeta con documentos, porque quedarían a la vista de todos.
alter table public.documents
  add column folder_id uuid,
  add constraint documents_folder_fkey
    foreign key (folder_id, company_id) references public.folders (id, company_id);
create index documents_folder_company_idx on public.documents (folder_id, company_id);

-- Sin políticas: solo accede el backend.
alter table public.folders enable row level security;
alter table public.folder_members enable row level security;
revoke all on public.folders, public.folder_members from anon, authenticated;
grant select, insert, update, delete on public.folders, public.folder_members to service_role;

-- Única definición de quién ve cada carpeta. A los administradores les dice también quién más la ve.
create function public.visible_folders(p_company_id uuid, p_user_id uuid)
returns table (id uuid, name text, restricted boolean, user_ids uuid[])
language sql
stable
security invoker
set search_path = ''
as $$
  select
    f.id,
    f.name,
    f.restricted,
    case when m.role = 'admin' then
      array(select fm.user_id from public.folder_members fm where fm.folder_id = f.id)
    else '{}' end
  from public.folders f
  join public.company_members m on m.company_id = f.company_id and m.user_id = p_user_id
  where f.company_id = p_company_id
    and (
      not f.restricted
      or m.role = 'admin'
      or exists (
        select 1 from public.folder_members fm
        where fm.folder_id = f.id and fm.user_id = p_user_id
      )
    )
  order by lower(f.name);
$$;
revoke all on function public.visible_folders(uuid, uuid) from public, anon, authenticated;
grant execute on function public.visible_folders(uuid, uuid) to service_role;

-- Como match_document_chunks, pero solo con lo que esa persona puede ver.
-- Con p_document_ids, busca solo en esos documentos.
create function public.search_chunks(
  p_company_id uuid,
  p_user_id uuid,
  p_query_embedding extensions.vector(768),
  p_match_count integer,
  p_document_ids uuid[]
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
  where c.company_id = p_company_id
    and d.status = 'ready'
    and (
      d.folder_id is null
      or d.folder_id in (select f.id from public.visible_folders(p_company_id, p_user_id) f)
    )
    and (p_document_ids is null or d.id = any (p_document_ids))
  order by c.embedding operator(extensions.<=>) p_query_embedding
  limit least(greatest(p_match_count, 1), 50);
$$;
revoke all on function public.search_chunks(uuid, uuid, extensions.vector, integer, uuid[])
  from public, anon, authenticated;
grant execute on function public.search_chunks(uuid, uuid, extensions.vector, integer, uuid[])
  to service_role;

-- Como rank_documents, con los mismos filtros que search_chunks.
create function public.rank_visible_documents(
  p_company_id uuid,
  p_user_id uuid,
  p_query_embedding extensions.vector(768),
  p_document_ids uuid[]
)
returns table (document_id uuid, filename text, char_count bigint)
language sql
stable
security invoker
set search_path = ''
as $$
  select c.document_id, d.filename, sum(length(c.content))
  from public.document_chunks c
  join public.documents d on d.id = c.document_id and d.company_id = c.company_id
  where c.company_id = p_company_id
    and d.status = 'ready'
    and (
      d.folder_id is null
      or d.folder_id in (select f.id from public.visible_folders(p_company_id, p_user_id) f)
    )
    and (p_document_ids is null or d.id = any (p_document_ids))
  group by c.document_id, d.filename
  order by min(c.embedding operator(extensions.<=>) p_query_embedding), c.document_id;
$$;
revoke all on function public.rank_visible_documents(uuid, uuid, extensions.vector, uuid[])
  from public, anon, authenticated;
grant execute on function public.rank_visible_documents(uuid, uuid, extensions.vector, uuid[])
  to service_role;

-- Documentos elegidos para el chat. Null: todos los que la persona puede ver.
alter table public.conversations add column document_ids uuid[];

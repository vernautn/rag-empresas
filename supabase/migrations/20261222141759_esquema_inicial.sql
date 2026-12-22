-- Esquema inicial multiempresa.
-- Los usuarios solo leen datos de sus empresas; las escrituras las hace el backend (service_role).
-- La columna de embeddings se agrega al elegir el modelo, que define su dimensión.

create extension if not exists vector with schema extensions;

create schema if not exists private;
revoke all on schema private from public;
grant usage on schema private to authenticated, service_role;

create table public.companies (
  id uuid primary key default gen_random_uuid(),
  name text not null check (length(trim(name)) > 0),
  created_at timestamptz not null default now()
);

create table public.company_members (
  company_id uuid not null references public.companies (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  role text not null default 'member' check (role in ('admin', 'member')),
  created_at timestamptz not null default now(),
  primary key (company_id, user_id)
);
create index company_members_user_id_idx on public.company_members (user_id);

create table public.documents (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies (id) on delete cascade,
  uploaded_by uuid references auth.users (id) on delete set null,
  filename text not null,
  mime_type text not null,
  size_bytes bigint not null check (size_bytes >= 0),
  storage_path text not null unique,
  status text not null default 'pending'
    check (status in ('pending', 'processing', 'ready', 'failed')),
  error_message text,
  created_at timestamptz not null default now(),
  unique (id, company_id)
);
create index documents_company_created_idx on public.documents (company_id, created_at desc);
create index documents_uploaded_by_idx on public.documents (uploaded_by);

create table public.document_chunks (
  id bigint generated always as identity primary key,
  document_id uuid not null,
  company_id uuid not null,
  chunk_index integer not null check (chunk_index >= 0),
  page_number integer check (page_number > 0),
  content text not null,
  created_at timestamptz not null default now(),
  unique (document_id, chunk_index),
  -- Garantiza que un fragmento pertenezca a la misma empresa que su documento.
  foreign key (document_id, company_id)
    references public.documents (id, company_id) on delete cascade
);
create index document_chunks_document_company_idx
  on public.document_chunks (document_id, company_id);
create index document_chunks_company_idx on public.document_chunks (company_id);

-- SECURITY DEFINER evita la recursión de RLS al consultar company_members.
create function private.my_company_ids()
returns setof uuid
language sql
stable
security definer
set search_path = ''
as $$
  select company_id from public.company_members where user_id = (select auth.uid());
$$;
revoke all on function private.my_company_ids() from public;
grant execute on function private.my_company_ids() to authenticated;

alter table public.companies enable row level security;
alter table public.company_members enable row level security;
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;

revoke all on public.companies, public.company_members, public.documents, public.document_chunks
  from anon, authenticated;
grant select on public.companies, public.company_members, public.documents, public.document_chunks
  to authenticated;
grant select, insert, update, delete
  on public.companies, public.company_members, public.documents, public.document_chunks
  to service_role;

create policy "Miembros leen su empresa" on public.companies
  for select to authenticated
  using (id in (select private.my_company_ids()));
create policy "Miembros leen los miembros de su empresa" on public.company_members
  for select to authenticated
  using (company_id in (select private.my_company_ids()));
create policy "Miembros leen los documentos de su empresa" on public.documents
  for select to authenticated
  using (company_id in (select private.my_company_ids()));
create policy "Miembros leen los fragmentos de su empresa" on public.document_chunks
  for select to authenticated
  using (company_id in (select private.my_company_ids()));

-- Bucket privado sin políticas: solo el backend accede a los archivos.
insert into storage.buckets (id, name, public)
values ('documents', 'documents', false);

-- Resumir un documento entero y comparar dos.

-- Las imágenes que tiene y no se leyeron. Nulo: se subió antes de que se contaran.
alter table public.documents
  add column unread_images integer check (unread_images >= 0);
grant update (unread_images) on public.documents to service_role;

-- Límite nuevo, aparte de las preguntas: leer un documento entero cuesta mucho más.
alter table public.plans
  add column monthly_readings integer not null default 30 check (monthly_readings >= 0);
alter table public.plans alter column monthly_readings drop default;
alter table public.company_usage drop constraint company_usage_kind_check;
alter table public.company_usage
  add constraint company_usage_kind_check
  check (kind in ('questions', 'files', 'documents', 'readings'));

create or replace function public.get_usage(p_company_id uuid)
returns table (plan text, kind text, used integer, quota integer, renews_on date)
language sql
stable
security invoker
set search_path = ''
as $$
  select
    p.name,
    k.kind,
    coalesce(u.used, 0),
    k.quota,
    (private.current_month() + interval '1 month')::date
  from public.companies c
  join public.plans p on p.id = c.plan_id
  cross join lateral (
    values
      ('questions', p.monthly_questions),
      ('files', p.monthly_files),
      ('documents', p.monthly_documents),
      ('readings', p.monthly_readings)
  ) as k (kind, quota)
  left join public.company_usage u
    on u.company_id = c.id and u.month = private.current_month() and u.kind = k.kind
  where c.id = p_company_id;
$$;

-- Ahora puede descontar más de uno de una sola vez: una comparación lee dos documentos. O entran
-- todos, o ninguno. Sigue siendo una sola instrucción, así que dos pedidos a la vez no se pasan.
drop function public.use_quota(uuid, text);
create function public.use_quota(p_company_id uuid, p_kind text, p_amount integer default 1)
returns table (allowed boolean, quota integer, remaining integer, renews_on date)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_quota integer;
  v_used integer;
  v_renews_on date;
begin
  if p_amount < 1 then
    raise exception 'La cantidad tiene que ser al menos 1';
  end if;
  select g.quota, g.used, g.renews_on into strict v_quota, v_used, v_renews_on
  from public.get_usage(p_company_id) g
  where g.kind = p_kind;

  insert into public.company_usage as u (company_id, month, kind, used)
  select p_company_id, private.current_month(), p_kind, p_amount
  where v_quota >= p_amount
  on conflict (company_id, month, kind) do update
    set used = u.used + p_amount
    where u.used + p_amount <= v_quota;
  -- Lo que quedaba antes de este pedido.
  return query select found, v_quota, greatest(v_quota - v_used, 0), v_renews_on;
end;
$$;
revoke all on function public.use_quota(uuid, text, integer) from public, anon, authenticated;
grant execute on function public.use_quota(uuid, text, integer) to service_role;

drop function public.refund_quota(uuid, text);
create function public.refund_quota(p_company_id uuid, p_kind text, p_amount integer default 1)
returns void
language sql
security invoker
set search_path = ''
as $$
  update public.company_usage
  set used = greatest(used - p_amount, 0)
  where company_id = p_company_id
    and month = private.current_month()
    and kind = p_kind
    and p_amount > 0;
$$;
revoke all on function public.refund_quota(uuid, text, integer) from public, anon, authenticated;
grant execute on function public.refund_quota(uuid, text, integer) to service_role;

-- Todo el texto de un documento, o el de esas páginas. Nada si no existe o esa persona no lo ve.
-- Va en una sola consulta: si justo lo reemplazan, no se mezclan las dos versiones. Si pasa del
-- máximo, dice cuánto tiene y no trae el texto.
create function public.read_whole_document(
  p_company_id uuid,
  p_user_id uuid,
  p_document_id uuid,
  p_first_page integer,
  p_last_page integer,
  p_max_chars integer
)
returns table (
  document_id uuid,
  filename text,
  created_at timestamptz,
  unread_images integer,
  page_count integer,
  char_count bigint,
  chunk_count bigint,
  chunks jsonb
)
language sql
stable
security invoker
set search_path = ''
as $$
  with document as (
    select d.*
    from public.documents d
    where d.company_id = p_company_id
      and d.id = p_document_id
      and d.status = 'ready'
      and (
        d.folder_id is null
        or d.folder_id in (select f.id from public.visible_folders(p_company_id, p_user_id) f)
      )
  ),
  chunk as (
    select
      c.id, c.chunk_index, c.page_number, c.content,
      p_first_page is null or coalesce(c.page_number between p_first_page and p_last_page, false)
        as asked
    from public.document_chunks c
    join document d on d.id = c.document_id
  ),
  measured as (
    select
      max(c.page_number) as page_count,
      coalesce(sum(length(c.content)) filter (where c.asked), 0) as char_count,
      count(*) filter (where c.asked) as chunk_count
    from chunk c
  )
  select
    d.id, d.filename, d.created_at, d.unread_images, m.page_count, m.char_count, m.chunk_count,
    case when m.char_count <= p_max_chars then (
      select jsonb_agg(
        jsonb_build_object(
          'id', c.id, 'document_id', d.id, 'page_number', c.page_number, 'content', c.content
        )
        order by c.chunk_index
      )
      from chunk c
      where c.asked
    ) end
  from document d
  cross join measured m;
$$;
revoke all on function public.read_whole_document(uuid, uuid, uuid, integer, integer, integer)
  from public, anon, authenticated;
grant execute on function public.read_whole_document(uuid, uuid, uuid, integer, integer, integer)
  to service_role;

-- Cuántos tokens usó la IA en cada cosa, para ajustar los límites con números reales. Sin quién fue
-- ni qué preguntó.
create table public.ai_usage (
  id bigint generated always as identity primary key,
  company_id uuid not null references public.companies (id) on delete cascade,
  happened_at timestamptz not null default now(),
  operation text not null
    check (operation in ('question', 'file', 'summary', 'comparison', 'document')),
  input_tokens integer not null check (input_tokens >= 0),
  output_tokens integer not null check (output_tokens >= 0)
);
create index ai_usage_company_idx on public.ai_usage (company_id, happened_at);
-- Sin políticas: solo accede el backend.
alter table public.ai_usage enable row level security;
revoke all on public.ai_usage from anon, authenticated;
grant select, insert on public.ai_usage to service_role;

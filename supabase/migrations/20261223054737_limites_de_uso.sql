-- Cuánto puede usar cada empresa por mes. Para cambiar un límite, se edita la fila del plan;
-- para pasar una empresa a otro plan, se cambia su plan_id.
create table public.plans (
  id text primary key,
  name text not null,
  monthly_questions integer not null check (monthly_questions >= 0),
  monthly_files integer not null check (monthly_files >= 0),
  monthly_documents integer not null check (monthly_documents >= 0)
);
insert into public.plans (id, name, monthly_questions, monthly_files, monthly_documents)
values ('inicial', 'Inicial', 500, 50, 200);

alter table public.companies
  add column plan_id text not null default 'inicial' references public.plans (id);
create index companies_plan_id_idx on public.companies (plan_id);

create table public.company_usage (
  company_id uuid not null references public.companies (id) on delete cascade,
  month date not null,
  kind text not null check (kind in ('questions', 'files', 'documents')),
  used integer not null default 0 check (used >= 0),
  primary key (company_id, month, kind)
);

-- Sin políticas: solo accede el backend.
alter table public.plans enable row level security;
alter table public.company_usage enable row level security;
revoke all on public.plans, public.company_usage from anon, authenticated;
grant select, insert, update, delete on public.plans, public.company_usage to service_role;

-- El mes empieza a la medianoche de Argentina, no a la de UTC.
create function private.current_month()
returns date
language sql
stable
set search_path = ''
as $$
  select date_trunc('month', now() at time zone 'America/Argentina/Buenos_Aires')::date;
$$;
revoke all on function private.current_month() from public;
grant execute on function private.current_month() to service_role;

create function public.get_usage(p_company_id uuid)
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
      ('documents', p.monthly_documents)
  ) as k (kind, quota)
  left join public.company_usage u
    on u.company_id = c.id and u.month = private.current_month() and u.kind = k.kind
  where c.id = p_company_id;
$$;
revoke all on function public.get_usage(uuid) from public, anon, authenticated;
grant execute on function public.get_usage(uuid) to service_role;

-- Suma uno al uso del mes, salvo que ya se haya llegado al límite.
-- Es una sola instrucción, así que dos pedidos a la vez no se pueden pasar.
create function public.use_quota(p_company_id uuid, p_kind text)
returns table (allowed boolean, quota integer, renews_on date)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_quota integer;
  v_renews_on date;
begin
  select g.quota, g.renews_on into strict v_quota, v_renews_on
  from public.get_usage(p_company_id) g
  where g.kind = p_kind;

  insert into public.company_usage as u (company_id, month, kind, used)
  select p_company_id, private.current_month(), p_kind, 1
  where v_quota > 0
  on conflict (company_id, month, kind) do update
    set used = u.used + 1
    where u.used < v_quota;
  return query select found, v_quota, v_renews_on;
end;
$$;
revoke all on function public.use_quota(uuid, text) from public, anon, authenticated;
grant execute on function public.use_quota(uuid, text) to service_role;

-- Devuelve lo que se descontó por algo que al final falló.
create function public.refund_quota(p_company_id uuid, p_kind text)
returns void
language sql
security invoker
set search_path = ''
as $$
  update public.company_usage
  set used = used - 1
  where company_id = p_company_id
    and month = private.current_month()
    and kind = p_kind
    and used > 0;
$$;
revoke all on function public.refund_quota(uuid, text) from public, anon, authenticated;
grant execute on function public.refund_quota(uuid, text) to service_role;

-- La demo pública: una empresa inventada que cualquiera puede mirar y preguntar, sin crear una
-- cuenta. Cada visitante entra con un usuario anónimo del login, así que tiene sus propios chats.
-- Que no pueda cambiar nada lo controla la API: ver `get_membership`.

alter table public.companies add column is_demo boolean not null default false;
create unique index companies_one_demo_idx on public.companies (is_demo) where is_demo;

insert into public.plans
  (id, name, monthly_questions, monthly_files, monthly_documents, monthly_readings)
values ('demo', 'Demo', 2000, 300, 100, 300);

-- La usa backend/scripts/demo.py. Si ya hay una, devuelve esa.
create function public.create_demo(p_name text, p_admin_id uuid)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
begin
  insert into public.companies (name, created_by, plan_id, is_demo)
  values (p_name, p_admin_id, 'demo', true)
  on conflict (is_demo) where is_demo do nothing
  returning id into v_id;
  if v_id is null then
    select c.id into v_id from public.companies c where c.is_demo;
    return v_id;
  end if;
  insert into public.company_members (company_id, user_id, role)
  values (v_id, p_admin_id, 'admin');
  perform private.record_activity(v_id, p_admin_id, 'company_created');
  return v_id;
end;
$$;
revoke all on function public.create_demo(text, uuid) from public, anon, authenticated;
grant execute on function public.create_demo(text, uuid) to service_role;

-- Suma a un visitante, y solo a la demo. No queda en el registro de actividad. Dice si hay demo.
create function public.join_demo(p_user_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
begin
  select c.id into v_id from public.companies c where c.is_demo;
  insert into public.company_members (company_id, user_id)
  select v_id, u.id from auth.users u
  where u.id = p_user_id and u.is_anonymous and v_id is not null
  on conflict do nothing;
  return v_id is not null;
end;
$$;
revoke all on function public.join_demo(uuid) from public, anon, authenticated;
grant execute on function public.join_demo(uuid) to service_role;

-- Borra los visitantes de hace más de una semana, con sus chats. Dice cuántos.
create function public.forget_visitors()
returns bigint
language sql
security definer
set search_path = ''
as $$
  with gone as (
    delete from auth.users u
    where u.is_anonymous and u.created_at < now() - interval '7 days'
    returning 1
  )
  select count(*) from gone;
$$;
revoke all on function public.forget_visitors() from public, anon, authenticated;
grant execute on function public.forget_visitors() to service_role;

-- Cambió: los visitantes de la demo no figuran, porque no son personas de la empresa.
create or replace function public.list_company_people(p_company_id uuid)
returns table (user_id uuid, email text, role text)
language sql
stable
security definer
set search_path = ''
as $$
  select m.user_id, u.email::text, m.role
  from public.company_members m
  join auth.users u on u.id = m.user_id
  where m.company_id = p_company_id
    and not u.is_anonymous
  order by m.created_at;
$$;

-- Invitaciones por correo: solo las acepta quien ingresa con ese correo ya confirmado.
create table public.company_invitations (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies (id) on delete cascade,
  email text not null check (email = lower(email)),
  invited_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  unique (company_id, email)
);
create index company_invitations_email_idx on public.company_invitations (email);
create index company_invitations_invited_by_idx on public.company_invitations (invited_by);

-- Sin políticas: solo accede el backend.
alter table public.company_invitations enable row level security;
revoke all on public.company_invitations from anon, authenticated;
grant select, insert, update, delete on public.company_invitations to service_role;

-- SECURITY DEFINER porque los correos están en auth.users.
create function public.list_company_people(p_company_id uuid)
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
  order by m.created_at;
$$;
revoke all on function public.list_company_people(uuid) from public, anon, authenticated;
grant execute on function public.list_company_people(uuid) to service_role;

-- Consume la invitación y suma al miembro en una sola transacción.
create function public.accept_company_invitation(
  p_invitation_id uuid,
  p_user_id uuid,
  p_email text
)
returns table (id uuid, name text)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_company_id uuid;
begin
  delete from public.company_invitations i
  where i.id = p_invitation_id and i.email = p_email
  returning i.company_id into v_company_id;
  if v_company_id is null then
    return;
  end if;

  insert into public.company_members (company_id, user_id)
  values (v_company_id, p_user_id)
  on conflict do nothing;
  return query select c.id, c.name from public.companies c where c.id = v_company_id;
end;
$$;
revoke all on function public.accept_company_invitation(uuid, uuid, text)
  from public, anon, authenticated;
grant execute on function public.accept_company_invitation(uuid, uuid, text) to service_role;

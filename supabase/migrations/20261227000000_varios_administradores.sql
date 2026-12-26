-- Varios administradores: se puede dar y sacar el rol, pero una empresa nunca se queda sin ninguno.

-- La regla se comprueba al cerrar cada transacción, venga el cambio de donde venga: la app, el panel
-- de Supabase o borrar una cuenta.
create function private.require_an_admin()
returns trigger
language plpgsql
security definer -- Una cuenta la borra el servicio de login, que no puede leer estas tablas.
set search_path = ''
as $$
begin
  -- De a un cambio por empresa: si no, dos que se sacan el rol uno al otro a la vez verían, cada
  -- uno, que el otro todavía lo tiene. Si se borró la empresa entera, no hay nada que cuidar.
  perform 1 from public.companies c where c.id = old.company_id for no key update;
  if found and not exists (
    select 1 from public.company_members m
    where m.company_id = old.company_id and m.role = 'admin'
  ) then
    raise exception 'La empresa % se quedaría sin administrador', old.company_id
      using errcode = 'restrict_violation';
  end if;
  return null;
end;
$$;
revoke all on function private.require_an_admin() from public, anon, authenticated, service_role;

create constraint trigger company_keeps_an_admin
after update or delete on public.company_members
deferrable initially deferred
for each row
when (old.role = 'admin')
execute function private.require_an_admin();

-- Quién creó cada empresa: el tope por persona es de las creadas, no de las que administra. Las que
-- ya estaban, de su primer administrador.
alter table public.companies
  add column created_by uuid references auth.users (id) on delete set null;
update public.companies c
set created_by = (
  select m.user_id from public.company_members m
  where m.company_id = c.id and m.role = 'admin'
  order by m.created_at, m.user_id
  limit 1
);
create index companies_created_by_idx on public.companies (created_by);

create or replace function public.create_company(p_name text, p_user_id uuid)
returns table (id uuid, name text)
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
begin
  -- De a una por persona: si no, varios pedidos a la vez pasarían el tope.
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));
  if (select count(*) from public.companies c where c.created_by = p_user_id) >= 5 then
    return;
  end if;

  insert into public.companies (name, created_by) values (p_name, p_user_id)
  returning companies.id into v_id;
  insert into public.company_members (company_id, user_id, role)
  values (v_id, p_user_id, 'admin');
  perform private.record_activity(v_id, p_user_id, 'company_created');
  return query select v_id, p_name;
end;
$$;

-- Ahora dice también qué rol tiene: si ya era parte, puede ser administrador.
drop function public.accept_company_invitation(uuid, uuid, text);
create function public.accept_company_invitation(
  p_invitation_id uuid,
  p_user_id uuid,
  p_email text
)
returns table (id uuid, name text, is_admin boolean)
language plpgsql
security definer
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
  if found then -- Si ya era parte, no entró.
    perform private.record_activity(v_company_id, p_user_id, 'member_joined');
  end if;
  return query
    select c.id, c.name, m.role = 'admin'
    from public.companies c
    join public.company_members m on m.company_id = c.id and m.user_id = p_user_id
    where c.id = v_company_id;
end;
$$;

-- A un administrador no hace falta asignarle carpetas. Pero si ya tenía alguna de antes, la conserva
-- por si le sacan el rol: no se muestra entre los elegidos, y guardar la carpeta no se la saca.
create or replace function public.visible_folders(p_company_id uuid, p_user_id uuid)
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
      array(
        select fm.user_id
        from public.folder_members fm
        join public.company_members chosen
          on chosen.company_id = fm.company_id and chosen.user_id = fm.user_id
        where fm.folder_id = f.id and chosen.role = 'member'
      )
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

create or replace function public.save_folder(
  p_company_id uuid,
  p_folder_id uuid,
  p_name text,
  p_restricted boolean,
  p_user_ids uuid[]
)
returns uuid
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_id uuid;
begin
  if p_folder_id is null then
    insert into public.folders (company_id, name, restricted)
    values (p_company_id, p_name, p_restricted)
    returning id into v_id;
  else
    update public.folders f set name = p_name, restricted = p_restricted
    where f.id = p_folder_id and f.company_id = p_company_id
    returning f.id into v_id;
    if v_id is null then
      return null;
    end if;
    delete from public.folder_members fm
    using public.company_members m
    where fm.folder_id = v_id
      and m.company_id = fm.company_id
      and m.user_id = fm.user_id
      and (m.role = 'member' or not p_restricted);
  end if;

  insert into public.folder_members (folder_id, company_id, user_id)
  select v_id, p_company_id, m.user_id
  from public.company_members m
  where p_restricted
    and m.company_id = p_company_id
    and m.role = 'member'
    and m.user_id = any (p_user_ids);
  return v_id;
end;
$$;

alter table public.activity
  drop constraint activity_action_check,
  add constraint activity_action_check check (action in (
    'company_created', 'member_joined', 'member_left', 'member_removed',
    'admin_granted', 'admin_revoked',
    'document_uploaded', 'document_moved', 'document_deleted'
  ));

-- Le da o le saca el rol de administrador a alguien de la empresa. Devuelve cómo terminó:
--   done        Quedó con ese rol. Si ya lo tenía, no se anota.
--   forbidden   Quien lo pide no es administrador, aunque lo haya sido hasta recién.
--   missing     Esa persona no es de la empresa.
--   last_admin  Es el único que queda.
create function public.set_member_role(
  p_company_id uuid,
  p_user_id uuid,
  p_role text,
  p_actor_id uuid
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_role text;
begin
  -- De a un cambio por empresa: lo que se comprueba abajo sigue siendo cierto hasta el final.
  perform 1 from public.companies c where c.id = p_company_id for no key update;
  if not private.is_admin(p_company_id, p_actor_id) then
    return 'forbidden';
  end if;
  select m.role into v_role
  from public.company_members m
  where m.company_id = p_company_id and m.user_id = p_user_id;
  if v_role is null then
    return 'missing';
  elsif v_role = p_role then
    return 'done';
  elsif v_role = 'admin' and not private.has_another_admin(p_company_id, p_user_id) then
    return 'last_admin';
  end if;

  update public.company_members m set role = p_role
  where m.company_id = p_company_id and m.user_id = p_user_id;
  perform private.record_activity(
    p_company_id,
    p_actor_id,
    case p_role when 'admin' then 'admin_granted' else 'admin_revoked' end,
    p_person_id => nullif(p_user_id, p_actor_id) -- Nulo si se lo sacó por su cuenta.
  );
  return 'done';
end;
$$;

-- Saca a alguien de la empresa. Un administrador puede sacar a cualquiera; los demás, solo irse.
-- Devuelve lo mismo que set_member_role.
drop function public.remove_member(uuid, uuid, uuid);
create function public.remove_member(p_company_id uuid, p_user_id uuid, p_actor_id uuid)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_role text;
begin
  perform 1 from public.companies c where c.id = p_company_id for no key update;
  if p_user_id <> p_actor_id and not private.is_admin(p_company_id, p_actor_id) then
    return 'forbidden';
  end if;
  select m.role into v_role
  from public.company_members m
  where m.company_id = p_company_id and m.user_id = p_user_id;
  if v_role is null then
    return 'missing';
  elsif v_role = 'admin' and not private.has_another_admin(p_company_id, p_user_id) then
    return 'last_admin';
  end if;

  delete from public.company_members m
  where m.company_id = p_company_id and m.user_id = p_user_id;
  if p_user_id = p_actor_id then
    perform private.record_activity(p_company_id, p_actor_id, 'member_left');
  else
    perform private.record_activity(
      p_company_id, p_actor_id, 'member_removed', p_person_id => p_user_id
    );
  end if;
  return 'done';
end;
$$;

create function private.is_admin(p_company_id uuid, p_user_id uuid)
returns boolean
language sql
stable
security invoker
set search_path = ''
as $$
  select exists (
    select 1 from public.company_members m
    where m.company_id = p_company_id and m.user_id = p_user_id and m.role = 'admin'
  );
$$;

create function private.has_another_admin(p_company_id uuid, p_user_id uuid)
returns boolean
language sql
stable
security invoker
set search_path = ''
as $$
  select exists (
    select 1 from public.company_members m
    where m.company_id = p_company_id and m.user_id <> p_user_id and m.role = 'admin'
  );
$$;

revoke all on function private.is_admin(uuid, uuid), private.has_another_admin(uuid, uuid)
  from public, anon, authenticated, service_role;
revoke all on function
  public.accept_company_invitation(uuid, uuid, text),
  public.set_member_role(uuid, uuid, text, uuid),
  public.remove_member(uuid, uuid, uuid)
from public, anon, authenticated;
grant execute on function
  public.accept_company_invitation(uuid, uuid, text),
  public.set_member_role(uuid, uuid, text, uuid),
  public.remove_member(uuid, uuid, uuid)
to service_role;

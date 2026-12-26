-- Registro de actividad: quién hizo qué en cada empresa. Cada función de abajo hace el cambio y lo
-- anota en la misma transacción: pasan los dos o ninguno.

-- Los identificadores no son referencias: tiene que seguir diciendo quién y qué aunque después se
-- borren. Por lo mismo, los correos y los nombres se copian tal como eran en ese momento.
create table public.activity (
  id bigint generated always as identity primary key,
  company_id uuid not null references public.companies (id) on delete cascade,
  happened_at timestamptz not null default now(),
  action text not null check (action in (
    'company_created', 'member_joined', 'member_removed',
    'document_uploaded', 'document_moved', 'document_deleted'
  )),
  actor_id uuid not null,
  actor_email text not null,
  document_id uuid,
  document_name text,
  from_folder text, -- Sin carpeta, nulo.
  to_folder text,
  person_id uuid, -- A quién se lo hizo, si no fue a sí mismo.
  person_email text,
  check ((action like 'document%') = (document_name is not null)),
  check ((document_id is null) = (document_name is null)),
  check ((person_id is null) = (person_email is null))
);
create index activity_company_idx on public.activity (company_id, id desc);

-- La clave del backend solo lo lee. Escriben las funciones de abajo, que corren como su dueño.
alter table public.activity enable row level security;
revoke all on public.activity from anon, authenticated, service_role;
revoke all on sequence public.activity_id_seq from anon, authenticated, service_role;
grant select on public.activity to service_role;

-- Desde cuándo hay registro: en las empresas que ya estaban, desde ahora; en las demás, desde que
-- se crean.
alter table public.companies add column activity_since timestamptz not null default now();

create function private.record_activity(
  p_company_id uuid,
  p_actor_id uuid,
  p_action text,
  p_document_id uuid default null,
  p_document_name text default null,
  p_from_folder uuid default null,
  p_to_folder uuid default null,
  p_person_id uuid default null
)
returns void
language sql
security invoker
set search_path = ''
as $$
  insert into public.activity (
    company_id, actor_id, actor_email, action,
    document_id, document_name, from_folder, to_folder, person_id, person_email
  )
  values (
    p_company_id,
    p_actor_id,
    (select email from auth.users where id = p_actor_id),
    p_action,
    p_document_id,
    p_document_name,
    (select name from public.folders where id = p_from_folder),
    (select name from public.folders where id = p_to_folder),
    p_person_id,
    (select email from auth.users where id = p_person_id)
  );
$$;
revoke all on function private.record_activity(uuid, uuid, text, uuid, text, uuid, uuid, uuid)
  from public, anon, authenticated, service_role;

-- Las dos que siguen ya existían. Ahora corren como su dueño, para poder anotar.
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
  if (
    select count(*) from public.company_members m
    where m.user_id = p_user_id and m.role = 'admin'
  ) >= 5 then
    return;
  end if;

  insert into public.companies (name) values (p_name) returning companies.id into v_id;
  insert into public.company_members (company_id, user_id, role)
  values (v_id, p_user_id, 'admin');
  perform private.record_activity(v_id, p_user_id, 'company_created');
  return query select v_id, p_name;
end;
$$;

create or replace function public.accept_company_invitation(
  p_invitation_id uuid,
  p_user_id uuid,
  p_email text
)
returns table (id uuid, name text)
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
  return query select c.id, c.name from public.companies c where c.id = v_company_id;
end;
$$;

-- Solo saca miembros comunes: así la empresa nunca se queda sin administrador. Dice si sacó a
-- alguien.
create function public.remove_member(p_company_id uuid, p_user_id uuid, p_actor_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from public.company_members m
  where m.company_id = p_company_id and m.user_id = p_user_id and m.role = 'member';
  if not found then
    return false;
  end if;
  perform private.record_activity(
    p_company_id, p_actor_id, 'member_removed', p_person_id => p_user_id
  );
  return true;
end;
$$;

-- Un documento nace "uploading": recién cuando su archivo quedó guardado, finish_upload lo muestra y
-- lo anota. Así, una subida que falla no figura en ningún lado.
alter table public.documents
  drop constraint documents_status_check,
  add constraint documents_status_check
    check (status in ('uploading', 'pending', 'processing', 'ready', 'failed')),
  alter column status set default 'uploading';

-- Dice si estaba subiéndose: otro servidor, al arrancar, pudo darlo por perdido.
create function public.finish_upload(p_document_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_document public.documents;
begin
  update public.documents d
  set status = 'pending'
  where d.id = p_document_id and d.status = 'uploading'
  returning d.* into v_document;
  if not found then
    return false;
  end if;
  perform private.record_activity(
    v_document.company_id, v_document.uploaded_by, 'document_uploaded',
    p_document_id, v_document.filename, p_to_folder => v_document.folder_id
  );
  return true;
end;
$$;

-- Lo único que se borra sin anotar, porque nunca llegó a estar. Devuelve en qué estado había quedado:
-- "failed" si otro servidor arrancó mientras se subía y lo dio por perdido.
create function public.cancel_upload(p_document_id uuid)
returns text
language sql
security definer
set search_path = ''
as $$
  delete from public.documents d
  where d.id = p_document_id
    and d.status in ('uploading', 'failed')
    and not exists (
      select 1 from public.activity a
      where a.company_id = d.company_id
        and a.document_id = d.id
        and a.action = 'document_uploaded'
    )
  returning d.status;
$$;

create function public.move_document(
  p_company_id uuid,
  p_document_id uuid,
  p_folder_id uuid,
  p_actor_id uuid
)
returns setof public.documents
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_document public.documents;
begin
  select * into v_document
  from public.documents d
  where d.id = p_document_id and d.company_id = p_company_id and d.status <> 'uploading'
  for update; -- Para que "de qué carpeta" sea cierto aunque lo muevan dos a la vez.
  if not found then
    return;
  end if;

  if v_document.folder_id is distinct from p_folder_id then
    update public.documents d set folder_id = p_folder_id where d.id = p_document_id;
    perform private.record_activity(
      p_company_id, p_actor_id, 'document_moved',
      p_document_id, v_document.filename, v_document.folder_id, p_folder_id
    );
  end if;
  return query select * from public.documents d where d.id = p_document_id;
end;
$$;

-- Los fragmentos se borran en cascada.
create function public.delete_document(p_company_id uuid, p_document_id uuid, p_actor_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_document public.documents;
begin
  delete from public.documents d
  where d.id = p_document_id and d.company_id = p_company_id and d.status <> 'uploading'
  returning d.* into v_document;
  if not found then
    return false;
  end if;
  perform private.record_activity(
    p_company_id, p_actor_id, 'document_deleted',
    p_document_id, v_document.filename, p_from_folder => v_document.folder_id
  );
  return true;
end;
$$;

revoke all on function
  public.remove_member(uuid, uuid, uuid),
  public.finish_upload(uuid),
  public.cancel_upload(uuid),
  public.move_document(uuid, uuid, uuid, uuid),
  public.delete_document(uuid, uuid, uuid)
from public, anon, authenticated;
grant execute on function
  public.remove_member(uuid, uuid, uuid),
  public.finish_upload(uuid),
  public.cancel_upload(uuid),
  public.move_document(uuid, uuid, uuid, uuid),
  public.delete_document(uuid, uuid, uuid)
to service_role;

-- Lo que estaba subiéndose cuando se cortó el servidor también quedó a medias.
create or replace function public.fail_interrupted_documents(p_message text)
returns integer
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_count integer;
begin
  -- Espera a que terminen de guardarse los fragmentos que estén en camino, para borrarlos abajo.
  -- Siempre en el mismo orden: si no, dos servidores que arrancan juntos se podrían trabar.
  perform 1
  from public.documents
  where status in ('uploading', 'pending', 'processing')
  order by id
  for update;

  with interrupted as (
    update public.documents
    set status = 'failed', error_message = p_message
    where status in ('uploading', 'pending', 'processing')
    returning
      company_id,
      date_trunc('month', created_at at time zone 'America/Argentina/Buenos_Aires')::date as month
  ),
  refunded as (
    -- El mes en que se subió cada uno, que puede no ser este.
    update public.company_usage u
    set used = greatest(u.used - i.documents, 0)
    from (
      select company_id, month, count(*)::integer as documents
      from interrupted
      group by company_id, month
    ) i
    where u.company_id = i.company_id and u.month = i.month and u.kind = 'documents'
  )
  select count(*) into v_count from interrupted;

  -- De todos los fallidos: también los que haya dejado un servidor que se cortó después de otro
  -- arranque.
  delete from public.document_chunks c
  using public.documents d
  where d.id = c.document_id and d.status = 'failed';
  return v_count;
end;
$$;

-- Para que nadie se saltee el registro por error: crear empresas, sumar o sacar personas, y mover o
-- borrar documentos, solo con esas funciones. Tampoco borrar una empresa, que se llevaría el suyo.
revoke all on public.companies, public.company_members, public.documents from service_role;
grant select on public.companies, public.company_members, public.documents to service_role;
grant insert (
  id, company_id, uploaded_by, folder_id, filename, mime_type, size_bytes, storage_path
) on public.documents to service_role;
grant update (status, error_message) on public.documents to service_role;

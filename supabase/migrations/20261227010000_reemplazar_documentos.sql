-- Reemplazar un documento por una versión nueva. La nueva se lee aparte mientras la vieja sigue
-- respondiendo, y cuando está lista una sola transacción las cambia.

-- `replaces` dice a cuál va a reemplazar. Mientras lo tenga no figura en ningún lado, y nunca está
-- "ready": así, aunque una consulta se olvide de excluirla, la IA no lee las dos. Si falla, se queda
-- ahí con su motivo hasta que alguien lo descarte o lo intente de nuevo.
alter table public.documents
  add column content_hash text check (content_hash ~ '^[0-9a-f]{64}$'), -- Nulo en los de antes.
  add column replaces uuid,
  -- Las versiones que reemplazó: quien tenga abierta una lista de antes puede encontrar la de hoy.
  add column previous_ids uuid[] not null default '{}',
  add constraint documents_replaces_fkey foreign key (replaces, company_id)
    references public.documents (id, company_id) on delete cascade,
  add constraint documents_replacement_is_not_ready check (replaces is null or status <> 'ready');
-- De a un reemplazo por documento.
create unique index documents_replaces_idx on public.documents (replaces);
grant insert (content_hash, replaces) on public.documents to service_role;

-- Los que se borraron o se reemplazaron. Las respuestas que los usaron siguen estando, y hay que
-- saber quién las puede ver y si quedaron viejas.
create table public.past_documents (
  id uuid primary key,
  company_id uuid not null references public.companies (id) on delete cascade,
  filename text not null,
  folder_id uuid, -- La última en la que estuvo. Sin referencia: la carpeta se puede borrar.
  replaced_by uuid -- La versión de hoy. Nulo si se borró.
);
create index past_documents_replaced_by_idx on public.past_documents (replaced_by);
create index past_documents_company_idx on public.past_documents (company_id, folder_id);

-- Todo lo que leyó la IA para cada respuesta, no solo las fuentes que se muestran. Sin referencia al
-- documento: tiene que quedar aunque se borre.
create table public.exchange_documents (
  exchange_id bigint not null
    references public.conversation_exchanges (id) on delete cascade,
  document_id uuid not null,
  primary key (exchange_id, document_id)
);
-- De las respuestas anteriores solo se guardaron las fuentes.
insert into public.exchange_documents (exchange_id, document_id)
select distinct s.exchange_id, c.document_id
from public.exchange_sources s
join public.document_chunks c on c.id = s.chunk_id;

-- Archivos que ya no son de ningún documento. Se anotan junto con el cambio, y si no se pueden
-- borrar en el momento se vuelve a intentar.
create table public.files_to_delete (
  storage_path text primary key,
  created_at timestamptz not null default now()
);

alter table public.past_documents enable row level security;
alter table public.exchange_documents enable row level security;
alter table public.files_to_delete enable row level security;
revoke all on public.past_documents, public.exchange_documents, public.files_to_delete
  from anon, authenticated, service_role;
grant select on public.past_documents to service_role;
grant select, insert on public.exchange_documents to service_role;
grant select, delete on public.files_to_delete to service_role;

-- Si se borra una carpeta que veía toda la empresa, lo que se respondió con lo de ahí se sigue
-- viendo. Si era privada, queda solo para los administradores.
create function private.forget_open_folder()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if not old.restricted then
    update public.past_documents p set folder_id = null
    where p.company_id = old.company_id and p.folder_id = old.id;
  end if;
  return old;
end;
$$;
revoke all on function private.forget_open_folder() from public, anon, authenticated, service_role;
create trigger forget_open_folder before delete on public.folders
for each row execute function private.forget_open_folder();

-- El registro dice también qué documento reemplazó.
alter table public.activity
  add column previous_name text,
  drop constraint activity_action_check,
  add constraint activity_action_check check (action in (
    'company_created', 'member_joined', 'member_left', 'member_removed',
    'admin_granted', 'admin_revoked',
    'document_uploaded', 'document_replaced', 'document_moved', 'document_deleted'
  )),
  add constraint activity_previous_name_check
    check ((action = 'document_replaced') = (previous_name is not null));

drop function private.record_activity(uuid, uuid, text, uuid, text, uuid, uuid, uuid);
create function private.record_activity(
  p_company_id uuid,
  p_actor_id uuid,
  p_action text,
  p_document_id uuid default null,
  p_document_name text default null,
  p_from_folder uuid default null,
  p_to_folder uuid default null,
  p_person_id uuid default null,
  p_previous_name text default null
)
returns void
language sql
security invoker
set search_path = ''
as $$
  insert into public.activity (
    company_id, actor_id, actor_email, action,
    document_id, document_name, previous_name, from_folder, to_folder, person_id, person_email
  )
  values (
    p_company_id,
    p_actor_id,
    (select email from auth.users where id = p_actor_id),
    p_action,
    p_document_id,
    p_document_name,
    p_previous_name,
    (select name from public.folders where id = p_from_folder),
    (select name from public.folders where id = p_to_folder),
    p_person_id,
    (select email from auth.users where id = p_person_id)
  );
$$;
revoke all on function private.record_activity(uuid, uuid, text, uuid, text, uuid, uuid, uuid, text)
  from public, anon, authenticated, service_role;

-- Un documento de los que esa persona ve con el mismo contenido, o si no con el mismo nombre. De los
-- que no ve no se entera. Con p_same_name falso, mira solo el contenido.
create function public.find_duplicate(
  p_company_id uuid,
  p_user_id uuid,
  p_filename text,
  p_content_hash text,
  p_same_name boolean,
  p_folder_id uuid
)
returns table (id uuid, filename text, folder_name text, uploaded_by uuid, same_content boolean)
language sql
stable
security invoker
set search_path = ''
as $$
  select d.id, d.filename, f.name, d.uploaded_by, same.content
  from public.documents d
  left join public.visible_folders(p_company_id, p_user_id) f on f.id = d.folder_id
  cross join lateral (
    -- Uno que no se pudo leer no sirve de nada: el mismo archivo se puede volver a subir.
    select coalesce(d.content_hash = p_content_hash and d.status <> 'failed', false) as content
  ) same
  where d.company_id = p_company_id
    and d.replaces is null
    and d.status <> 'uploading'
    and (d.folder_id is null or f.id is not null)
    and (
      same.content
      or (p_same_name and lower(normalize(d.filename)) = lower(normalize(p_filename)))
    )
  order by
    same.content desc,
    d.folder_id is not distinct from p_folder_id desc,
    d.created_at desc,
    d.id
  limit 1;
$$;

-- Dice si estaba subiéndose. Una versión nueva se anota recién cuando reemplaza a la vieja.
create or replace function public.finish_upload(p_document_id uuid)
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
  if v_document.replaces is null then
    perform private.record_activity(
      v_document.company_id, v_document.uploaded_by, 'document_uploaded',
      p_document_id, v_document.filename, p_to_folder => v_document.folder_id
    );
  end if;
  return true;
end;
$$;

-- Lo pasa a "ready", o lo pone en lugar del que reemplaza. Dice si pudo: no puede si lo borraron, si
-- borraron al que iba a reemplazar, o si otro servidor lo dio por perdido.
create function public.finish_reading(p_document_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_old_id uuid;
  v_old public.documents;
  v_new public.documents;
begin
  select d.replaces into v_old_id from public.documents d where d.id = p_document_id;
  if v_old_id is null then
    update public.documents d set status = 'ready', error_message = null
    where d.id = p_document_id and d.status = 'processing' and d.replaces is null;
    return found;
  end if;

  -- Primero el viejo, igual que al borrarlo: en otro orden, los dos se podrían trabar.
  select * into v_old from public.documents d where d.id = v_old_id for update;
  if not found then
    return false;
  end if;
  select * into v_new
  from public.documents d
  where d.id = p_document_id and d.status = 'processing'
  for update;
  if not found then
    return false;
  end if;

  insert into public.past_documents (id, company_id, filename, folder_id, replaced_by)
  values (v_old.id, v_old.company_id, v_old.filename, v_old.folder_id, v_new.id);
  update public.past_documents p set replaced_by = v_new.id where p.replaced_by = v_old.id;
  update public.conversations c
  set document_ids = array_replace(c.document_ids, v_old.id, v_new.id)
  where c.company_id = v_old.company_id and v_old.id = any (c.document_ids);

  -- En la carpeta donde está ahora, que pudo cambiar. Y lo sigue manejando quien lo subió.
  update public.documents d
  set
    replaces = null,
    previous_ids = v_old.previous_ids || v_old.id,
    status = 'ready',
    error_message = null,
    folder_id = v_old.folder_id,
    uploaded_by = coalesce(v_old.uploaded_by, v_new.uploaded_by)
  where d.id = v_new.id;
  delete from public.documents d where d.id = v_old.id;
  insert into public.files_to_delete (storage_path) values (v_old.storage_path);
  perform private.record_activity(
    v_new.company_id, v_new.uploaded_by, 'document_replaced',
    v_new.id, v_new.filename,
    p_to_folder => v_old.folder_id, p_previous_name => v_old.filename
  );
  return true;
end;
$$;

-- Descarta la versión nueva que falló. Dice si había una.
create function public.discard_replacement(p_company_id uuid, p_document_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_storage_path text;
begin
  delete from public.documents d
  where d.replaces = p_document_id and d.company_id = p_company_id and d.status = 'failed'
  returning d.storage_path into v_storage_path;
  if not found then
    return false;
  end if;
  insert into public.files_to_delete (storage_path) values (v_storage_path);
  return true;
end;
$$;

create or replace function public.move_document(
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
  where d.id = p_document_id
    and d.company_id = p_company_id
    and d.status <> 'uploading'
    and d.replaces is null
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

-- Los fragmentos se borran en cascada, y también la versión nueva que se estuviera leyendo.
create or replace function public.delete_document(
  p_company_id uuid,
  p_document_id uuid,
  p_actor_id uuid
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_document public.documents;
begin
  select * into v_document
  from public.documents d
  where d.id = p_document_id
    and d.company_id = p_company_id
    and d.status <> 'uploading'
    and d.replaces is null
  for update;
  if not found then
    return false;
  end if;

  insert into public.files_to_delete (storage_path)
  select d.storage_path from public.documents d where d.replaces = p_document_id;
  insert into public.past_documents (id, company_id, filename, folder_id)
  values (v_document.id, p_company_id, v_document.filename, v_document.folder_id);
  update public.past_documents p set folder_id = v_document.folder_id
  where p.replaced_by = p_document_id;
  delete from public.documents d where d.id = p_document_id;
  perform private.record_activity(
    p_company_id, p_actor_id, 'document_deleted',
    p_document_id, v_document.filename, p_from_folder => v_document.folder_id
  );
  return true;
end;
$$;

-- Los elegidos para un chat, cambiando por la de hoy cada versión que se reemplazó. La pantalla
-- puede tener abierta una lista de antes.
create function public.current_documents(p_company_id uuid, p_document_ids uuid[])
returns uuid[]
language sql
stable
security invoker
set search_path = ''
as $$
  select coalesce(array_agg(distinct coalesce(p.replaced_by, chosen.id)), '{}')
  from unnest(p_document_ids) chosen (id)
  left join public.past_documents p on p.id = chosen.id and p.company_id = p_company_id;
$$;

-- Cambió: guarda también todos los documentos que se usaron.
drop function public.save_exchange(uuid, uuid, uuid, text, text, bigint[]);
create function public.save_exchange(
  p_company_id uuid,
  p_user_id uuid,
  p_conversation_id uuid,
  p_question text,
  p_answer text,
  p_chunk_ids bigint[],
  p_document_ids uuid[]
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

  insert into public.exchange_documents (exchange_id, document_id)
  select distinct v_exchange_id, used.id from unnest(p_document_ids) used (id);

  return query select v_conversation_id, v_exchange_id;
end;
$$;

-- De cada respuesta de los chats de esa persona: si usó algo que esa persona ya no puede ver, y los nombres de los documentos
-- que después se reemplazaron. Se pregunta cada vez: si recupera el acceso, vuelve a verla.
create function public.exchange_state(
  p_company_id uuid,
  p_user_id uuid,
  p_exchange_ids bigint[]
)
returns table (exchange_id bigint, hidden boolean, outdated text[])
language sql
stable
security invoker
set search_path = ''
as $$
  with viewer as (
    select exists (
      select 1 from public.company_members m
      where m.company_id = p_company_id and m.user_id = p_user_id and m.role = 'admin'
    ) as is_admin
  ),
  visible as (
    select f.id from public.visible_folders(p_company_id, p_user_id) f
  ),
  used as (
    select
      e.exchange_id,
      -- La carpeta de hoy. De uno reemplazado, la de su versión nueva: tiene los mismos datos.
      case
        when d.id is not null then d.folder_id
        when n.id is not null then n.folder_id
        else p.folder_id
      end as folder_id,
      coalesce(d.id, p.id) is null as unknown, -- Se borró por afuera de la app.
      case when p.replaced_by is not null then p.filename end as replaced
    from public.exchange_documents e
    left join public.documents d on d.id = e.document_id and d.company_id = p_company_id
    left join public.past_documents p on p.id = e.document_id and p.company_id = p_company_id
    left join public.documents n on n.id = p.replaced_by and n.company_id = p_company_id
    where e.exchange_id = any (p_exchange_ids)
  )
  select
    asked.id,
    coalesce(
      bool_or(
        not viewer.is_admin
        and (
          used.unknown
          or (used.folder_id is not null and used.folder_id not in (select id from visible))
        )
      ),
      false
    ),
    coalesce(
      array_agg(distinct used.replaced order by used.replaced)
        filter (where used.replaced is not null),
      '{}'
    )
  from public.conversation_exchanges asked
  join public.conversations c
    on c.id = asked.conversation_id and c.company_id = p_company_id and c.user_id = p_user_id
  cross join viewer
  left join used on used.exchange_id = asked.id
  where asked.id = any (p_exchange_ids)
  group by asked.id;
$$;

revoke all on function
  public.find_duplicate(uuid, uuid, text, text, boolean, uuid),
  public.finish_reading(uuid),
  public.discard_replacement(uuid, uuid),
  public.current_documents(uuid, uuid[]),
  public.save_exchange(uuid, uuid, uuid, text, text, bigint[], uuid[]),
  public.exchange_state(uuid, uuid, bigint[])
from public, anon, authenticated;
grant execute on function
  public.find_duplicate(uuid, uuid, text, text, boolean, uuid),
  public.finish_reading(uuid),
  public.discard_replacement(uuid, uuid),
  public.current_documents(uuid, uuid[]),
  public.save_exchange(uuid, uuid, uuid, text, text, bigint[], uuid[]),
  public.exchange_state(uuid, uuid, bigint[])
to service_role;

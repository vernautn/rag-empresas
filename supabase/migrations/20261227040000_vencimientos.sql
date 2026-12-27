-- Fechas importantes de los documentos: la IA las propone, una persona las confirma y recién ahí
-- avisan.

-- Con cuántos días de anticipación se avisa, si la fecha no tiene los suyos.
alter table public.companies
  add column notice_days integer not null default 30 check (notice_days between 0 and 365);
grant update (notice_days) on public.companies to service_role;

alter table public.documents
  -- 'none': se subió antes de que se buscaran.
  add column dates_status text not null default 'none'
    check (dates_status in ('none', 'searching', 'ready', 'failed')),
  -- Puede tener más de las que se guardaron.
  add column more_dates boolean not null default false;
grant update (dates_status, more_dates) on public.documents to service_role;

create table public.document_dates (
  id bigint generated always as identity primary key,
  company_id uuid not null,
  document_id uuid not null,
  due_on date not null,
  title text not null check (char_length(title) between 1 and 120),
  -- Lo que se encontró, tal cual está en el documento. No cambia aunque se corrija la fecha.
  found_on date not null,
  quote text not null,
  start_quote text, -- Si se calculó y la fecha de partida está en otra frase.
  calculated boolean not null,
  page_number integer,
  -- 'review': estaba confirmada, y la versión nueva del documento ya no dice lo mismo.
  status text not null default 'proposed'
    check (status in ('proposed', 'confirmed', 'dismissed', 'review')),
  review_by uuid references auth.users (id) on delete set null, -- Quien subió esa versión.
  notice_days integer check (notice_days between 0 and 365), -- Nulo: los de la empresa.
  created_at timestamptz not null default now(),
  foreign key (document_id, company_id)
    references public.documents (id, company_id) on delete cascade
);
create index document_dates_document_idx on public.document_dates (document_id, company_id);
create index document_dates_company_idx on public.document_dates (company_id, due_on);

-- Qué avisos ya vio cada persona. Si la fecha se corrige, cuenta como otro.
create table public.seen_dates (
  user_id uuid not null references auth.users (id) on delete cascade,
  date_id bigint not null references public.document_dates (id) on delete cascade,
  due_on date not null,
  status text not null,
  primary key (user_id, date_id, due_on, status)
);
create index seen_dates_date_idx on public.seen_dates (date_id);

-- Sin políticas: solo accede el backend.
alter table public.document_dates enable row level security;
alter table public.seen_dates enable row level security;
revoke all on public.document_dates, public.seen_dates from anon, authenticated;
grant select, insert, update, delete on public.document_dates to service_role;
grant select, insert on public.seen_dates to service_role;

alter table public.ai_usage
  drop constraint ai_usage_operation_check,
  add constraint ai_usage_operation_check
    check (operation in ('question', 'file', 'summary', 'comparison', 'document', 'dates'));

-- Las fechas que esa persona puede ver, y cuáles le avisan hoy. Las que nadie confirmó las ve solo
-- quien puede confirmarlas: quien subió el documento o un administrador.
create function public.visible_dates(p_company_id uuid, p_user_id uuid, p_today date)
returns table (
  id bigint,
  document_id uuid,
  filename text,
  due_on date,
  title text,
  quote text,
  start_quote text,
  calculated boolean,
  page_number integer,
  status text,
  notice_days integer,
  can_edit boolean,
  alert boolean
)
language sql
stable
security invoker
set search_path = ''
as $$
  select
    t.id, d.id, d.filename, t.due_on, t.title, t.quote, t.start_quote, t.calculated,
    t.page_number, t.status, t.notice_days, editor.is_one,
    case t.status
      when 'confirmed' then
        t.due_on - coalesce(t.notice_days, c.notice_days) <= p_today
        -- Lo que venció antes de que entrara a la empresa no le sirve.
        and t.due_on >= (m.created_at at time zone 'America/Argentina/Buenos_Aires')::date
      when 'review' then coalesce(t.review_by = p_user_id, false)
      else false
    end
    and not exists (
      select 1
      from public.seen_dates s
      where s.date_id = t.id
        and s.user_id = p_user_id
        and s.due_on = t.due_on
        and s.status = t.status
    )
  from public.document_dates t
  join public.documents d on d.id = t.document_id
  join public.companies c on c.id = t.company_id
  join public.company_members m on m.company_id = t.company_id and m.user_id = p_user_id
  cross join lateral (
    select m.role = 'admin' or coalesce(d.uploaded_by = p_user_id, false) as is_one
  ) editor
  where t.company_id = p_company_id
    and d.status = 'ready'
    and (t.status = 'confirmed' or (t.status <> 'dismissed' and editor.is_one))
    and (
      d.folder_id is null
      or d.folder_id in (select f.id from public.visible_folders(p_company_id, p_user_id) f)
    )
  order by t.due_on, t.id;
$$;
revoke all on function public.visible_dates(uuid, uuid, date) from public, anon, authenticated;
grant execute on function public.visible_dates(uuid, uuid, date) to service_role;

-- Marca como vistos esos avisos. Solo los que esa persona tiene hoy.
create function public.see_dates(
  p_company_id uuid, p_user_id uuid, p_today date, p_date_ids bigint[]
)
returns void
language sql
security invoker
set search_path = ''
as $$
  insert into public.seen_dates (user_id, date_id, due_on, status)
  select p_user_id, v.id, v.due_on, v.status
  from public.visible_dates(p_company_id, p_user_id, p_today) v
  where v.alert and v.id = any (p_date_ids)
  on conflict do nothing;
$$;
revoke all on function public.see_dates(uuid, uuid, date, bigint[])
  from public, anon, authenticated;
grant execute on function public.see_dates(uuid, uuid, date, bigint[]) to service_role;

-- Como antes, y además pasa a la versión nueva las fechas que alguien ya revisó. `p_kept` son las
-- que el documento nuevo sigue diciendo igual, con la página donde están ahora.
drop function public.finish_reading(uuid);
create function public.finish_reading(p_document_id uuid, p_kept jsonb default '[]')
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

  -- La que sigue igual queda como estaba. La confirmada que cambió pasa a revisar, y las demás se
  -- borran con el documento viejo.
  update public.document_dates t
  set
    document_id = v_new.id,
    page_number = kept.page_number,
    status = case
      when kept.id is null then 'review'
      when t.status = 'review' then 'confirmed'
      else t.status
    end,
    review_by = case when kept.id is null then v_new.uploaded_by end
  from public.document_dates previous
  left join jsonb_to_recordset(p_kept) as kept (id bigint, page_number integer)
    on kept.id = previous.id
  where previous.id = t.id
    and t.document_id = v_old.id
    and t.status <> 'proposed'
    and (kept.id is not null or t.status <> 'dismissed');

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
revoke all on function public.finish_reading(uuid, jsonb) from public, anon, authenticated;
grant execute on function public.finish_reading(uuid, jsonb) to service_role;

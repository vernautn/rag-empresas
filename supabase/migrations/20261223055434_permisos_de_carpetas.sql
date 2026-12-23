-- Los documentos ya no se leen directo desde afuera del backend: se saltearían las carpetas.
revoke select on public.documents, public.document_chunks from authenticated;
alter policy "Miembros leen los documentos de su empresa" on public.documents using (false);
alter policy "Miembros leen los fragmentos de su empresa" on public.document_chunks using (false);

-- Crea o cambia una carpeta y quiénes la ven, en una sola transacción.
-- Devuelve null si la carpeta a cambiar no existe.
create function public.save_folder(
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
    delete from public.folder_members fm where fm.folder_id = v_id;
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
revoke all on function public.save_folder(uuid, uuid, text, boolean, uuid[])
  from public, anon, authenticated;
grant execute on function public.save_folder(uuid, uuid, text, boolean, uuid[]) to service_role;

-- El límite de uso es por empresa: sin un tope de empresas por persona, alcanzaba con crear otra.
create or replace function public.create_company(p_name text, p_user_id uuid)
returns table (id uuid, name text)
language plpgsql
security invoker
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
  return query select v_id, p_name;
end;
$$;

-- La web usa solo la API: nadie necesita leer tablas directamente.
revoke select on public.companies, public.company_members from authenticated;

-- Lo que se cree de ahora en más nace cerrado, en vez de abierto a cualquiera con la clave pública.
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke execute on functions from anon, authenticated;
alter default privileges revoke execute on functions from public;

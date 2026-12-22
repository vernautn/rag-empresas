-- Crea la empresa y su primer administrador en una sola transacción.
create function public.create_company(p_name text, p_user_id uuid)
returns table (id uuid, name text)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_id uuid;
begin
  insert into public.companies (name) values (p_name) returning companies.id into v_id;
  insert into public.company_members (company_id, user_id, role)
  values (v_id, p_user_id, 'admin');
  return query select v_id, p_name;
end;
$$;
revoke all on function public.create_company(text, uuid) from public, anon, authenticated;
grant execute on function public.create_company(text, uuid) to service_role;

-- Todas las personas que aparecen en el registro de una empresa, para poder filtrar: también las que
-- ya no están. De cada una, su último correo.
create function public.list_activity_people(p_company_id uuid)
returns table (user_id uuid, email text)
language sql
stable
security invoker
set search_path = ''
as $$
  select p.user_id, p.email
  from (
    select distinct on (seen.user_id) seen.user_id, seen.email
    from public.activity a
    cross join lateral (
      values (a.actor_id, a.actor_email), (a.person_id, a.person_email)
    ) seen (user_id, email)
    where a.company_id = p_company_id and seen.user_id is not null
    order by seen.user_id, a.id desc
  ) p
  order by p.email;
$$;
revoke all on function public.list_activity_people(uuid) from public, anon, authenticated;
grant execute on function public.list_activity_people(uuid) to service_role;

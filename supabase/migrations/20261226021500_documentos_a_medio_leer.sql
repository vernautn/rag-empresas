-- Al arrancar, el servidor da por fallido lo que quedó sin leer: quien lo leía ya no está.
-- Es una sola transacción, y cada documento devuelve su cupo una sola vez: justo al dejar de estar
-- pendiente. Devuelve cuántos eran.
create function public.fail_interrupted_documents(p_message text)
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
  where status in ('pending', 'processing')
  order by id
  for update;

  with interrupted as (
    update public.documents
    set status = 'failed', error_message = p_message
    where status in ('pending', 'processing')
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
revoke all on function public.fail_interrupted_documents(text) from public, anon, authenticated;
grant execute on function public.fail_interrupted_documents(text) to service_role;

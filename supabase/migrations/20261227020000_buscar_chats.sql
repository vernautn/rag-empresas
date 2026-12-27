-- Buscar en los chats propios.

-- Sin mayúsculas ni tildes. Cada letra queda en su lugar, para poder recortar el original.
create function private.plain(p_text text)
returns text
language sql
immutable
security invoker
set search_path = ''
as $$
  select regexp_replace(
    normalize(lower(normalize(p_text, nfc)), nfd), '[\u0300-\u036f]', '', 'g'
  );
$$;
revoke all on function private.plain(text) from public, anon, authenticated;
grant execute on function private.plain(text) to service_role;

-- Los chats de esa persona donde aparece el texto: en el nombre, en una pregunta o en una respuesta.
-- `excerpt` es el pedazo donde está, si no es el nombre. Lo que esa persona ya no puede ver no se
-- busca: que aparezca el chat ya diría qué decía la respuesta.
create function public.search_conversations(
  p_company_id uuid,
  p_user_id uuid,
  p_text text
)
returns table (id uuid, title text, document_ids uuid[], excerpt text)
language sql
stable
security invoker
set search_path = ''
as $$
  with needle as (
    select private.plain(p_text) as text
  ),
  found as (
    select e.id, e.conversation_id, texts.is_answer, texts.content, place.start
    from public.conversations c
    join public.conversation_exchanges e on e.conversation_id = c.id
    cross join needle
    cross join lateral (values (e.question, false), (e.answer, true)) texts (content, is_answer)
    -- Compara letra por letra: "%" y "_" no son comodines.
    cross join lateral (
      select position(needle.text in private.plain(texts.content)) as start
    ) place
    where c.company_id = p_company_id and c.user_id = p_user_id and place.start > 0
  ),
  visible as (
    select f.*
    from found f
    left join public.exchange_state(
      p_company_id,
      p_user_id,
      (select array_agg(distinct a.id) from found a where a.is_answer)
    ) s on s.exchange_id = f.id
    where not f.is_answer or not s.hidden
  )
  select c.id, c.title, c.document_ids, case when not named.here then best.excerpt end
  from public.conversations c
  cross join needle
  cross join lateral (
    select position(needle.text in private.plain(c.title)) > 0 as here
  ) named
  left join lateral (
    select
      case when cut.start > 1 then '…' else '' end
      || substring(whole.content from cut.start for 140)
      || case when char_length(whole.content) > cut.start + 139 then '…' else '' end as excerpt
    from visible v
    cross join lateral (select normalize(v.content, nfc) as content) whole
    -- Desde un poco antes, para que se entienda, y sin empezar por la mitad de una palabra.
    cross join lateral (
      select case when v.start <= 21 then 1 else v.start - 20 + coalesce(
        char_length(substring(substring(whole.content from v.start - 20 for 20) from '^\S*\s+')), 0
      ) end as start
    ) cut
    where v.conversation_id = c.id
    order by v.id desc, v.is_answer
    limit 1
  ) best on true
  where c.company_id = p_company_id
    and c.user_id = p_user_id
    and (named.here or best.excerpt is not null)
  order by c.updated_at desc
  limit 100;
$$;
revoke all on function public.search_conversations(uuid, uuid, text)
  from public, anon, authenticated;
grant execute on function public.search_conversations(uuid, uuid, text) to service_role;

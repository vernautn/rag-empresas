-- El logo y los datos que llevan los Word y los PDF de cada empresa. Sin fila, salen como siempre.
create table public.company_brand (
  company_id uuid primary key references public.companies (id) on delete cascade,
  legal_name text not null default '' check (char_length(legal_name) <= 120),
  tax_number text not null default '' check (char_length(tax_number) <= 30),
  address text not null default '' check (char_length(address) <= 200),
  phone text not null default '' check (char_length(phone) <= 50),
  email text not null default '' check (char_length(email) <= 120),
  website text not null default '' check (char_length(website) <= 120),
  footer text not null default '' check (char_length(footer) <= 200),
  color text not null default '' check (color ~ '^(#[0-9a-f]{6})?$'),
  font text not null default '' check (font in ('', 'arial', 'times', 'verdana')),
  logo_path text
);

-- Sin políticas: solo accede el backend, y para cambiarla está la función de abajo.
alter table public.company_brand enable row level security;
revoke all on public.company_brand from anon, authenticated, service_role;
grant select on public.company_brand to service_role;

-- Guarda todo junto y deja anotado el logo anterior para borrarlo. `p_logo_path` vacío lo saca.
create function public.save_brand(
  p_company_id uuid, p_data jsonb, p_keep_logo boolean, p_logo_path text
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_old text;
  v_new public.company_brand;
begin
  insert into public.company_brand (company_id) values (p_company_id) on conflict do nothing;
  -- Si dos administradores guardan a la vez, el segundo espera y ve el logo que puso el primero.
  select b.logo_path into v_old
  from public.company_brand b
  where b.company_id = p_company_id
  for update;

  v_new := jsonb_populate_record(null::public.company_brand, p_data);
  update public.company_brand b
  set
    legal_name = v_new.legal_name,
    tax_number = v_new.tax_number,
    address = v_new.address,
    phone = v_new.phone,
    email = v_new.email,
    website = v_new.website,
    footer = v_new.footer,
    color = v_new.color,
    font = v_new.font,
    logo_path = case when p_keep_logo then v_old else p_logo_path end
  where b.company_id = p_company_id;

  if v_old is not null and not p_keep_logo then
    insert into public.files_to_delete (storage_path) values (v_old);
  end if;
end;
$$;
revoke all on function public.save_brand(uuid, jsonb, boolean, text)
  from public, anon, authenticated;
grant execute on function public.save_brand(uuid, jsonb, boolean, text) to service_role;

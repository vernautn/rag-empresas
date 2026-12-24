"""Con la clave pública, que cualquiera puede sacar de la web, no se llega a ningún dato."""

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from storage3.exceptions import StorageApiError
from supabase import PostgrestAPIError

from app.config import get_settings
from app.documents import BUCKET
from tests.integracion.world import World, public_key, web_client

TABLES = """
select relname from pg_class where relnamespace = 'public'::regnamespace and relkind = any(%s)
"""
# Con varios permisos en la lista, alcanza con tener uno. Incluye los que se dan a todos.
EXPOSED = """
select role || ' ' || c.relname
from pg_class c, unnest(array['anon', 'authenticated']) role
where c.relnamespace = 'public'::regnamespace
  and case
    when c.relkind = 'S' then has_sequence_privilege(role, c.oid, 'USAGE, SELECT, UPDATE')
    when c.relkind in ('r', 'p', 'v', 'm', 'f') then
      has_table_privilege(
        role, c.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN'
      )
      or has_any_column_privilege(role, c.oid, 'SELECT, INSERT, UPDATE, REFERENCES')
  end
union all
select role || ' ' || p.proname
from pg_proc p, unnest(array['anon', 'authenticated']) role
where p.pronamespace = 'public'::regnamespace and has_function_privilege(role, p.oid, 'EXECUTE')
"""


def names(sql: psycopg.Connection, query: str, *values: object) -> set[str]:
    return {name for (name,) in sql.execute(query, values)}


def test_nothing_is_open_to_the_public_key(sql: psycopg.Connection) -> None:
    assert {"documents", "folders"} <= names(sql, TABLES, ["r"])
    assert "document_chunks_id_seq" in names(sql, TABLES, ["S"])
    assert names(sql, EXPOSED) == set()


def test_what_is_created_from_now_on_is_born_closed(sql: psycopg.Connection) -> None:
    with sql.transaction(force_rollback=True):
        sql.execute("create table public.nueva (id bigint generated always as identity)")
        sql.execute("create view public.nueva_vista as select * from public.nueva")
        sql.execute("create function public.nueva_funcion() returns int language sql return 1")
        assert names(sql, EXPOSED) == set()
        # Y si algo queda abierto, se nota.
        sql.execute("grant select (id) on public.nueva to anon")
        sql.execute("grant execute on function public.nueva_funcion() to public")
        assert names(sql, EXPOSED) == {
            "anon nueva",
            "anon nueva_funcion",
            "authenticated nueva_funcion",
        }


def test_every_table_has_rls(sql: psycopg.Connection) -> None:
    assert names(sql, TABLES + " and not relrowsecurity", ["r", "p"]) == set()


def test_every_function_has_a_fixed_search_path(sql: psycopg.Connection) -> None:
    query = (
        "select proname from pg_proc where pronamespace in"
        " ('public'::regnamespace, 'private'::regnamespace)"
    )
    assert {"search_chunks", "my_company_ids"} <= names(sql, query)
    fixed = " and coalesce(proconfig, '{}') @> array['search_path=\"\"']"
    assert names(sql, query) == names(sql, query + fixed)


@pytest.mark.parametrize("signed_in", [True, False], ids=["con sesión", "sin sesión"])
def test_the_public_key_gets_no_data(
    world: World, client: TestClient, sql: psycopg.Connection, signed_in: bool
) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    document = world.upload(ana, company, "contrato.txt")
    web = ana.web if signed_in else web_client()
    if signed_in:
        assert web.auth.get_user().user.id == ana.id  # La sesión vale: no falla por eso.

    for table in names(sql, TABLES, ["r", "p", "v", "m", "f"]):
        with pytest.raises(PostgrestAPIError, match=f"permission denied for .* {table}"):
            web.table(table).select("*").limit(1).execute()

    functions = sql.execute(
        "select proname, coalesce(proargnames[1:pronargs], '{}') from pg_proc"
        " where pronamespace = 'public'::regnamespace"
    ).fetchall()
    assert functions
    for function, arguments in functions:
        with pytest.raises(PostgrestAPIError, match=f"permission denied for function {function}"):
            web.rpc(function, dict.fromkeys(arguments)).execute()

    path = world.one("select storage_path from public.documents where id = %s", document)
    assert world.db.storage.from_(BUCKET).download(path) == b"Contenido de contrato.txt"
    files = web.storage.from_(BUCKET)
    with pytest.raises(StorageApiError):
        files.download(path)
    with pytest.raises(StorageApiError):
        files.create_signed_url(path, 60)
    assert files.list(company.id) == []
    public = f"{get_settings().supabase_url}/storage/v1/object/public/{BUCKET}/{path}"
    assert httpx.get(public, headers={"apikey": public_key()}).is_client_error

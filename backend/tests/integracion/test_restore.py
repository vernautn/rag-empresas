"""Copiar la base de prueba mientras se la usa, y restaurarla en un Supabase vacío."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db, documents
from app.config import get_settings
from app.extraction import read_file
from scripts import backup, restore
from scripts.backup_tools import Depot, Supabase, read_settings
from scripts.local_env import throwaway_supabase
from scripts.sample_data import PASSWORD
from tests.helpers import FakeAI
from tests.integracion import store as test_store
from tests.integracion.store import Store
from tests.integracion.world import WORD, World, public_key

# A qué tablas y funciones llega la clave pública, y con qué permiso.
OPEN = """
select c.relname, r.name from pg_class c
join pg_namespace n on n.oid = c.relnamespace
cross join (values ('anon'), ('authenticated')) r (name)
where n.nspname in ('public', 'private') and c.relkind in ('r', 'v')
  and has_table_privilege(r.name, c.oid, 'select, insert, update, delete, truncate')
union all
select p.oid::regprocedure::text, r.name from pg_proc p
join pg_namespace n on n.oid = p.pronamespace
cross join (values ('anon'), ('authenticated')) r (name)
where n.nspname in ('public', 'private') and has_function_privilege(r.name, p.oid, 'execute')
"""

OUTSIDE = """
select tgrelid::regclass::text, tgname from pg_trigger
join pg_class c on c.oid = tgrelid
where not tgisinternal and c.relnamespace in ('auth'::regnamespace, 'storage'::regnamespace)
union all
select tablename, policyname from pg_policies where schemaname in ('auth', 'storage')
"""


@pytest.fixture(scope="module")
def store() -> Iterator[Store]:
    with test_store.store() as store:
        yield store


@pytest.fixture(scope="module")
def empty() -> Iterator[Supabase]:
    with throwaway_supabase() as supabase:
        yield supabase


@pytest.fixture(autouse=True)
def configured(store: Store, empty: Supabase, monkeypatch: pytest.MonkeyPatch) -> None:
    values = test_store.settings(store) | test_store.variables("RESTORE_", empty)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_a_backup_made_while_working_is_restored_whole(
    world: World,
    client: TestClient,
    sql: psycopg.Connection,
    ai: FakeAI,
    empty: Supabase,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture,
) -> None:
    # Abrir un proceso por documento es lento, y eso se prueba aparte.
    monkeypatch.setattr(documents, "read_isolated", read_file)
    ana, caro, dani = (world.person(name) for name in ("ana", "caro", "dani"))
    company = world.company(ana, caro, dani)
    folder = world.folder(ana, company, "Dirección", caro)
    salaries = world.upload(ana, company, "sueldos.txt", folder)
    world.upload(ana, company, "precios.txt")
    ai.file = WORD
    chat = world.ask(ana, company).json()["conversation_id"]

    old = [world.upload(ana, company, f"viejo-{n}.txt") for n in range(10)]
    with ThreadPoolExecutor(1) as pool:
        copying = pool.submit(backup.main)
        uploaded = 0
        while not copying.done():  # Sube y borra todo el tiempo que dura la copia.
            world.upload(ana, company, f"nuevo-{uploaded}.txt")
            uploaded += 1
            if old:
                url = f"{company.url}/documents/{old.pop()}"
                assert client.delete(url, headers=ana.headers).status_code == 204
        copying.result()
    assert uploaded > 5
    assert " lista: " in capfd.readouterr().out

    # Con un solo byte cambiado, o con otra clave, no llega a tocar el destino.
    opened = restore.Store(read_settings(Depot, "BACKUP_"), empty)
    [date] = opened.inventories()
    used = [f"archivos/{company.id}/{salaries}.txt", f"copias/{date}/datos.sql.gz"]
    for name in used:
        with store.altered(encrypted(opened, name)):
            assert "está dañado o fue alterado" in failure()
    with monkeypatch.context() as changed:
        changed.setenv("BACKUP_PASSWORD", "otra clave, que no es la de estas copias")
        assert "no se abre con esta clave" in failure()
        changed.undo()
        changed.setenv("RESTORE_FILES_SECRET", "otra")
        assert "archivos de Supabase: no aceptó las claves." in failure()

    restore.main([])
    output = capfd.readouterr().out
    assert "restaurada y comprobada" in output
    assert not [text for text in ("sueldos", ana.email, company.id) if text in output]

    with psycopg.connect(empty.database_url.get_secret_value(), autocommit=True) as restored:
        assert set(restored.execute(OPEN)) == set(sql.execute(OPEN))
        # Lo que la app ponga sobre las tablas de Supabase no viaja en la copia: que no haya nada.
        assert set(restored.execute(OUTSIDE)) == set(sql.execute(OUTSIDE))
        rls = (
            "select relname, relrowsecurity from pg_class"
            " where relnamespace = 'public'::regnamespace"
        )
        assert set(restored.execute(rls)) == set(sql.execute(rls))
        # A uno que justo se estaba subiendo, la app lo da por perdido al arrancar.
        orphans = (
            "select count(*) from public.documents d where d.status <> 'uploading' and not exists"
            " (select from storage.objects o where o.name = d.storage_path)"
        )
        assert restored.execute(orphans).fetchone() == (0,)
        versions = "select version from supabase_migrations.schema_migrations"
        assert set(restored.execute(versions)) == set(sql.execute(versions))

    assert "ya tiene datos" in failure()

    # La app, contra lo restaurado, con la contraseña de siempre.
    url = empty.files_endpoint.removesuffix("/storage/v1/s3")
    monkeypatch.setenv("SUPABASE_URL", url)  # Las claves son las mismas en cualquier copia local.
    get_settings.cache_clear()
    db.get_supabase.cache_clear()
    try:
        for person in (ana, caro, dani):
            headers = log_in(url, person.email)
            listed = client.get(f"{company.url}/documents", headers=headers).json()
            assert (salaries in [d["id"] for d in listed]) == (person is not dani)
        headers = log_in(url, ana.email)
        [exchange] = client.get(f"{company.url}/conversations/{chat}", headers=headers).json()
        assert exchange["sources"][0]["content"].startswith("Contenido de ")
        assert client.get(exchange["file"]["path"], headers=headers).content.startswith(b"PK")
        body = {"question": "¿?", "conversation_id": chat}
        asked = client.post(f"{company.url}/questions", json=body, headers=headers)
        assert asked.status_code == 200, asked.text
        new = {"file": ("nuevo.txt", b"Contenido nuevo")}
        added = client.post(f"{company.url}/documents", files=new, headers=headers)
        assert added.status_code == 202, added.text
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        db.get_supabase.cache_clear()


def failure() -> str:
    with pytest.raises(SystemExit) as stopped:
        restore.main([])
    return stopped.value.code


def encrypted(store: restore.Store, name: str) -> str:
    listed = store._run("", "cryptdecode", "--reverse", "cifrado:", name).decode()
    return listed.split("\t")[1].strip()


def log_in(url: str, email: str) -> dict[str, str]:
    response = httpx.post(
        f"{url}/auth/v1/token?grant_type=password",
        json={"email": email, "password": PASSWORD},
        headers={"apikey": public_key()},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}

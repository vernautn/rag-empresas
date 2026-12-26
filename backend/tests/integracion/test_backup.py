"""La copia de seguridad de la base de prueba, en un depósito S3 de prueba."""

import json
import re
from collections.abc import Iterator
from hashlib import sha256

import psycopg
import pytest

from app.documents import BUCKET
from scripts import backup
from scripts.backup_tools import Depot, Supabase, read_settings
from scripts.local_env import connection
from tests.integracion import store as test_store
from tests.integracion.store import Store
from tests.integracion.world import World

SUMMARY = re.compile(
    r"Copia [\dT-]+Z lista: \d+ filas de \d+ tablas, y \d+ archivos \((\d+) agregados\)\."
    r" Se bajaron \d+\.\d MB de Supabase\.\n"
    r"Quedan \d+ copias\. Se borraron \d+ viejas y \d+ archivos sin uso\.\n"
)


@pytest.fixture(scope="module")
def store() -> Iterator[Store]:
    with test_store.store() as store:
        yield store


@pytest.fixture(scope="module")
def settings(store: Store) -> dict[str, str]:
    return test_store.settings(store)


@pytest.fixture(autouse=True)
def configured(settings: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(backup, "ATTEMPTS", 1)


def open_store() -> backup.Store:
    return backup.Store(
        read_settings(Depot, "BACKUP_"), read_settings(Supabase, "BACKUP_SOURCE_")
    )


def last_inventory(store: backup.Store) -> dict:
    return json.loads(store.read(max(store.inventories().values())))


def failure(capfd: pytest.CaptureFixture) -> str:
    with pytest.raises(SystemExit) as stopped:
        backup.main()
    assert capfd.readouterr() == ("", "")
    return stopped.value.code


def test_copies_everything_without_anyone_being_able_to_read_it(
    world: World, sql: psycopg.Connection, store: Store, capfd: pytest.CaptureFixture
) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    world.upload(ana, company, "sueldos.txt")
    backup.main()
    [_first] = SUMMARY.fullmatch(capfd.readouterr().out).groups()

    opened = open_store()
    first = last_inventory(opened)
    for table, rows in first["rows"].items():
        schema, name = table.split(".")
        assert world.one(f'select count(*) from "{schema}"."{name}"') == rows, table
    tables = sql.execute("select tablename from pg_tables where schemaname = 'public'").fetchall()
    assert {f"public.{name}" for (name,) in tables} < first["rows"].keys()
    assert first["rows"]["auth.users"] and first["rows"]["supabase_migrations.schema_migrations"]

    objects = sql.execute("select name from storage.objects where bucket_id = %s", (BUCKET,))
    contents = {f"archivos/{n}": world.db.storage.from_(BUCKET).download(n) for (n,) in objects}
    assert first["files"] == {
        name: {"size": len(content), "sha256": sha256(content).hexdigest()}
        for name, content in contents.items()
    }

    # La segunda solo baja lo que se agregó.
    world.upload(ana, company, "vacaciones.txt")
    backup.main()
    output = capfd.readouterr().out
    assert SUMMARY.fullmatch(output).groups() == ("1",)
    second = last_inventory(opened)
    [new] = second["files"].keys() - first["files"].keys()
    assert first["files"].items() < second["files"].items()
    assert len(opened.inventories()) == 2

    # Con la clave se lee; mirando el depósito, no se ve ni qué hay.
    assert opened.read(new) == b"Contenido de vacaciones.txt"
    seen = store.content()
    assert len(seen) > sum(file["size"] for file in second["files"].values())
    names = [part for name in second["files"] for part in name.split("/")]
    names += [ana.email, "sueldos", "Contenido", "archivos", "inventario", "COPY", "public"]
    assert [text for text in names if text.encode() in seen] == []


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        (
            "BACKUP_SOURCE_DATABASE_URL",
            "postgresql://postgres" + ":postgres@127.0.0.1:1/postgres",
            "No se pudo leer la base: no responde.",
        ),
        ("BACKUP_SOURCE_FILES_SECRET", "otra", "No se pudieron copiar los archivos: no aceptó"),
        ("BACKUP_STORE_SECRET", "otra", "No se pudo abrir el depósito: no aceptó las claves."),
        ("BACKUP_STORE_BUCKET", "no-existe", "No se pudo abrir el depósito: no existe"),
        ("BACKUP_PASSWORD", "otra" * 10, "En el depósito hay algo que no se abre con esta clave."),
    ],
)
def test_a_failure_does_not_leave_a_valid_backup(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture,
    name: str,
    value: str,
    message: str,
) -> None:
    store = open_store()
    store.save("otra-copia", [b"algo"])
    before = store.inventories()
    with monkeypatch.context() as changed:
        changed.setenv(name, value)
        assert failure(capfd).startswith(f"La copia falló y no vale. {message}")
    assert store.inventories() == before


def test_the_old_ones_are_deleted_with_what_nobody_needs(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    backup.main()
    with monkeypatch.context() as changed:  # Lo que hayan dejado los otros tests.
        changed.setattr(backup, "LOCKED_DAYS", 0)
        backup.prune()
    opened = open_store()
    latest = last_inventory(opened)
    before = opened.sizes()
    for date, file in [("2020-01-05", "uno"), ("2020-02-05", "dos"), ("2020-02-06", "dos")]:
        part = f"copias/{date}T010101Z/datos.sql.gz"
        inventory = {"database": {part: ""}, "files": {f"archivos/vieja/{file} [1].pdf": {}}}
        for name in (part, *inventory["files"]):
            opened.save(name, [b"algo"])
        content = json.dumps(inventory).encode() + b"\n"
        opened.save(f"copias/{date}T010101Z/inventario.json", [content])
    capfd.readouterr()

    monkeypatch.setattr(backup, "DAYS", 1)
    monkeypatch.setattr(backup, "MONTHS", 2)
    assert " 0 viejas y 0 archivos sin uso." in backup.prune()  # Se guardaron recién.
    monkeypatch.setattr(backup, "LOCKED_DAYS", 0)
    for name in test_store.variables("BACKUP_SOURCE_", connection()):
        monkeypatch.delenv(name)  # Para borrar no hace falta llegar a Supabase.
    assert " 2 viejas y 1 archivos sin uso." in backup.prune()

    left = opened.sizes()
    assert before.keys() <= left.keys()
    assert {name for name in left if "vieja" in name} == {"archivos/vieja/dos [1].pdf"}
    assert {date[:4] for date in opened.inventories()} == {"2020", max(opened.inventories())[:4]}
    hashes = {name: file["sha256"] for name, file in latest["files"].items()} | latest["database"]
    assert opened.hashes(hashes) == hashes  # La última sigue entera.
    backup.main(["--controlar"])
    assert re.fullmatch(r"La última copia es de hace 0 horas\. .+\n", capfd.readouterr().out)


def test_a_lost_file_is_noticed(world: World, capfd: pytest.CaptureFixture) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    document = world.upload(ana, company, "perdido.txt")
    path = world.one("select storage_path from public.documents where id = %s", document)
    world.db.storage.from_(BUCKET).remove([path])
    before = open_store().inventories()
    assert "Documentos de la base sin su archivo: 1." in failure(capfd)
    assert open_store().inventories() == before


def test_a_full_store_is_noticed(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    with test_store.store(size="40k") as small:
        monkeypatch.setenv("BACKUP_STORE_ENDPOINT", small.endpoint)
        assert re.search("No se pud(o guardar|ieron copiar)", failure(capfd))
        assert open_store().inventories() == {}

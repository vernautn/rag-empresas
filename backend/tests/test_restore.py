"""Lo que la restauración se niega a hacer, con el depósito y la base simulados."""

import gzip
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest

from app.config import PRODUCTION_PROJECT
from scripts import backup_tools, restore
from scripts.backup_tools import DUMPS, ROOT

DATE = "2026-01-02T030405Z"
DEPOT = {
    "BACKUP_STORE_ENDPOINT": "https://deposito.example.com",
    "BACKUP_STORE_BUCKET": "copias",
    "BACKUP_STORE_KEY_ID": "id",
    "BACKUP_STORE_SECRET": "secreta",
    "BACKUP_PASSWORD": "secreta para cifrar las copias de prueba",
}
DESTINATION = {
    "RESTORE_DATABASE_URL": "postgresql://postgres.nuevo" + ":secreta@db.example.com:6543/postgres",
    "RESTORE_FILES_ENDPOINT": "https://nuevo.example.com/storage/v1/s3",
    "RESTORE_FILES_REGION": "region",
    "RESTORE_FILES_KEY_ID": "id",
    "RESTORE_FILES_SECRET": "secreta",
}


class FakeStore:
    def __init__(self) -> None:
        self.restored: list[str] = []
        self.saved = {
            f"copias/{DATE}/{name}.sql.gz": gzip.compress(f"-- {name}\n".encode()) for name in DUMPS
        } | {"archivos/a/1.pdf": b"uno"}
        inventory = {
            "database": {n: sha256(c).hexdigest() for n, c in self.saved.items() if "sql" in n},
            "rows": {"public.documents": 1},
            "files": {"archivos/a/1.pdf": {"size": 3, "sha256": sha256(b"uno").hexdigest()}},
        }
        self.saved[f"copias/{DATE}/inventario.json"] = json.dumps(inventory).encode()

    def require_same_password(self) -> None:
        pass

    def inventories(self) -> dict[str, str]:
        return {name.split("/")[1]: name for name in self.saved if name.endswith(".json")}

    def read(self, name: str) -> bytes:
        return self.saved[name]

    def hashes(self, names: list[str], _remote: str = "") -> dict[str, str]:
        return {n: sha256(self.saved[n]).hexdigest() for n in names if n in self.saved}

    def require_supabase_files(self) -> None:
        pass

    def restore_files(self, names: dict) -> None:
        self.restored += names


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeStore:
    for name, value in (DEPOT | DESTINATION).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(restore, "SETTINGS", tmp_path / ".env.restaurar")
    store = FakeStore()
    monkeypatch.setattr(restore, "Store", lambda *_settings: store)
    return store


@pytest.fixture
def queries(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """Lo que se le mandó a la base, que contesta que está vacía."""
    sent = []

    def psql(_supabase: object, _problem: str, *_options: str, sql: bytes) -> bytes:
        sent.append(sql)
        return b"0\n"

    monkeypatch.setattr(restore, "psql", psql)
    monkeypatch.setattr(restore, "differences", lambda *_: [])
    return sent


def failure(*arguments: str) -> str:
    with pytest.raises(SystemExit) as stopped:
        restore.main(list(arguments))
    assert isinstance(stopped.value.code, str)
    return stopped.value.code


def test_restores_the_latest_with_the_defaults_closed_first(
    store: FakeStore, queries: list[bytes], capsys: pytest.CaptureFixture
) -> None:
    restore.main([])
    _empty, load = queries
    assert load == restore.CLOSE + "".join(f"-- {name}\n" for name in DUMPS).encode()
    assert load.count(b"from anon, authenticated, service_role;") == 3
    assert store.restored == ["a/1.pdf"]
    assert capsys.readouterr().out == (
        f"Copia {DATE} restaurada y comprobada: 1 filas de 1 tablas, y 1 archivos.\n"
    )


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_the_settings_can_be_in_a_file(
    store: FakeStore, queries: list[bytes], monkeypatch: pytest.MonkeyPatch, encoding: str
) -> None:
    """Con el bloque de la guía, tal como está ahí."""
    guide = (ROOT / "docs" / "restaurar.md").read_text(encoding="utf-8")
    [block] = re.findall(r"```ini\n(.+?)```", guide, re.DOTALL)
    names = re.findall(r"^(\w+)=$", block, re.MULTILINE)
    assert set(names) == (DEPOT | DESTINATION).keys()
    for name in names:
        monkeypatch.delenv(name)
    restore.SETTINGS.write_text(block, encoding=encoding)
    assert "RESTORE" not in failure() and queries == []  # Vacío, pide primero los del depósito.
    for name, value in (DEPOT | DESTINATION).items():
        block = block.replace(f"{name}=\n", f"{name}={value}\n")
    restore.SETTINGS.write_text(block, encoding=encoding)
    restore.main([])
    assert len(queries) == 2


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RESTORE_DATABASE_URL", "postgresql://postgres.{}" + ":x@aws.pooler.supabase.com/postgres"),
        ("RESTORE_DATABASE_URL", "postgresql://postgres" + ":x@db.{}.supabase.co/postgres"),
        ("RESTORE_FILES_ENDPOINT", "https://{}.storage.supabase.co/storage/v1/s3"),
    ],
    ids=["por el pooler", "directa", "los archivos"],
)
@pytest.mark.parametrize("write", [str, str.upper, lambda p: f"%{ord(p[0]):x}{p[1:]}"])
def test_never_restores_over_production(
    store: FakeStore,
    queries: list[bytes],
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
    write: object,
) -> None:
    monkeypatch.setenv(name, value.format(write(PRODUCTION_PROJECT)))
    assert "Eso es producción" in failure()
    assert queries == [] and store.restored == []


def test_never_restores_over_other_data(
    store: FakeStore, queries: list[bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(restore, "psql", lambda *_, sql: queries.append(sql) or b" 1\n")
    assert "ya tiene datos" in failure()
    assert len(queries) == 1 and store.restored == []


@pytest.mark.parametrize("name", [*(f"copias/{DATE}/{n}.sql.gz" for n in DUMPS), "archivos/a/1.pdf"])
@pytest.mark.parametrize("change", ["alterada", "falta"])
def test_an_altered_backup_touches_nothing(
    store: FakeStore, queries: list[bytes], name: str, change: str
) -> None:
    if change == "alterada":
        store.saved[name] += b"x"
    elif "sql" in name:
        store.saved[name] = b""  # Leer uno que no está da error antes: ver los de integración.
    else:
        del store.saved[name]
    assert "La copia está incompleta o alterada. No se restauró nada." in failure()
    assert queries == [] and store.restored == []


def test_an_unknown_date_says_which_ones_there_are(store: FakeStore, queries: list[bytes]) -> None:
    assert f"No hay una copia de esa fecha. Las últimas: {DATE}." in failure("2026-01-01")
    store.saved.clear()
    assert "no hay ninguna copia que valga" in failure()
    assert queries == []


def test_with_an_empty_list_nothing_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rclone, una lista vacía le parece que son todos."""
    store = object.__new__(backup_tools.Store)
    monkeypatch.setattr(store, "_run", None, raising=False)
    assert store.hashes({}) == {}
    store.restore_files({})


def test_can_try_it_in_a_throwaway_one(
    store: FakeStore,
    queries: list[bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    supabase = restore.read_settings(restore.Supabase, "RESTORE_")
    for name in DESTINATION:
        monkeypatch.delenv(name)
    assert "RESTORE_DATABASE_URL" in failure()
    steps = []

    @contextmanager
    def throwaway() -> Iterator[restore.Supabase]:
        steps.append("crear")
        yield supabase
        steps.append("borrar")

    monkeypatch.setattr(restore, "throwaway_supabase", throwaway)
    assert "No hay una copia de esa fecha" in failure("2026-01-01", "--probar")
    assert steps == []  # Tarda un minuto: antes se fija en la copia.
    restore.main(["--probar"])
    assert steps == ["crear", "borrar"] and len(queries) == 2
    assert "restaurada y comprobada" in capsys.readouterr().out


def test_a_difference_says_not_to_use_it(
    store: FakeStore, queries: list[bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(restore, "differences", lambda *_: ["las filas", "los permisos"])
    assert "No quedó igual a la copia: las filas, los permisos. No uses esa base." in failure()


def test_permissions_ignore_everything_else() -> None:
    one = b'CREATE TABLE "a" ();\nGRANT ALL ON TABLE "a" TO "service_role";\n'
    assert restore.permissions(one) == restore.permissions(b"-- otra\n" + one)
    for extra in (
        b'GRANT ALL ON TABLE "a" TO "anon";\n',
        b'ALTER TABLE "a" ENABLE ROW LEVEL SECURITY;\n',
        b'CREATE POLICY "p" ON "a" USING (true);\n',
    ):
        assert restore.permissions(one + extra) != restore.permissions(one)


def test_the_connection_is_not_in_the_command(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(restore, "run_container", lambda *arguments: calls.append(arguments))
    for name, value in DESTINATION.items():
        monkeypatch.setenv(name, value.replace(":secreta", ":con%40arroba"))
    supabase = restore.read_settings(restore.Supabase, "RESTORE_")
    restore.psql(supabase, "Falló", sql=b"select 1")
    [(_problem, command, env, _sql)] = calls
    assert "arroba" not in " ".join(command)
    assert env["PGHOST"] == "db.example.com" and env["PGPORT"] == "6543"
    assert env["PGUSER"] == "postgres.nuevo" and env["PGPASSWORD"] == "con@arroba"

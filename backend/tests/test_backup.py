"""La copia de seguridad, con el volcado y el depósito simulados."""

import json
import sys
from collections.abc import Iterable
from datetime import datetime, timedelta
from hashlib import sha256

import pytest

from scripts import backup, backup_tools

SETTINGS = {
    "BACKUP_SOURCE_DATABASE_URL": "postgresql://ana" + ":secreta-de-la-base@db.example.com/postgres",
    "BACKUP_SOURCE_FILES_ENDPOINT": "https://origen.example.com",
    "BACKUP_SOURCE_FILES_REGION": "region",
    "BACKUP_SOURCE_FILES_KEY_ID": "id-del-origen",
    "BACKUP_SOURCE_FILES_SECRET": "secreta del origen",
    "BACKUP_STORE_ENDPOINT": "https://deposito.example.com",
    "BACKUP_STORE_BUCKET": "copias",
    "BACKUP_STORE_KEY_ID": "id-del-deposito",
    "BACKUP_STORE_SECRET": "secreta del deposito",
    "BACKUP_PASSWORD": "secreta para cifrar las copias de prueba",
}
SECRETS = [value for value in SETTINGS.values() if "secreta" in value or value.startswith("id-")]


def dumped(*documents: tuple[str, str], objects: tuple[str, ...] = ()) -> list[bytes]:
    """Un volcado con esos documentos (archivo y estado) y esos archivos subidos."""
    return [
        b"SET session_replication_role = replica;\n",
        b'COPY "public"."folders" ("id", "name") FROM stdin;\n',
        b"\\.\n",
        b'COPY "public"."documents" ("id", "status", "storage_path") FROM stdin;\n',
        *(f"{n}\t{status}\t{file}\n".encode() for n, (file, status) in enumerate(documents)),
        b"\\.\n",
        b'COPY "storage"."objects" ("bucket_id", "name", "owner") FROM stdin;\n',
        *(f"documents\t{file}\t\\N\n".encode() for file in objects),
        b"otro\tno-es-de-la-app.png\t\\N\n",
        b"\\.\n",
        b"SELECT pg_catalog.setval('\"public\".\"x_id_seq\"', 7, true);\n",
        b"RESET ALL;\n",
    ]


class FakeStore:
    def __init__(self) -> None:
        self.saved: dict[str, bytes] = {}
        self.source: list[dict[str, bytes]] = [{}]  # Lo que hay en Supabase cada vez que se mira.
        self.hashed: list[str] = []

    def require_same_password(self) -> None:
        pass

    def add_files(self) -> tuple[int, int]:
        found = self.source.pop(0) if len(self.source) > 1 else self.source[0]
        new = {f"archivos/{name}": content for name, content in found.items()}
        new = {name: content for name, content in new.items() if name not in self.saved}
        self.saved |= new
        return len(new), sum(map(len, new.values()))

    def sizes(self) -> dict[str, int]:
        return {name: len(content) for name, content in self.saved.items()}

    def hashes(self, names: list[str]) -> dict[str, str]:
        self.hashed += names
        return {name: sha256(self.saved[name]).hexdigest() for name in names}

    def read(self, name: str) -> bytes:
        return self.saved[name]

    def save(self, name: str, content: Iterable[bytes]) -> None:
        self.saved[name] = b"".join(content)

    def inventories(self) -> dict[str, str]:
        return {name.split("/")[1]: name for name in self.saved if name.endswith(".json")}

    def saved_inventories(self) -> list[dict]:
        return [json.loads(self.saved[name]) for name in sorted(self.inventories().values())]


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    store = FakeStore()
    monkeypatch.setattr(backup, "Store", lambda *_settings: store)
    monkeypatch.setattr(backup.time, "sleep", lambda _seconds: None)
    return store


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> list[list[bytes]]:
    """Los volcados de los datos, en orden. El último se repite."""
    pending: list[list[bytes]] = []

    def fake(_settings: object, options: tuple[str, ...]) -> Iterable[bytes]:
        if options != backup_tools.DATA:
            return iter([b"RESET ALL;\n"])
        return iter(pending.pop(0) if len(pending) > 1 else pending[0])

    monkeypatch.setattr(backup_tools, "_dump", fake)
    return pending


def failure(capsys: pytest.CaptureFixture) -> str:
    with pytest.raises(SystemExit) as stopped:
        backup.main()
    assert isinstance(stopped.value.code, str)  # Con un texto, el programa termina en error.
    assert capsys.readouterr() == ("", "")
    return stopped.value.code


def test_the_inventory_says_what_there_is(store: FakeStore, dump: list) -> None:
    store.source = [{"a/1.pdf": b"uno", "a/2.pdf": b"dos!"}]
    dump.append(dumped(("a/1.pdf", "ready"), ("a/2.pdf", "failed"), objects=("a/1.pdf", "a/2.pdf")))
    backup.main()

    [inventory] = store.saved_inventories()
    assert inventory["rows"] == {"public.folders": 0, "public.documents": 2, "storage.objects": 3}
    assert inventory["files"] == {
        "archivos/a/1.pdf": {"size": 3, "sha256": sha256(b"uno").hexdigest()},
        "archivos/a/2.pdf": {"size": 4, "sha256": sha256(b"dos!").hexdigest()},
    }
    assert len(inventory["database"]) == len(backup_tools.DUMPS)
    for name, digest in inventory["database"].items():
        assert digest == sha256(store.saved[name]).hexdigest()


def test_the_next_backup_only_checks_what_is_new(
    store: FakeStore, dump: list, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    store.source = [{"1.pdf": b"uno"}]
    dump.append(dumped(objects=("1.pdf",)))
    backup.main()
    first = set(store.saved)
    store.hashed.clear()

    monkeypatch.setattr(backup, "datetime", Tomorrow)
    store.source = [{"1.pdf": b"uno", "2.pdf": b"dos"}]
    dump[:] = [dumped(objects=("1.pdf", "2.pdf"))]
    backup.main()

    assert "archivos/2.pdf" in store.hashed and "archivos/1.pdf" not in store.hashed
    assert first < set(store.saved)  # Nunca borra ni reemplaza.
    assert [len(inventory["files"]) for inventory in store.saved_inventories()] == [1, 2]
    assert "2 archivos (1 agregados)" in capsys.readouterr().out


class Tomorrow(datetime):
    @classmethod
    def now(cls, tz: object = None) -> "Tomorrow":
        return super().now(tz) + timedelta(days=1)



def test_waits_for_a_file_that_was_being_uploaded(store: FakeStore, dump: list) -> None:
    store.source = [{}, {}, {"1.pdf": b"uno"}]
    dump.append(dumped(("1.pdf", "pending")))
    backup.main()
    [inventory] = store.saved_inventories()
    assert list(inventory["files"]) == ["archivos/1.pdf"]


def test_a_document_deleted_meanwhile_is_not_missing(store: FakeStore, dump: list) -> None:
    dump += [dumped(("1.pdf", "ready")), dumped()]
    backup.main()
    [inventory] = store.saved_inventories()
    assert inventory["files"] == {}


def test_without_a_file_the_backup_is_not_valid(
    store: FakeStore, dump: list, capsys: pytest.CaptureFixture
) -> None:
    dump.append(dumped(("privado.pdf", "ready"), objects=("otro-privado.pdf",)))
    assert failure(capsys) == (
        "La copia falló y no vale. Documentos de la base sin su archivo: 2."
    )
    assert store.saved_inventories() == []


def test_a_failed_document_may_not_have_a_file(store: FakeStore, dump: list) -> None:
    """Si se cortó al subirlo, nunca va a estar: no puede frenar todas las copias."""
    dump.append(dumped(("1.pdf", "failed")))
    backup.main()
    assert len(store.saved_inventories()) == 1


@pytest.mark.parametrize("lines", [[], dumped()[:4], dumped()[:-1]], ids=["nada", "tabla", "final"])
def test_an_incomplete_dump_is_not_valid(
    store: FakeStore, dump: list, capsys: pytest.CaptureFixture, lines: list[bytes]
) -> None:
    dump.append(lines)
    assert "La base llegó cortada" in failure(capsys)
    assert store.saved_inventories() == []


def test_something_saved_differently_is_not_valid(
    store: FakeStore, dump: list, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump.append(dumped())
    monkeypatch.setattr(store, "hashes", lambda names: dict.fromkeys(names, "otra"))
    assert "no es igual a lo que se leyó" in failure(capsys)
    assert store.saved_inventories() == []


def test_missing_settings_are_named_without_showing_the_others(
    store: FakeStore, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.delenv("BACKUP_STORE_BUCKET")
    monkeypatch.setenv("BACKUP_STORE_SECRET", "")  # Así llega un secreto de GitHub sin cargar.
    monkeypatch.setenv("BACKUP_PASSWORD", "corta-y-secreta")
    message = failure(capsys)
    assert "BACKUP_PASSWORD, BACKUP_STORE_BUCKET, BACKUP_STORE_SECRET." in message
    assert "secreta" not in message


def test_an_unexpected_error_does_not_show_its_message(
    store: FakeStore, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "require_same_password", lambda: {}["privado.pdf"])
    message = failure(capsys)
    assert "Error del programa: KeyError en test_backup.py:" in message
    assert "privado" not in message


@pytest.mark.parametrize(
    ("answer", "shown"),
    [
        ("privado.pdf: AccessDenied: a db.example.com", "No se pudo: no aceptó las claves."),
        ("privado.pdf: algo que no se conoce", "No se pudo: código 3."),
    ],
)
def test_what_other_programs_answer_is_not_shown(answer: str, shown: str) -> None:
    program = f"import sys; print('mitad'); print({answer!r}, file=sys.stderr); sys.exit(3)"
    with pytest.raises(backup_tools.BackupError) as error:
        with backup_tools.running("No se pudo", (sys.executable, "-c", program), {}) as process:
            process.stdout.read()
    assert str(error.value) == shown


def test_a_missing_program_is_named() -> None:
    with pytest.raises(backup_tools.BackupError, match="No se pudo: no se encontró no-existe-esto"):
        with backup_tools.running("No se pudo", ("no-existe-esto",), {}):
            pass


def test_no_password_is_visible_in_the_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los comandos los puede ver cualquier programa de la computadora."""
    commands = []

    class Recorded(backup_tools.subprocess.Popen):
        def __init__(self, command: tuple, **options: object) -> None:
            commands.append(command)
            super().__init__((sys.executable, "-c", "print('disimulada')"), **options)

    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(backup_tools.subprocess, "Popen", Recorded)
    depot = backup.read_settings(backup.Depot, "BACKUP_")
    store = backup.Store(depot, backup.read_settings(backup.Supabase, "BACKUP_SOURCE_"))
    store.read("copias/x")
    assert len(commands) == 2
    assert not [s for s in [*SECRETS, "disimulada"] if any(s in " ".join(c) for c in commands)]
    assert "RCLONE_CONFIG_CIFRADO_PASSWORD" in commands[1]

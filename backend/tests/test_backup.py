"""La copia de seguridad, con el volcado y el depósito simulados."""

import json
import sys
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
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
        self.deleted: list[set[str]] = []
        self.recent: set[str] = set()  # Lo que todavía no se puede borrar.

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

    def older_than(self, days: int) -> set[str]:
        assert days > 14
        return self.saved.keys() - self.recent

    def read_inventories(self, names: set[str]) -> list[dict]:
        return [json.loads(self.saved[name]) for name in names]

    def delete(self, names: Iterable[str]) -> None:
        self.deleted.append(set(names))
        for name in names:
            del self.saved[name]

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
    assert first < set(store.saved)  # Ni borra ni reemplaza una que haya que conservar.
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
    dump.append(dumped(("1.pdf", "failed"), ("2.pdf", "uploading")))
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


def add_backup(store: FakeStore, date: str, *files: str) -> None:
    database = f"copias/{date}/datos.sql.gz"
    store.saved |= {database: b"", **{f"archivos/{name}": b"" for name in files}}
    inventory = {"database": {database: ""}, "files": {f"archivos/{name}": {} for name in files}}
    store.saved[f"copias/{date}/inventario.json"] = json.dumps(inventory).encode()


def test_after_a_year_the_right_ones_are_left(store: FakeStore) -> None:
    """Una por día. Cada archivo nuevo dura 45 días en la empresa, y hay uno que está siempre."""
    first = datetime(2025, 1, 1, 6, 37, tzinfo=UTC)
    for day in range(500):
        files = [f"{n}.pdf" for n in range(max(0, day - 45), day + 1)]
        add_backup(store, (first + timedelta(days=day)).strftime(backup.DATE), "siempre.pdf", *files)
        backup.prune()
        for inventory in store.saved_inventories():
            assert inventory["files"].keys() | inventory["database"].keys() <= store.saved.keys()
    last = first + timedelta(days=499)  # 15 de mayo de 2026.
    days = {(last - timedelta(days=n)).strftime(backup.DATE) for n in range(30)}
    ends = "2025-06-30 2025-07-31 2025-08-31 2025-09-30 2025-10-31 2025-11-30 2025-12-31 2026-01-31"
    ends = [*ends.split(), "2026-02-28", "2026-03-31"]  # La de abril y la de mayo ya están.
    assert store.inventories().keys() == days | {f"{end}T063700Z" for end in ends}
    needed = {name for inventory in store.saved_inventories() for name in inventory["files"]}
    assert {name for name in store.saved if name.startswith("archivos/")} == needed
    assert "archivos/0.pdf" not in store.saved


def test_pruning_starts_with_the_inventories(
    store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup, "DAYS", 1)
    monkeypatch.setattr(backup, "MONTHS", 1)
    add_backup(store, "2026-01-01T063700Z", "vieja.pdf", "las-dos.pdf")
    add_backup(store, "2026-01-02T063700Z", "las-dos.pdf")
    store.saved |= {"copias/2026-01-01T010101Z/datos.sql.gz": b"a medias", "ajeno/x": b""}
    assert backup.prune() == "Quedan 1 copias. Se borraron 1 viejas y 1 archivos sin uso."
    assert store.deleted == [
        {"copias/2026-01-01T063700Z/inventario.json"},
        {
            "copias/2026-01-01T063700Z/datos.sql.gz",
            "copias/2026-01-01T010101Z/datos.sql.gz",
            "archivos/vieja.pdf",
        },
    ]
    assert "archivos/las-dos.pdf" in store.saved and "ajeno/x" in store.saved


def test_what_is_recent_is_never_deleted(
    store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El depósito puede tener bloqueado borrarlo: intentarlo daría error todos los días."""
    monkeypatch.setattr(backup, "DAYS", 1)
    monkeypatch.setattr(backup, "MONTHS", 1)
    add_backup(store, "2026-01-01T063700Z", "vieja.pdf")
    store.saved["archivos/subido-y-borrado.pdf"] = b""
    store.recent = set(store.saved)
    add_backup(store, "2026-01-02T063700Z")
    before = set(store.saved)
    assert " 0 viejas y 0 archivos" in backup.prune()
    assert store.saved.keys() == before

    store.recent.clear()
    assert " 1 viejas y 2 archivos" in backup.prune()


@pytest.mark.parametrize("lost", ["archivos/1.pdf", "copias/2026-01-01T063700Z/datos.sql.gz"])
def test_nothing_is_deleted_if_a_kept_one_is_broken(store: FakeStore, lost: str) -> None:
    add_backup(store, "2026-01-01T063700Z", "1.pdf")
    add_backup(store, "2026-01-02T063700Z")
    store.saved["archivos/sin-uso.pdf"] = b""
    del store.saved[lost]
    with pytest.raises(backup_tools.BackupError, match="No se borró nada"):
        backup.prune()
    assert store.deleted == []


def test_a_failed_prune_does_not_say_the_backup_is_bad(
    store: FakeStore, dump: list, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    dump.append(dumped())
    monkeypatch.setattr(store, "read_inventories", lambda _names: [])
    with pytest.raises(SystemExit, match="La copia quedó bien, pero no se pudieron borrar"):
        backup.main()
    assert " lista: " in capsys.readouterr().out and len(store.inventories()) == 1


def test_warns_when_the_last_backup_is_old(
    store: FakeStore, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    for name in SETTINGS:
        if name.startswith("BACKUP_SOURCE_"):  # No le hacen falta: no las recibe.
            monkeypatch.delenv(name)
    with pytest.raises(SystemExit, match="Las copias no están al día. No hay ninguna que valga."):
        backup.main(["--controlar"])
    now = datetime.now(UTC)
    add_backup(store, (now - timedelta(hours=50)).strftime(backup.DATE))
    store.saved[f"copias/{now.strftime(backup.DATE)}/datos.sql.gz"] = b"a medias"
    with pytest.raises(SystemExit, match="La última que vale es de hace 50 horas."):
        backup.main(["--controlar"])
    add_backup(store, (now - timedelta(hours=35)).strftime(backup.DATE))
    backup.main(["--controlar"])
    assert capsys.readouterr().out == "La última copia es de hace 35 horas. En total hay 2.\n"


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

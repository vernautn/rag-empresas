"""Lo que quedó a medio leer cuando se cortó el servidor. Con la base, en tests/integracion."""

import socket
from collections.abc import Iterator
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from supabase import PostgrestAPIError

from app import db as database
from app import documents
from app.ai import AIError
from tests.conftest import AUTH_A, COMPANY_A, USER_A
from tests.helpers import FakeAI, FakeSupabase

URL = f"/companies/{COMPANY_A}/documents"


@pytest.fixture
def server(client: TestClient, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Todavía apagado: se prende con `with`."""
    monkeypatch.setattr(documents, "connect", lambda _seconds: db)
    return client


def upload(client: TestClient):
    return client.post(URL, files={"file": ("a.txt", b"hola")}, headers=AUTH_A)


def interrupted(db: FakeSupabase, status: str) -> dict:
    """Un documento que nadie está leyendo, con su cupo gastado."""
    row = {"id": str(uuid4()), "company_id": COMPANY_A, "uploaded_by": USER_A, "filename": status}
    row |= {"mime_type": "text/plain", "size_bytes": 4, "storage_path": status, "status": status}
    db.used["documents"] += 1
    db.table("documents").insert(row).execute()
    return db.tables["documents"][-1]


def test_what_was_interrupted_fails_on_startup(server: TestClient, db: FakeSupabase) -> None:
    for status in ("pending", "processing", "ready"):
        interrupted(db, status)

    with server:
        listed = {d["filename"]: d for d in server.get(URL, headers=AUTH_A).json()}
        assert {name: d["status"] for name, d in listed.items()} == {
            "pending": "failed",
            "processing": "failed",
            "ready": "ready",
        }
        assert listed["processing"]["error_message"] == (
            "Se cortó la lectura porque se reinició el servidor. Borralo y volvé a subirlo."
        )
        assert db.used["documents"] == 1
        # Lo que se sube después no es de antes del reinicio.
        assert upload(server).status_code == 202
        assert db.tables["documents"][-1]["status"] == "ready"


@pytest.fixture(params=["apagada", "no contesta", "sin la función"])
def broken(
    request: pytest.FixtureRequest, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Al arrancar, la base falla."""
    if request.param == "sin la función":  # Falta aplicar la migración.

        def missing(**_: object) -> None:
            raise PostgrestAPIError({"code": "PGRST202", "message": "Could not find the function"})

        monkeypatch.setattr(db, "_rpc_fail_interrupted_documents", missing)
        monkeypatch.setattr(documents, "connect", lambda _seconds: db)
        yield
        return
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        if request.param == "no contesta":
            other.listen()
        url = f"http://127.0.0.1:{other.getsockname()[1]}"
        settings = database.get_settings().model_copy(update={"supabase_url": url})
        monkeypatch.setattr(database, "get_settings", lambda: settings)
        monkeypatch.setattr(documents, "STARTUP_SECONDS", 1)
        yield


def test_starts_even_if_the_database_fails(
    broken: None, client: TestClient, db: FakeSupabase, caplog: pytest.LogCaptureFixture
) -> None:
    stuck = interrupted(db, "processing")
    before = dict(stuck)
    started = monotonic()

    with client:
        assert monotonic() - started < 15  # Sin esperar todo lo que se espera un pedido común.
        assert "No se pudo revisar qué quedó a medio leer" in caplog.text
        assert client.get("/health").json() == {"status": "ok"}
        assert stuck == before
        # Y se puede seguir subiendo y leyendo, como siempre.
        assert upload(client).status_code == 202
        assert db.tables["documents"][-1]["status"] == "ready"
        assert db.used["documents"] == 2


# De acá para abajo, el servidor viejo sigue vivo cuando el nuevo ya dio por perdido el documento.


def restart(db: FakeSupabase) -> None:
    db.rpc("fail_interrupted_documents", {"p_message": "Se reinició"}).execute()


def assert_failed_once(db: FakeSupabase) -> None:
    """Quedó como lo dejó el servidor nuevo, y el cupo se devolvió una sola vez."""
    [document] = db.tables["documents"]
    assert (document["status"], document["error_message"]) == ("failed", "Se reinició")
    assert db.tables["document_chunks"] == []
    assert db.used["documents"] == 0


def test_a_document_given_up_while_waiting_is_not_read(
    client: TestClient, db: FakeSupabase, ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = documents.process_document

    def late(*arguments: object) -> None:
        restart(db)
        read(*arguments)

    monkeypatch.setattr(documents, "process_document", late)
    monkeypatch.setattr(ai, "embed_documents", lambda *_: pytest.fail("lo leyó"))
    assert upload(client).status_code == 202
    assert_failed_once(db)


@pytest.mark.parametrize(
    "error",
    [None, AIError("IA saturada", temporary=True), RuntimeError()],
    ids=["lee", "IA", "otro"],
)
def test_a_document_given_up_halfway_stays_failed(
    client: TestClient,
    db: FakeSupabase,
    ai: FakeAI,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception | None,
) -> None:
    embed = ai.embed_documents

    def restart_and_embed(*arguments: object) -> list:
        restart(db)
        if error:
            raise error
        return embed(*arguments)

    monkeypatch.setattr(ai, "embed_documents", restart_and_embed)
    assert upload(client).status_code == 202
    assert_failed_once(db)


def test_a_file_not_saved_gives_back_its_quota_once(
    client: TestClient, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def restart_and_fail(*_: object) -> None:
        restart(db)
        raise RuntimeError("falla simulada")

    files = SimpleNamespace(upload=restart_and_fail, remove=db._remove)
    monkeypatch.setattr(db.storage, "from_", lambda _bucket: files)
    assert upload(client).status_code == 502
    assert (db.tables["documents"], db.used["documents"]) == ([], 0)

"""Se corta el servidor mientras lee: al volver a prenderlo, nada queda "Leyendo…" para siempre."""

import os
import re
import signal
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import AIError
from app.config import BACKEND
from app.documents import INTERRUPTED, fail_interrupted
from tests.helpers import VECTOR, FakeAI
from tests.integracion.race import Pause, held, wait_until
from tests.integracion.world import Company, World


def add(world: World, company: Company, status: str, uploaded_at: str = "now") -> str:
    """Un documento que nadie está leyendo, con un fragmento y sin su archivo."""
    [(document_id,)] = world.sql.execute(
        "insert into public.documents"
        " (company_id, filename, mime_type, size_bytes, storage_path, status, created_at)"
        " values (%s, 'a.txt', 'text/plain', 1, gen_random_uuid(), %s, %s) returning id",
        (company.id, status, uploaded_at),
    )
    world.sql.execute(
        "insert into public.document_chunks"
        " (document_id, company_id, chunk_index, content, embedding)"
        " values (%s, %s, 0, 'Hola', %s::extensions.vector)",
        (document_id, company.id, str(VECTOR)),
    )
    return str(document_id)


def state(world: World, document_id: str) -> tuple:
    """Estado, mensaje y cuántos fragmentos tiene."""
    query = (
        "select status, error_message,"
        " (select count(*) from public.document_chunks where document_id = d.id)"
        " from public.documents d where id = %s"
    )
    return world.sql.execute(query, (document_id,)).fetchone()


FAILED = ("failed", INTERRUPTED, 0)


def test_each_company_gets_back_its_own_once(world: World) -> None:
    one, two, other = (world.company(world.person(name)) for name in ("ana", "eva", "ines"))
    for company in (one, two, other):
        world.use(company, "documents", 5)
        world.use(company, "questions", 5)
    interrupted = [add(world, one, "pending"), add(world, one, "processing")]
    interrupted.append(add(world, two, "processing"))
    ready = add(world, one, "ready")
    add(world, other, "ready")
    before = world.stored(other)

    for _ in range(2):  # La segunda vez ya no hay nada que devolver.
        fail_interrupted()

        assert [state(world, document) for document in interrupted] == [FAILED] * 3
        assert state(world, ready) == ("ready", None, 1)
        assert [world.used(company, "documents") for company in (one, two)] == [3, 4]
        assert [world.used(company, "questions") for company in (one, two)] == [5, 5]
        assert world.stored(other) == before


def test_two_servers_starting_at_once_give_it_back_once(world: World) -> None:
    company = world.company(world.person("ana"))
    world.use(company, "documents", 5)
    documents = [add(world, company, "processing") for _ in range(2)]

    with ThreadPoolExecutor(2) as pool:
        with held(world.sql, "company_usage", 2):  # Uno por devolver, y el otro esperándolo.
            starts = [pool.submit(fail_interrupted) for _ in range(2)]
    for start in starts:
        start.result()

    assert [state(world, document) for document in documents] == [FAILED] * 2
    assert world.used(company, "documents") == 3


def test_it_is_all_or_nothing(world: World, caplog: pytest.LogCaptureFixture) -> None:
    company = world.company(world.person("ana"))
    world.use(company, "documents", 5)
    document = add(world, company, "processing")

    with ThreadPoolExecutor(1) as pool, world.sql.transaction():
        # Llega hasta borrar los fragmentos, que es lo último, y ahí se corta.
        world.sql.execute("lock table public.document_chunks in share mode")
        start = pool.submit(fail_interrupted)
        waiting = "from pg_locks where not granted"
        assert wait_until(lambda: world.one(f"select count(*) {waiting}") == 1)
        world.sql.execute(f"select pg_cancel_backend(pid) {waiting}")
        start.result()
    assert "No se pudo revisar qué quedó a medio leer" in caplog.text
    assert state(world, document) == ("processing", None, 1)
    assert world.used(company, "documents") == 5

    fail_interrupted()
    assert state(world, document) == FAILED
    assert world.used(company, "documents") == 4


def test_it_waits_for_what_was_being_saved(world: World) -> None:
    """La base puede seguir guardando el último pedido de un servidor que ya no está."""
    company = world.company(world.person("ana"))
    document = add(world, company, "processing")

    with ThreadPoolExecutor(1) as pool:
        with world.sql.transaction():
            copy = (
                "insert into public.document_chunks"
                " (document_id, company_id, chunk_index, content, embedding)"
                " select document_id, company_id, 1, content, embedding"
                " from public.document_chunks where document_id = %s"
            )
            world.sql.execute(copy, (document,))
            start = pool.submit(fail_interrupted)
            waiting = "select count(distinct pid) from pg_locks where not granted"
            assert wait_until(lambda: world.one(waiting) == 1)
        start.result()

    assert state(world, document) == FAILED


def test_the_quota_goes_back_to_the_month_of_the_upload(world: World) -> None:
    company = world.company(world.person("ana"))
    world.use(company, "documents", 5)
    months = {"2026-09-01": 0, "2026-10-01": 3, "2026-11-01": 3}
    for month, used in months.items():
        world.sql.execute(
            "insert into public.company_usage (company_id, month, kind, used)"
            " values (%s, %s, 'documents', %s)",
            (company.id, month, used),
        )
    for uploaded_at in (
        "2026-08-15 12:00-03",  # De un mes sin nada anotado.
        "2026-09-15 12:00-03",  # De uno que ya está en cero.
        "2026-10-31 23:59-03",  # En Argentina todavía es octubre, aunque en UTC ya sea noviembre.
        "2026-11-01 00:00-03",
        "2026-11-30 23:59-03",
    ):
        add(world, company, "processing", uploaded_at)

    fail_interrupted()

    used = "select month::text, used from public.company_usage where company_id = %s and month < %s"
    stored = dict(world.sql.execute(used, (company.id, "2026-12-01")).fetchall())
    assert stored == {"2026-09-01": 0, "2026-10-01": 2, "2026-11-01": 1}
    assert world.used(company, "documents") == 5


@pytest.mark.parametrize(
    "error",
    [None, AIError("IA saturada", temporary=True), RuntimeError()],
    ids=["lee", "IA", "otro"],
)
def test_the_old_server_does_not_undo_it(
    world: World, client: TestClient, ai: FakeAI, error: Exception | None
) -> None:
    """Si siguen los dos un momento, el viejo termina de leer un documento ya dado por perdido."""
    ana = world.person("ana")
    company = world.company(ana)
    world.use(company, "documents", 5)
    reading = Pause(ai, "embed_documents", error)
    url, file = f"{company.url}/documents", {"file": ("a.txt", b"hola")}

    with ThreadPoolExecutor(1) as pool:
        upload = pool.submit(client.post, url, files=file, headers=ana.headers)
        reading.wait_for(1)
        fail_interrupted()
        reading.release()

    assert state(world, upload.result().json()["id"]) == FAILED
    assert world.used(company, "documents") == 5


def test_what_the_old_server_left_is_cleaned_on_the_next_startup(world: World) -> None:
    """Guardó fragmentos después de que otro lo diera por perdido, y se cortó sin borrarlos."""
    company = world.company(world.person("ana"))
    world.use(company, "documents", 5)
    document = add(world, company, "failed")

    fail_interrupted()

    assert state(world, document) == ("failed", None, 0)
    assert world.used(company, "documents") == 5


# De acá para abajo se prende la API de verdad, como un proceso aparte.

API = ("-m", "uvicorn", "app.main:app", "--port", "0")  # El 0 es un puerto libre cualquiera.
# La misma, pero la IA simulada avisa que le llegó un documento y no contesta nunca. Así se sabe que
# lo está leyendo, y no lo puede terminar antes de que el test la corte.
STUCK_API = """
import threading
import uvicorn
from app.simulated_ai import SimulatedAI

def never_answer(*_):
    print("LEYENDO", flush=True)
    threading.Event().wait()

SimulatedAI.embed_documents = never_answer
uvicorn.run("app.main:app", port=0)
"""


@contextmanager
def running(log: Path, *command: str) -> Iterator[httpx.Client]:
    """La API prendida, con la IA simulada. Al salir se la mata, sin dejarle terminar nada."""
    with log.open("wb") as output:
        process = subprocess.Popen(
            [sys.executable, *command],
            cwd=BACKEND,
            env=os.environ | {"SIMULATED_AI": "true"},
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # En Linux, para poder matarla junto con lo que haya abierto.
        )

    def url() -> str | None:
        found = re.search(r"running on (http://127\.0\.0\.1:\d+)", log.read_text("utf-8", "ignore"))
        return found and found[1]

    try:
        wait_until(lambda: url() or process.poll() is not None, seconds=60)
        assert url(), log.read_text("utf-8", "ignore")
        with httpx.Client(base_url=url(), timeout=30) as api:
            yield api
    finally:
        # Con sus procesos: cada archivo se abre en uno aparte. Ver app/sandbox.py.
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(30)
    with pytest.raises(httpx.ConnectError):
        httpx.get(f"{url()}/health")


def test_the_server_is_killed_while_it_reads(world: World, tmp_path: Path) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    url = f"{company.url}/documents"
    world.use(company, "documents", 5)

    def upload(api: httpx.Client, name: str, **data: str) -> str:
        files = {"file": (name, name.encode())}
        response = api.post(url, files=files, data=data, headers=ana.headers)
        assert response.status_code == 202, response.text
        return response.json()["id"]

    def statuses(api: httpx.Client) -> list[str]:
        return sorted(document["status"] for document in api.get(url, headers=ana.headers).json())

    log = tmp_path / "cortada.log"
    with running(log, "-c", STUCK_API) as api:
        documents = [upload(api, name) for name in ("a.txt", "b.txt", "c.txt")]
        # Lee dos por empresa: el tercero espera su turno.
        assert wait_until(lambda: log.read_bytes().count(b"LEYENDO") == 2, seconds=60)
        assert statuses(api) == ["pending", "processing", "processing"]
        assert world.used(company, "documents") == 8

    with running(tmp_path / "nueva.log", *API) as api:
        listed = api.get(url, headers=ana.headers).json()
        assert {document["id"] for document in listed} == set(documents)
        for document in listed:
            assert (document["status"], document["error_message"]) == ("failed", INTERRUPTED)
            assert document["can_delete"]
        assert world.used(company, "documents") == 5

        # Hace lo que dice el mensaje. La web ofrece reemplazarlo, porque se llama igual.
        for document in listed:
            upload(api, document["filename"], replaces=document["id"])
        assert wait_until(lambda: statuses(api) == ["ready"] * 3, seconds=60)
        assert world.used(company, "documents") == 8


def test_it_can_be_deleted_even_if_its_file_was_never_saved(
    world: World, client: TestClient
) -> None:
    ana = world.person("ana")
    company = world.company(ana)
    document = add(world, company, "pending")
    fail_interrupted()

    url = f"{company.url}/documents"
    [listed] = client.get(url, headers=ana.headers).json()
    assert (listed["error_message"], listed["can_delete"]) == (INTERRUPTED, True)
    assert client.delete(f"{url}/{document}", headers=ana.headers).status_code == 204
    assert client.get(url, headers=ana.headers).json() == []

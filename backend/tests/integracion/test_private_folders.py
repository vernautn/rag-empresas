"""Quien no ve una carpeta privada no se entera de que existe: ni por las listas ni por un error."""

from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import conversations
from app.files import Block, WordContent
from tests.helpers import VECTOR, FakeAI
from tests.integracion.world import WORD, Company, Person, World, answer

# Usa los dos documentos que haya: el privado y el que ve toda la empresa.
REPORT = WordContent(
    title="Informe de Marta",
    summary="Marta cobra 987654",
    blocks=[Block(type="paragraph", text="Marta cobra 987654", table=[], sources=[1, 2])],
)


@pytest.fixture
def ana(world: World) -> Person:
    return world.person("ana")


@pytest.fixture
def caro(world: World) -> Person:
    """Ve la carpeta privada."""
    return world.person("caro")


@pytest.fixture
def dani(world: World) -> Person:
    """No la ve."""
    return world.person("dani")


@pytest.fixture
def company(world: World, ana: Person, caro: Person, dani: Person) -> Company:
    return world.company(ana, caro, dani)


def names(client: TestClient, company: Company, person: Person, what: str) -> set[str]:
    rows = client.get(f"{company.url}/{what}", headers=person.headers).json()
    return {row["filename" if what == "documents" else "name"] for row in rows}


def sources(client: TestClient, company: Company, person: Person, chat: str) -> list[str]:
    url = f"{company.url}/conversations/{chat}"
    exchanges = client.get(url, headers=person.headers).json()
    return [source["filename"] for exchange in exchanges for source in exchange["sources"]]


def found(world: World, company: Company, person: Person, documents: list | None) -> list[set]:
    """Lo que devuelven las dos búsquedas de la base."""
    search = {
        "p_company_id": company.id,
        "p_user_id": person.id,
        "p_query_embedding": VECTOR,
        "p_document_ids": documents,
    }
    chunks = world.db.rpc("search_chunks", search | {"p_match_count": 50}).execute().data
    ranked = world.db.rpc("rank_visible_documents", search).execute().data
    return [{row["filename"] for row in rows} for rows in (chunks, ranked)]


def test_lists_and_searches(
    world: World,
    client: TestClient,
    ai: FakeAI,
    ana: Person,
    caro: Person,
    dani: Person,
    company: Company,
) -> None:
    folder = world.folder(ana, company, "Dirección", caro)
    secret = world.upload(ana, company, "sueldos.txt", folder)
    world.upload(ana, company, "horarios.txt")

    everything, public = {"sueldos.txt", "horarios.txt"}, {"horarios.txt"}
    for person, documents in ((ana, everything), (caro, everything), (dani, public)):
        sees = documents == everything
        assert names(client, company, person, "documents") == documents
        assert names(client, company, person, "folders") == ({"Dirección"} if sees else set())
        assert found(world, company, person, None) == [documents] * 2
        assert found(world, company, person, [secret]) == [documents - public] * 2
        # Con lo que lee la IA alcanza: de ahí salen la respuesta, las fuentes y el archivo.
        for file in (None, WORD):
            ai.file, ai.seen = file, []
            assert world.ask(person, company).status_code == 200
            assert {fragment["filename"] for fragment in ai.seen} == documents
    ai.file = None

    # Pedir ese documento a propósito contesta lo mismo que pedir uno que no existe.
    ai.seen = []
    missing = str(uuid4())
    assert answer(world.ask(dani, company, document_ids=[secret]), secret) == answer(
        world.ask(dani, company, document_ids=[missing]), missing
    )
    assert ai.seen == []


def test_only_admins_know_who_else_enters(
    world: World, client: TestClient, ana: Person, caro: Person, dani: Person, company: Company
) -> None:
    world.folder(ana, company, "Dirección", caro, dani)

    def allowed(person: Person) -> list[str]:
        [folder] = client.get(f"{company.url}/folders", headers=person.headers).json()
        return sorted(folder["user_ids"])

    assert allowed(ana) == sorted([caro.id, dani.id])
    assert allowed(caro) == []


def test_errors(
    world: World,
    client: TestClient,
    ana: Person,
    dani: Person,
    company: Company,
) -> None:
    folder = world.folder(ana, company, "Dirección")
    secret = world.upload(ana, company, "sueldos.txt", folder)
    own = world.upload(dani, company, "notas.txt")
    before = world.stored(company)

    def request(method: str, path: str, **options: object) -> httpx.Response:
        return client.request(method, company.url + path, headers=dani.headers, **options)

    file = {"files": {"file": ("a.txt", b"hola")}}
    attempts = {
        "subir": lambda id: request("POST", "/documents", data={"folder_id": id}, **file),
        "mover adentro": lambda id: request("PATCH", f"/documents/{own}", json={"folder_id": id}),
        "mover afuera": lambda id: request("PATCH", f"/documents/{id}", json={"folder_id": None}),
        "borrar": lambda id: request("DELETE", f"/documents/{id}"),
    }
    for name, attempt in attempts.items():
        hidden = secret if name in ("mover afuera", "borrar") else folder
        missing = str(uuid4())
        response = attempt(hidden)
        assert answer(response, hidden) == answer(attempt(missing), missing), name
        assert response.status_code == 404, name

    # Con las carpetas no puede hacer nada, así que tampoco sirve probar si un nombre ya está.
    data = {"restricted": False}
    for method, path in (("POST", ""), ("PUT", f"/{folder}"), ("PUT", f"/{uuid4()}")):
        taken, free = (
            answer(request(method, f"/folders{path}", json=data | {"name": name}), name)
            for name in ("Dirección", "Otra")
        )
        assert taken == free
        assert taken[0] == 403
    assert {request("DELETE", f"/folders/{id}").status_code for id in (folder, uuid4())} == {403}

    assert world.stored(company) == before  # Ni siquiera se gastó una subida.


def test_chats_of_others(
    world: World, client: TestClient, ai: FakeAI, ana: Person, dani: Person, company: Company
) -> None:
    folder = world.folder(ana, company, "Dirección")
    world.upload(ana, company, "sueldos.txt", folder)
    ai.file = WORD
    exchange = world.ask(ana, company).json()
    chat = exchange["conversation_id"]
    assert exchange["file"]

    assert client.get(f"{company.url}/conversations", headers=dani.headers).json() == []
    missing = str(uuid4())
    for method, path in (
        ("GET", ""),
        ("GET", f"/files/{exchange['id']}"),
        ("GET", f"/files/{exchange['id']}/preview"),
        ("DELETE", ""),
    ):
        hidden, never_existed = (
            answer(
                client.request(
                    method, f"{company.url}/conversations/{id}{path}", headers=dani.headers
                ),
                id,
            )
            for id in (chat, missing)
        )
        assert hidden == never_existed
        assert hidden[0] == 404
    assert answer(world.ask(dani, company, conversation_id=chat), chat) == answer(
        world.ask(dani, company, conversation_id=missing), missing
    )
    assert ai.history is None  # No alcanza con responder 404: tampoco lo leyó la IA.
    assert sources(client, company, ana, chat) == ["sueldos.txt"]


@pytest.mark.parametrize("way", ["la sacan", "la carpeta se cierra", "el documento se mueve"])
def test_losing_access_is_immediate(
    world: World,
    client: TestClient,
    ai: FakeAI,
    ana: Person,
    caro: Person,
    company: Company,
    way: str,
) -> None:
    folder = world.folder(ana, company, "Dirección", caro)
    url = f"{company.url}/folders/{folder}"
    if way == "la carpeta se cierra":
        body = {"name": "Dirección", "restricted": False}
        assert client.put(url, json=body, headers=ana.headers).status_code == 200
    # Lo subió ella, y ni así lo sigue viendo.
    where = None if way == "el documento se mueve" else folder
    document = world.upload(caro, company, "sueldos.txt", where)
    chat = world.ask(caro, company).json()["conversation_id"]
    assert sources(client, company, caro, chat) == ["sueldos.txt"]

    closed = {"name": "Dirección", "restricted": True, "user_ids": []}
    assert client.put(url, json=closed, headers=ana.headers).status_code == 200
    if way == "el documento se mueve":
        response = client.patch(
            f"{company.url}/documents/{document}", json={"folder_id": folder}, headers=ana.headers
        )
        assert response.status_code == 200

    assert names(client, company, caro, "folders") == set()
    assert names(client, company, caro, "documents") == set()
    assert found(world, company, caro, None) == [set(), set()]
    assert sources(client, company, caro, chat) == []
    ai.seen = []
    follow_up = world.ask(caro, company, conversation_id=chat, document_ids=[document])
    assert (follow_up.status_code, follow_up.json()["sources"], ai.seen) == (200, [], [])
    response = client.delete(f"{company.url}/documents/{document}", headers=caro.headers)
    assert response.status_code == 404
    assert names(client, company, ana, "documents") == {"sueldos.txt"}


@pytest.mark.parametrize("way", ["la sacan", "la carpeta se cierra", "el documento se mueve"])
def test_losing_access_hides_what_was_answered(
    world: World,
    client: TestClient,
    ai: FakeAI,
    ana: Person,
    caro: Person,
    company: Company,
    way: str,
) -> None:
    folder = world.folder(ana, company, "Dirección")
    secret = world.upload(ana, company, "sueldos.txt", folder)
    public = world.upload(ana, company, "horarios.txt")

    def set_access(sees: bool) -> None:
        if way == "el documento se mueve":
            url, body = f"/documents/{secret}", {"folder_id": None if sees else folder}
        else:
            url, body = f"/folders/{folder}", {
                "name": "Dirección",
                "restricted": not (sees and way == "la carpeta se cierra"),
                "user_ids": [caro.id] if sees and way == "la sacan" else [],
            }
        method = "PATCH" if "folder_id" in body else "PUT"
        response = client.request(method, company.url + url, json=body, headers=ana.headers)
        assert response.status_code == 200, response.text

    def reopen(person: Person, chat: str) -> list[dict]:
        url = f"{company.url}/conversations/{chat}"
        return client.get(url, headers=person.headers).json()

    def files(exchange_id: int) -> list[tuple]:
        """Lo que contesta el archivo de esa respuesta, en cada formato y en la vista previa."""
        url = f"{company.url}/conversations/{chat}/files/{exchange_id}"
        paths = [url + end for end in ("", "?format=docx", "?format=pdf", "/preview")]
        return [answer(client.get(path, headers=caro.headers), exchange_id) for path in paths]

    set_access(True)
    chat = world.ask(caro, company, document_ids=[public]).json()["conversation_id"]
    ai.file = REPORT
    exchange = world.ask(caro, company, conversation_id=chat, question="¿Cuánto cobra?").json()
    assert {source["filename"] for source in exchange["sources"]} == {"sueldos.txt", "horarios.txt"}
    admin_chat = world.ask(ana, company).json()["conversation_id"]
    ai.file = None
    before, admin_before = reopen(caro, chat), reopen(ana, admin_chat)
    assert before[1]["answer"] == admin_before[0]["answer"] == "Marta cobra 987654"
    saved = world.stored(company)

    set_access(False)
    assert reopen(caro, chat) == [
        before[0],
        {
            "id": exchange["id"],
            "question": "¿Cuánto cobra?",
            "answer": "",
            "sources": [],
            "file": None,
            "hidden": True,
            "outdated": [],
        },
    ]
    assert files(exchange["id"]) == files(2**53)
    assert {status for status, *_ in files(exchange["id"])} == {404}
    assert reopen(ana, admin_chat) == admin_before
    for table in ("conversation_exchanges", "exchange_sources", "exchange_files"):
        assert world.stored(company)[table] == saved[table]  # Se oculta, no se borra.
    world.ask(caro, company, conversation_id=chat)
    assert [e["question"] for e in ai.history] == [before[0]["question"]]
    assert "987654" not in str([ai.history, ai.answered, ai.seen])

    set_access(True)
    assert reopen(caro, chat)[:2] == before
    urls = [exchange["file"]["path"] + end for end in ("", "?format=pdf", "/preview")]
    assert [client.get(url, headers=caro.headers).status_code for url in urls] == [200] * 3
    world.ask(caro, company, conversation_id=chat)
    assert ai.history[1]["file"] == "Informe de Marta.docx"


@pytest.mark.parametrize("deleted", [None, "el chat", "el documento"])
def test_losing_access_while_the_ai_answers(
    world: World,
    client: TestClient,
    ai: FakeAI,
    ana: Person,
    caro: Person,
    company: Company,
    monkeypatch: pytest.MonkeyPatch,
    deleted: str | None,
) -> None:
    """Aunque después se borre algo, entre que se guarda y que se controla si la puede ver."""
    folder = world.folder(ana, company, "Dirección", caro)
    document = world.upload(ana, company, "sueldos.txt", folder)
    ai.file = WORD

    def build_file(*_: object) -> WordContent:
        closed = {"name": "Dirección", "restricted": True, "user_ids": []}
        url = f"{company.url}/folders/{folder}"
        assert client.put(url, json=closed, headers=ana.headers).status_code == 200
        return REPORT

    def file_link(membership: object, chat: str, *args: object) -> dict:  # Justo en el medio.
        if deleted:
            path, person = (
                (f"/conversations/{chat}", caro)
                if deleted == "el chat"
                else (f"/documents/{document}", ana)
            )
            response = client.delete(company.url + path, headers=person.headers)
            assert response.status_code == 204
        return link(membership, chat, *args)

    link = conversations.file_link
    monkeypatch.setattr(ai, "build_file", build_file)
    monkeypatch.setattr(conversations, "file_link", file_link)
    response = world.ask(caro, company)
    if deleted == "el chat":
        assert (response.status_code, "se borró" in response.json()["detail"]) == (404, True)
    else:
        assert (response.status_code, response.json()["hidden"]) == (200, True)
    assert "987654" not in response.text
    assert "sueldos.txt" not in response.text

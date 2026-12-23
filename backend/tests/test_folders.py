import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, USER_A, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_member

URL = f"/companies/{COMPANY_A}"


@pytest.fixture(autouse=True)
def member(db: FakeSupabase) -> None:
    """B es miembro común de la empresa que administra A."""
    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))


def create(client: TestClient, name: str, restricted: bool, *user_ids: str) -> dict:
    body = {"name": name, "restricted": restricted, "user_ids": list(user_ids)}
    return client.post(f"{URL}/folders", json=body, headers=AUTH_A).json()


def upload(
    client: TestClient, name: str, headers: dict = AUTH_A, folder: dict | None = None
):
    data = {"folder_id": folder["id"]} if folder else {}
    files = {"file": (name, name.encode())}
    return client.post(f"{URL}/documents", files=files, data=data, headers=headers)


def listed(client: TestClient, headers: dict) -> set[str]:
    return {d["filename"] for d in client.get(f"{URL}/documents", headers=headers).json()}


def ask(client: TestClient, headers: dict, **body) -> dict:
    response = client.post(f"{URL}/questions", json={"question": "¿?"} | body, headers=headers)
    return response.json()


def test_restricted_folders_are_hidden_everywhere(
    client: TestClient, db: FakeSupabase, ai: FakeAI
) -> None:
    folder = create(client, "Sueldos", True)
    secret = upload(client, "sueldos.txt", folder=folder).json()
    upload(client, "horarios.txt")

    assert listed(client, AUTH_A) == {"sueldos.txt", "horarios.txt"}
    assert listed(client, AUTH_B) == {"horarios.txt"}
    assert client.get(f"{URL}/folders", headers=AUTH_B).json() == []
    # Ni preguntando, ni pidiendo ese documento por su identificador.
    ask(client, AUTH_B)
    assert [f["filename"] for f in ai.seen] == ["horarios.txt"]
    ai.seen = []
    body = ask(client, AUTH_B, document_ids=[secret["id"]])
    assert (ai.seen, body["sources"]) == ([], [])
    # Responde igual que si no existiera.
    document = f"{URL}/documents/{secret['id']}"
    assert upload(client, "b.txt", AUTH_B, folder).status_code == 404
    assert client.delete(document, headers=AUTH_B).status_code == 404
    assert client.patch(document, json={"folder_id": None}, headers=AUTH_B).status_code == 404


def test_chosen_people_can_use_a_restricted_folder(client: TestClient, ai: FakeAI) -> None:
    folder = create(client, "Sueldos", True, USER_B)
    assert folder["user_ids"] == [USER_B]
    upload(client, "sueldos.txt", folder=folder)

    [seen] = client.get(f"{URL}/folders", headers=AUTH_B).json()
    assert (seen["name"], seen["user_ids"]) == ("Sueldos", [])  # No ve quién más tiene acceso.
    assert upload(client, "b.txt", AUTH_B, folder).json()["folder_id"] == folder["id"]
    assert listed(client, AUTH_B) == {"sueldos.txt", "b.txt"}

    body = {"name": "Sueldos", "restricted": True, "user_ids": []}
    client.put(f"{URL}/folders/{folder['id']}", json=body, headers=AUTH_A)
    # Tampoco conserva lo que había subido ahí.
    assert listed(client, AUTH_B) == set()


def test_saved_chats_stop_showing_what_became_restricted(client: TestClient) -> None:
    document = upload(client, "sueldos.txt").json()
    chat = f"{URL}/conversations/{ask(client, AUTH_B)['conversation_id']}"
    assert len(client.get(chat, headers=AUTH_B).json()[0]["sources"]) == 1

    folder = create(client, "Sueldos", True)
    body = {"folder_id": folder["id"]}
    moved = client.patch(f"{URL}/documents/{document['id']}", json=body, headers=AUTH_A)
    assert moved.json()["folder_id"] == folder["id"]
    assert client.get(chat, headers=AUTH_B).json()[0]["sources"] == []


def test_members_move_only_their_own_documents(client: TestClient) -> None:
    folder = create(client, "Contratos", False)
    own = upload(client, "b.txt", AUTH_B).json()["id"]
    other = upload(client, "a.txt").json()["id"]
    body = {"folder_id": folder["id"]}
    assert client.patch(f"{URL}/documents/{own}", json=body, headers=AUTH_B).status_code == 200
    assert client.patch(f"{URL}/documents/{other}", json=body, headers=AUTH_B).status_code == 403
    missing = {"folder_id": USER_A}
    assert client.patch(f"{URL}/documents/{own}", json=missing, headers=AUTH_B).status_code == 404


def test_only_admins_manage_folders(client: TestClient) -> None:
    folder = create(client, "Contratos", False)
    url, body = f"{URL}/folders/{folder['id']}", {"name": "Otra", "restricted": True}
    assert client.post(f"{URL}/folders", json=body, headers=AUTH_B).status_code == 403
    assert client.put(url, json=body, headers=AUTH_B).status_code == 403
    assert client.delete(url, headers=AUTH_B).status_code == 403


def test_folder_errors(client: TestClient) -> None:
    folder = create(client, "Contratos", False)
    upload(client, "a.txt", folder=folder)
    repeated = {"name": " contratos ", "restricted": False}
    assert client.post(f"{URL}/folders", json=repeated, headers=AUTH_A).status_code == 409
    missing = f"{URL}/folders/{USER_A}"
    assert client.put(missing, json=repeated | {"name": "B"}, headers=AUTH_A).status_code == 404

    url = f"{URL}/folders/{folder['id']}"
    response = client.delete(url, headers=AUTH_A)
    assert (response.status_code, "tiene documentos" in response.text) == (409, True)
    [document] = client.get(f"{URL}/documents", headers=AUTH_A).json()
    client.delete(f"{URL}/documents/{document['id']}", headers=AUTH_A)
    assert client.delete(url, headers=AUTH_A).status_code == 204
    assert client.get(f"{URL}/folders", headers=AUTH_A).json() == []


def test_answers_only_with_the_chosen_documents(client: TestClient, ai: FakeAI) -> None:
    upload(client, "a.txt")
    chosen = upload(client, "b.txt").json()["id"]
    chat = ask(client, AUTH_A, document_ids=[chosen])["conversation_id"]
    assert [f["filename"] for f in ai.seen] == ["b.txt"]

    [saved] = client.get(f"{URL}/conversations", headers=AUTH_A).json()
    assert saved["document_ids"] == [chosen]
    ask(client, AUTH_A, conversation_id=chat)
    assert [f["filename"] for f in ai.seen] == ["a.txt", "b.txt"]
    [saved] = client.get(f"{URL}/conversations", headers=AUTH_A).json()
    assert saved["document_ids"] is None

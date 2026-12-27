import time

import anyio
import pytest
from fastapi.testclient import TestClient

from app import documents
from app.ai import AIError
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, COMPANY_B, USER_B
from tests.helpers import FakeAI, FakeSupabase, make_image, make_member, make_pdf

URL_A = f"/companies/{COMPANY_A}/documents"


def upload(client: TestClient, name: str, content: bytes, headers: dict = AUTH_A):
    return client.post(URL_A, files={"file": (name, content)}, headers=headers)


def test_upload_pdf_stores_file_and_chunks(client: TestClient, db: FakeSupabase) -> None:
    pdf = make_pdf("Primera", "Segunda")
    response = upload(client, "../../contrato.pdf", pdf)

    assert response.status_code == 202
    body = response.json()
    assert body["filename"] == "contrato.pdf"
    assert body["status"] == "pending"
    assert "storage_path" not in body
    assert db.files == {f"{COMPANY_A}/{body['id']}.pdf": pdf}
    chunks = db.tables["document_chunks"]
    assert [(c["chunk_index"], c["page_number"], c["content"]) for c in chunks] == [
        (0, 1, "Primera"),
        (1, 2, "Segunda"),
    ]
    assert {c["company_id"] for c in chunks} == {COMPANY_A}

    listed = client.get(URL_A, headers=AUTH_A).json()
    assert [(d["id"], d["status"]) for d in listed] == [(body["id"], "ready")]


def test_requires_valid_session(client: TestClient) -> None:
    assert client.get(URL_A).status_code == 401
    bad = {"Authorization": "Bearer otro"}
    assert client.get(URL_A, headers=bad).status_code == 401


def test_other_company_cannot_read_or_upload(client: TestClient, db: FakeSupabase) -> None:
    upload(client, "a.txt", b"privado")

    assert client.get(URL_A, headers=AUTH_B).status_code == 404
    assert upload(client, "b.txt", b"hola", AUTH_B).status_code == 404
    assert client.get(f"/companies/{COMPANY_B}/documents", headers=AUTH_B).json() == []
    assert len(db.tables["documents"]) == 1


@pytest.mark.parametrize(
    ("name", "content", "status"),
    [("a.txt", b"", 422), ("a.pdf", b"no es pdf", 415), ("a.txt", b"x" * 11, 413)],
)
def test_rejects_invalid_files(
    client: TestClient,
    db: FakeSupabase,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    content: bytes,
    status: int,
) -> None:
    monkeypatch.setattr(documents, "MAX_FILE_BYTES", 10)
    assert upload(client, name, content).status_code == status
    assert db.tables["documents"] == []


def test_image_is_stored_and_transcribed(client: TestClient, db: FakeSupabase) -> None:
    image = make_image("JPEG")
    body = upload(client, "Foto.JPEG", image).json()

    assert body["mime_type"] == "image/jpeg"
    assert db.files == {f"{COMPANY_A}/{body['id']}.jpg": image}
    assert db.tables["documents"][0]["status"] == "ready"
    assert [c["content"] for c in db.tables["document_chunks"]] == ["Texto escaneado"]


def test_image_without_text_is_marked_as_failed(
    client: TestClient, db: FakeSupabase, ai: FakeAI
) -> None:
    ai.transcript = ""
    assert upload(client, "foto.png", make_image()).status_code == 202
    document = db.tables["documents"][0]
    assert document["status"] == "failed"
    assert "No se encontró texto" in document["error_message"]


def test_storage_failure_leaves_no_document(client: TestClient, db: FakeSupabase) -> None:
    db.failures.add(("storage", "upload"))
    assert upload(client, "a.txt", b"hola").status_code == 502
    assert db.tables["documents"] == []


def test_what_could_not_be_recorded_is_not_uploaded(client: TestClient, db: FakeSupabase) -> None:
    db.failures.add(("documents", "finish"))
    assert upload(client, "a.txt", b"hola").status_code == 502
    assert (db.tables["documents"], db.files, db.used["documents"]) == ([], {}, 0)


def test_a_document_being_uploaded_is_not_there_yet(
    client: TestClient, db: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen, store = [], db._upload

    def look(*arguments: object) -> None:
        document_id = db.tables["documents"][0]["id"]
        seen.append(client.get(URL_A, headers=AUTH_A).json())
        url = f"{URL_A}/{document_id}"
        seen.append(client.delete(url, headers=AUTH_A).status_code)
        seen.append(client.patch(url, json={"folder_id": None}, headers=AUTH_A).status_code)
        store(*arguments)

    monkeypatch.setattr(db, "_upload", look)
    assert upload(client, "a.txt", b"hola").json()["status"] == "pending"
    assert seen == [[], 404, 404]


def test_chunk_failure_marks_document_as_failed(
    client: TestClient, db: FakeSupabase
) -> None:
    db.failures.add(("document_chunks", "insert"))
    assert upload(client, "a.txt", b"hola").status_code == 202
    assert db.tables["documents"][0]["status"] == "failed"


def test_ai_failure_marks_document_as_failed(
    client: TestClient, db: FakeSupabase, ai: FakeAI
) -> None:
    ai.error = AIError("IA saturada", temporary=True)
    assert upload(client, "a.txt", b"hola").status_code == 202
    document = db.tables["documents"][0]
    assert (document["status"], document["error_message"]) == ("failed", "IA saturada")
    assert db.tables["document_chunks"] == []


def test_one_company_does_not_make_the_others_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []

    def slow(_supabase, _ai, document: dict) -> None:
        started.append(document["company_id"])
        time.sleep(0.2)

    async def upload_many() -> None:
        async with anyio.create_task_group() as tasks:
            for company in [COMPANY_A] * 6 + [COMPANY_B]:
                document = {"id": "", "company_id": company}
                tasks.start_soon(documents._process_in_turn, None, None, document)

    monkeypatch.setattr(documents, "process_document", slow)
    monkeypatch.setattr(documents, "find_dates", lambda *_: None)
    anyio.run(upload_many)
    assert COMPANY_B in started[:3]
    assert len(started) == 7


def test_delete_removes_file_and_document(client: TestClient, db: FakeSupabase) -> None:
    url = f"{URL_A}/{upload(client, 'a.txt', b'hola').json()['id']}"
    db.failures.add(("storage", "remove"))
    assert client.delete(url, headers=AUTH_A).status_code == 502
    assert len(db.tables["documents"]) == 1

    db.failures.clear()
    assert client.delete(url, headers=AUTH_A).status_code == 204
    assert (db.tables["documents"], db.files) == ([], {})
    assert client.delete(url, headers=AUTH_A).status_code == 404


def test_only_uploader_or_admin_can_delete(client: TestClient, db: FakeSupabase) -> None:
    from_admin = upload(client, "a.txt", b"hola").json()["id"]
    # Otra empresa: ni siquiera sabe que existe.
    other = f"/companies/{COMPANY_B}/documents/{from_admin}"
    assert client.delete(other, headers=AUTH_B).status_code == 404

    db.tables["company_members"].append(make_member(COMPANY_A, USER_B, "A", "member"))
    own = upload(client, "b.txt", b"chau", AUTH_B).json()["id"]
    listed = client.get(URL_A, headers=AUTH_B).json()
    assert {d["id"]: d["can_delete"] for d in listed} == {from_admin: False, own: True}
    assert client.delete(f"{URL_A}/{from_admin}", headers=AUTH_B).status_code == 403
    assert client.delete(f"{URL_A}/{own}", headers=AUTH_B).status_code == 204

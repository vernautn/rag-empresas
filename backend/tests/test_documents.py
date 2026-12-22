from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import documents
from app.db import get_supabase
from app.main import app
from tests.helpers import FakeSupabase, make_pdf

COMPANY_A = "10000000-0000-0000-0000-00000000000a"
COMPANY_B = "10000000-0000-0000-0000-00000000000b"
USER_A = "00000000-0000-0000-0000-00000000000a"
USER_B = "00000000-0000-0000-0000-00000000000b"
URL_A = f"/companies/{COMPANY_A}/documents"
AUTH_A = {"Authorization": "Bearer token-a"}
AUTH_B = {"Authorization": "Bearer token-b"}


@pytest.fixture
def db() -> Iterator[FakeSupabase]:
    fake = FakeSupabase(
        users={"token-a": USER_A, "token-b": USER_B},
        members=[(COMPANY_A, USER_A), (COMPANY_B, USER_B)],
    )
    app.dependency_overrides[get_supabase] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(db: FakeSupabase) -> TestClient:
    return TestClient(app)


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


def test_scanned_pdf_is_marked_as_failed(client: TestClient, db: FakeSupabase) -> None:
    assert upload(client, "escaneo.pdf", make_pdf("")).status_code == 202
    document = db.tables["documents"][0]
    assert document["status"] == "failed"
    assert "escaneo" in document["error_message"]


def test_storage_failure_leaves_no_document(client: TestClient, db: FakeSupabase) -> None:
    db.failures.add(("storage", "upload"))
    assert upload(client, "a.txt", b"hola").status_code == 502
    assert db.tables["documents"] == []


def test_chunk_failure_marks_document_as_failed(
    client: TestClient, db: FakeSupabase
) -> None:
    db.failures.add(("document_chunks", "insert"))
    assert upload(client, "a.txt", b"hola").status_code == 202
    assert db.tables["documents"][0]["status"] == "failed"

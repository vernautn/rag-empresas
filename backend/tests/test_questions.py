import pytest
from fastapi.testclient import TestClient

from app.ai import AIError
from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, COMPANY_B
from tests.helpers import FakeAI, FakeSupabase, make_pdf


def ask(client: TestClient, company: str, headers: dict, question: str = "¿Qué dice?"):
    return client.post(
        f"/companies/{company}/questions", json={"question": question}, headers=headers
    )


def upload_pdf(client: TestClient) -> None:
    files = {"file": ("contrato.pdf", make_pdf("Primera", "Segunda"))}
    client.post(f"/companies/{COMPANY_A}/documents", files=files, headers=AUTH_A)


def test_answer_includes_only_valid_sources(client: TestClient, ai: FakeAI) -> None:
    upload_pdf(client)
    ai.sources = [2, 2, 0, 99]

    body = ask(client, COMPANY_A, AUTH_A).json()

    assert body["answer"] == "Respuesta"
    assert [(s["filename"], s["page_number"], s["content"]) for s in body["sources"]] == [
        ("contrato.pdf", 2, "Segunda")
    ]


def test_never_uses_documents_from_another_company(
    client: TestClient, ai: FakeAI
) -> None:
    upload_pdf(client)

    assert ask(client, COMPANY_A, AUTH_B).status_code == 404
    response = ask(client, COMPANY_B, AUTH_B)
    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert ai.seen == []


@pytest.mark.parametrize(("temporary", "status"), [(True, 503), (False, 502)])
def test_ai_errors(
    client: TestClient, ai: FakeAI, temporary: bool, status: int
) -> None:
    ai.error = AIError("falló", temporary=temporary)
    response = ask(client, COMPANY_A, AUTH_A)
    assert (response.status_code, response.json()["detail"]) == (status, "falló")


@pytest.mark.parametrize("question", ["", "   ", "x" * 2001])
def test_rejects_invalid_questions(client: TestClient, question: str) -> None:
    assert ask(client, COMPANY_A, AUTH_A, question).status_code == 422

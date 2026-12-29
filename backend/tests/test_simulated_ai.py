"""La IA de las pruebas de punta a punta. Que solo ande en pruebas se comprueba en test_config.py."""

import inspect
from io import BytesIO
from math import sqrt

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.ai import EMBEDDING_DIMENSIONS, GeminiAI, get_ai
from app.main import app
from app.simulated_ai import SimulatedAI
from tests.conftest import AUTH_A, COMPANY_A
from tests.helpers import FakeSupabase

COMPANY = f"/companies/{COMPANY_A}"
DOCUMENTS = {
    "Horarios.txt": "La oficina abre a las 9.\nEl depósito cierra a las 17.",
    "Precios.csv": "Producto;Precio\nTornillo;125\nTuerca;90\n",
}


@pytest.fixture
def simulated(client: TestClient) -> TestClient:
    app.dependency_overrides[get_ai] = SimulatedAI
    for name, content in DOCUMENTS.items():
        files = {"file": (name, content.encode())}
        assert client.post(f"{COMPANY}/documents", files=files, headers=AUTH_A).status_code == 202
    return client


def ask(client: TestClient, question: str) -> dict:
    response = client.post(f"{COMPANY}/questions", json={"question": question}, headers=AUTH_A)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("question", "line", "source"),
    [
        ("¿A qué hora cierra el DEPOSITO?", "El depósito cierra a las 17.", "Horarios.txt"),
        ("¿Cuánto sale un tornillo?", "Tornillo | 125", "Precios.csv"),
        ("¿Cuál es el precio de la tuerca?", "Tuerca | 90", "Precios.csv"),  # Y no el encabezado.
    ],
)
def test_answers_with_what_the_document_says(
    simulated: TestClient, question: str, line: str, source: str
) -> None:
    exchange = ask(simulated, question)

    assert exchange["answer"] == f"[IA simulada] {line}"
    [cited] = exchange["sources"]
    assert cited["filename"] == source
    assert line in cited["content"]


def test_what_is_not_there_has_no_source(simulated: TestClient) -> None:
    exchange = ask(simulated, "¿Cuántos empleados trabajan?")

    assert exchange["answer"] == "[IA simulada] No encontré eso en los documentos."
    assert exchange["sources"] == []


@pytest.mark.parametrize(
    ("word", "formats"), [("Excel", ["xlsx", "pdf"]), ("Word", ["docx", "pdf"]), ("PDF", ["pdf", "docx"])]
)
def test_builds_files_with_the_documents(
    simulated: TestClient, word: str, formats: list[str]
) -> None:
    file = ask(simulated, f"Armame un {word} con los precios")["file"]

    assert file["formats"] == formats
    assert "125" in simulated.get(f"{file['path']}/preview", headers=AUTH_A).text
    if word == "Excel":
        content = simulated.get(file["path"], headers=AUTH_A).content
        rows = [row[:2] for row in load_workbook(BytesIO(content)).active.values]
        assert ("Tornillo", "125") in rows


def test_a_file_about_due_dates_has_the_confirmed_ones(
    simulated: TestClient, db: FakeSupabase
) -> None:
    question = "Armame un Excel con los vencimientos"

    def cells() -> list[str]:
        path = ask(simulated, question)["file"]["path"]
        content = simulated.get(path, headers=AUTH_A).content
        return [row[0] for row in load_workbook(BytesIO(content)).active.values][1:]

    assert "Tornillo" in cells()  # Sin ninguno, los renglones de siempre.
    due = {"due_on": "2028-01-01", "title": "Aviso", "quote": "La oficina abre a las 9."}
    document = db.tables["documents"][0]["id"]
    row = {"company_id": COMPANY_A, "document_id": document, "status": "confirmed"}
    db.tables["document_dates"] = [row | due]
    assert cells() == ["2028-01-01"]


def test_the_same_words_are_closer() -> None:
    ai = SimulatedAI()

    def similarity(one: list[float], other: list[float]) -> float:
        size = sqrt(sum(x * x for x in one) * sum(x * x for x in other))
        return sum(x * y for x, y in zip(one, other, strict=True)) / size

    question = ai.embed_query("¿Cuánto cuesta el tornillo?")
    match, other, nothing = ai.embed_documents("a.txt", ["El tornillo cuesta 125", "Vacaciones", "…"])
    assert {len(vector) for vector in (question, match, other, nothing)} == {EMBEDDING_DIMENSIONS}
    assert similarity(question, match) > max(
        similarity(question, other), similarity(question, nothing)
    )


def test_can_replace_the_real_one() -> None:
    def methods(ai: type) -> dict[str, list[str]]:
        functions = inspect.getmembers(ai, inspect.isfunction)
        return {
            name: list(inspect.signature(function).parameters)
            for name, function in functions
            if not name.startswith("_")
        }

    assert methods(SimulatedAI) == methods(GeminiAI)

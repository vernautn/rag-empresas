"""Un documento cuenta para el límite si la IA contestó algo para leerlo, aunque después falle."""

from collections.abc import Callable
from io import BytesIO
from threading import Barrier
from types import SimpleNamespace

import httpx2
import pytest
from fastapi.testclient import TestClient
from google.genai import errors
from PIL import Image
from pypdf import PdfReader

from app import documents
from app.ai import GeminiAI, get_ai
from app.main import app
from tests.conftest import AUTH_A, COMPANY_A
from tests.helpers import VECTOR, FakeAI, FakeSupabase, make_image

URL = f"/companies/{COMPANY_A}"
LARGE = Image.new("RGB", (400, 200), "white")
SCANS = make_image("PDF", save_all=True, append_images=[LARGE] * 3)  # Cuatro páginas escaneadas.
TWO_SCANS = make_image("PDF", save_all=True, append_images=[LARGE])
TWO_BATCHES = b"hola " * 12_000  # Más de 50 fragmentos y menos de 100.

GOOD = "contesta bien"
SATURATED = errors.ClientError(429, {})
DOWN = errors.ServerError(503, {})
NO_ANSWER = httpx2.ReadTimeout("venció")  # Con esa librería se conecta la de Gemini.
UNREACHABLE = httpx2.ConnectError("sin red")
TRUNCATED = SimpleNamespace(text='{"text": "Ho')
EMPTY = SimpleNamespace(text=None)
INCOMPLETE = SimpleNamespace(embeddings=[])


class Provider:
    """Los pedidos que le llegan a Gemini, en orden. El último es el que falla."""

    def __init__(self, replies: list, before_failing: Callable[[], None]) -> None:
        self.pending = iter(replies)
        self._before_failing = before_failing

    def generate_content(self, **_: object) -> SimpleNamespace:
        return self._reply(SimpleNamespace(text='{"text": "Hola"}'))

    def embed_content(self, *, contents: list, **_: object) -> SimpleNamespace:
        vector = SimpleNamespace(values=VECTOR)
        return self._reply(SimpleNamespace(embeddings=[vector] * len(contents)))

    def _reply(self, good: SimpleNamespace) -> SimpleNamespace:
        reply = next(self.pending)
        if reply is GOOD:
            return good
        self._before_failing()
        if isinstance(reply, Exception):
            raise reply
        return reply


def use(models: object) -> None:
    ai = GeminiAI(SimpleNamespace(models=models), "modelo")
    app.dependency_overrides[get_ai] = lambda: ai


def upload(client: TestClient, name: str = "a.txt", content: bytes = b"hola") -> None:
    files = {"file": (name, content)}
    assert client.post(f"{URL}/documents", files=files, headers=AUTH_A).status_code == 202


@pytest.fixture(params=[False, True], ids=["sigue", "borrado"])
def halfway(request: pytest.FixtureRequest, db: FakeSupabase) -> Callable[[], None]:
    """Lo que hace la persona mientras se lee: nada, o borrar el documento."""
    return db.tables["documents"].clear if request.param else lambda: None


def assert_failed(db: FakeSupabase, *, used: int) -> None:
    assert [d["status"] for d in db.tables["documents"]] in (["failed"], [])
    assert db.tables["document_chunks"] == []
    assert db.used["documents"] == used


@pytest.mark.parametrize(
    ("name", "content", "replies"),
    [
        ("a.pdf", SCANS, [GOOD, GOOD, GOOD, SATURATED]),
        ("a.pdf", SCANS, [GOOD, GOOD, GOOD, UNREACHABLE]),
        ("a.pdf", SCANS, [*[GOOD] * 4, DOWN]),
        ("a.png", make_image(), [GOOD, NO_ANSWER]),
        ("a.png", make_image(), [TRUNCATED]),
        ("a.png", make_image(), [EMPTY]),
        ("a.txt", TWO_BATCHES, [GOOD, DOWN]),
        ("a.txt", TWO_BATCHES, [GOOD, NO_ANSWER]),
        ("a.txt", TWO_BATCHES, [GOOD, INCOMPLETE]),
        ("a.txt", b"hola", [INCOMPLETE]),
    ],
    ids=[
        "la última página",
        "la última página, sin conexión",
        "los embeddings, con las páginas leídas",
        "los embeddings vencen, con la imagen leída",
        "respuesta cortada",
        "respuesta vacía",
        "la segunda tanda",
        "la segunda tanda vence",
        "la segunda tanda, incompleta",
        "la única tanda, incompleta",
    ],
)
def test_counts_if_the_ai_answered_something(
    client: TestClient,
    db: FakeSupabase,
    halfway: Callable,
    name: str,
    content: bytes,
    replies: list,
) -> None:
    provider = Provider(replies, halfway)
    use(provider)
    upload(client, name, content)
    assert list(provider.pending) == []  # Falló donde tenía que fallar.
    assert_failed(db, used=1)


@pytest.mark.parametrize("error", [SATURATED, DOWN, NO_ANSWER, UNREACHABLE])
@pytest.mark.parametrize(
    ("name", "content"), [("a.txt", TWO_BATCHES), ("a.png", make_image())], ids=["texto", "imagen"]
)
def test_does_not_count_if_the_ai_never_answered(
    client: TestClient,
    db: FakeSupabase,
    halfway: Callable,
    name: str,
    content: bytes,
    error: Exception,
) -> None:
    use(Provider([error], halfway))
    upload(client, name, content)
    assert_failed(db, used=0)


@pytest.mark.parametrize("text", ['{"text": "Hola"}', "no es json"], ids=["bien", "mal"])
def test_counts_what_was_answered_for_another_page(
    client: TestClient, db: FakeSupabase, text: str
) -> None:
    """Se leen varias a la vez, y el error que llega es el de la primera que falló."""
    both = Barrier(2)

    def generate_content(*, contents: list, **_: object) -> SimpleNamespace:
        both.wait(10)
        [page] = PdfReader(BytesIO(contents[0].inline_data.data)).pages
        if page.mediabox.width < 100:  # La primera.
            raise SATURATED
        return SimpleNamespace(text=text)

    use(SimpleNamespace(generate_content=generate_content))
    upload(client, "a.pdf", TWO_SCANS)
    assert "saturada" in db.tables["documents"][0]["error_message"]
    assert_failed(db, used=1)


@pytest.mark.parametrize("step", ["al separar el texto", "al guardar"])
def test_an_internal_error_after_the_ai_answered_counts(
    client: TestClient,
    db: FakeSupabase,
    ai: FakeAI,
    halfway: Callable,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    transcribe = ai.transcribe

    def transcribe_and_continue(*arguments: bytes) -> str:
        halfway()
        return transcribe(*arguments)

    monkeypatch.setattr(ai, "transcribe", transcribe_and_continue)
    if step == "al guardar":
        db.failures.add(("document_chunks", "insert"))
    else:
        monkeypatch.setattr(documents, "split_page", lambda _page: 1 / 0)
    upload(client, "a.png", make_image())
    assert_failed(db, used=1)


def test_an_internal_error_before_the_ai_answered_does_not_count(
    client: TestClient, db: FakeSupabase, halfway: Callable
) -> None:
    def download(_path: str) -> bytes:
        halfway()
        raise RuntimeError("falla simulada")

    files = SimpleNamespace(upload=db._upload, download=download)
    db.storage.from_ = lambda _bucket: files
    upload(client)
    assert_failed(db, used=0)


def test_a_question_the_ai_did_not_answer_is_given_back(
    client: TestClient, db: FakeSupabase
) -> None:
    """Lo de arriba es solo para los documentos: acá la IA contestó, pero no la pregunta."""
    use(Provider([INCOMPLETE], lambda: None))
    response = client.post(f"{URL}/questions", json={"question": "¿?"}, headers=AUTH_A)
    assert response.status_code == 502
    assert db.used["questions"] == 0

from types import SimpleNamespace

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from google.genai import errors
from pydantic import SecretStr

from app.ai import EMBEDDING_BATCH, EMBEDDING_DIMENSIONS, AIError, GeminiAI, get_ai
from app.config import NO_GEMINI_KEY
from app.main import app
from tests.conftest import AUTH_A, COMPANY_A


def make_ai(**methods) -> GeminiAI:
    return GeminiAI(SimpleNamespace(models=SimpleNamespace(**methods)), "modelo")


def raising(error: Exception):
    def method(**_kwargs):
        raise error

    return method


def test_embeds_in_batches_keeping_order() -> None:
    sent: list[list[str]] = []

    def embed_content(*, contents, **_kwargs):
        texts = [content.parts[0].text for content in contents]
        sent.append(texts)
        return SimpleNamespace(
            embeddings=[
                SimpleNamespace(values=[float(t.split()[-1])] * EMBEDDING_DIMENSIONS)
                for t in texts
            ]
        )

    count = EMBEDDING_BATCH + 1
    vectors = make_ai(embed_content=embed_content).embed_documents(
        "a.txt", [str(i) for i in range(count)]
    )

    assert [len(batch) for batch in sent] == [EMBEDDING_BATCH, 1]
    assert sent[0][0] == "title: a.txt | text: 0"
    assert [v[0] for v in vectors] == list(range(count))


def test_rejects_incomplete_embeddings() -> None:
    ai = make_ai(embed_content=lambda **_: SimpleNamespace(embeddings=[]))
    with pytest.raises(AIError):
        ai.embed_query("hola")


@pytest.mark.parametrize(
    ("error", "temporary"),
    [
        (errors.ClientError(429, {}), True),
        (errors.ServerError(503, {}), True),
        (errors.ClientError(400, {}), False),
        (httpx.ConnectError("sin red"), True),
        # Con esta se conecta la librería de Gemini, y sus errores no son los de httpx.
        (httpx2.ConnectError("sin red"), True),
        (httpx2.ReadTimeout("venció"), True),
    ],
)
def test_translates_provider_errors(error: Exception, temporary: bool) -> None:
    with pytest.raises(AIError) as caught:
        make_ai(generate_content=raising(error)).answer("hola", [])
    assert caught.value.temporary is temporary


def test_without_a_test_key_it_says_which_one_and_where(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    del app.dependency_overrides[get_ai]
    settings = SimpleNamespace(
        simulated_ai=False, gemini_api_key=SecretStr(NO_GEMINI_KEY), gemini_model="modelo"
    )
    monkeypatch.setattr("app.ai.get_settings", lambda: settings)
    get_ai.cache_clear()
    url = f"/companies/{COMPANY_A}/questions"
    response = client.post(url, json={"question": "¿?"}, headers=AUTH_A)

    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
    assert "backend/.env.pruebas" in response.json()["detail"]

    # En producción no cambia nada: contesta lo que diga Gemini.
    monkeypatch.setenv("APP_ENV", "produccion")
    assert isinstance(get_ai(), GeminiAI)
    get_ai.cache_clear()
    with pytest.raises(AIError, match=r"^La IA rechazó el pedido\.$"):
        make_ai(generate_content=raising(errors.ClientError(400, {}))).answer("hola", [])


@pytest.mark.parametrize("text", [None, "", "no es json"])
def test_rejects_invalid_answers(text: str | None) -> None:
    ai = make_ai(generate_content=lambda **_: SimpleNamespace(text=text))
    with pytest.raises(AIError):
        ai.answer("hola", [])


@pytest.mark.parametrize(
    ("text", "expected"),
    [('{"question": "¿Abre hoy?"}', "¿Abre hoy?"), ('{"question": " "}', "¿Y hoy?")],
)
def test_completes_question_or_keeps_the_original(text: str, expected: str) -> None:
    ai = make_ai(generate_content=lambda **_: SimpleNamespace(text=text))
    history = [{"question": "¿Cuándo abre?", "answer": "A las 8"}]
    assert ai.complete_question("¿Y hoy?", history) == expected


def test_transcribe_returns_text_and_rejects_truncated_output() -> None:
    ok = make_ai(generate_content=lambda **_: SimpleNamespace(text='{"text": "Hola"}'))
    assert ok.transcribe(b"imagen", "image/jpeg") == "Hola"

    cut = make_ai(generate_content=lambda **_: SimpleNamespace(text='{"text": "Ho'))
    with pytest.raises(AIError):
        cut.transcribe(b"imagen", "image/jpeg")

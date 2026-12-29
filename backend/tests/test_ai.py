import json
from datetime import date
from types import SimpleNamespace

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from google.genai import errors, types
from pydantic import SecretStr

from app.ai import EMBEDDING_BATCH, EMBEDDING_DIMENSIONS, AIError, Answer, GeminiAI, counting_tokens, get_ai
from app.config import NO_GEMINI_KEY
from app.main import app
from tests.conftest import AUTH_A, COMPANY_A
from tests.helpers import make_response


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
    ai = make_ai(generate_content=lambda **_: make_response(text))
    with pytest.raises(AIError):
        ai.answer("hola", [])


@pytest.mark.parametrize(
    ("text", "expected"),
    [('{"question": "¿Abre hoy?"}', "¿Abre hoy?"), ('{"question": " "}', "¿Y hoy?")],
)
def test_completes_question_or_keeps_the_original(text: str, expected: str) -> None:
    ai = make_ai(generate_content=lambda **_: make_response(text))
    history = [{"question": "¿Cuándo abre?", "answer": "A las 8"}]
    assert ai.complete_question("¿Y hoy?", history) == expected


def test_transcribe_returns_text_and_rejects_truncated_output() -> None:
    ok = make_ai(generate_content=lambda **_: make_response('{"text": "Hola"}'))
    assert ok.transcribe(b"imagen", "image/jpeg") == "Hola"

    cut = make_ai(generate_content=lambda **_: make_response('{"text": "Ho'))
    with pytest.raises(AIError):
        cut.transcribe(b"imagen", "image/jpeg")


def test_a_file_is_asked_with_the_due_dates_only_if_there_are() -> None:
    asked: list[dict] = []

    def generate_content(*, contents, **_kwargs):
        asked.append(json.loads(contents))
        return make_response('{"title": "A", "summary": "B", "sheets": []}')

    fragments = [{"filename": "a.txt", "page_number": None, "content": "Hola"}]
    due = {"date": "2028-01-01", "title": "Aviso", "document": "a.txt", "fragment": 1}
    for due_dates in ([due], []):
        make_ai(generate_content=generate_content).build_file(
            "Los vencimientos", fragments, "xlsx", date(2027, 1, 2), due_dates
        )
    assert (asked[0]["today"], asked[0]["due_dates"]) == ("2027-01-02", [due])
    assert asked[1].keys() == {"request", "fragments"}


def writing(*parts: str | Exception) -> GeminiAI:
    def generate_content_stream(**_kwargs):
        for part in parts:
            if isinstance(part, Exception):
                raise part
            yield make_response(part)

    return make_ai(generate_content_stream=generate_content_stream)


def test_passes_the_text_as_the_ai_writes_it() -> None:
    whole = Answer(answer='Sale "$100"\n¡Listo! 😀 \\', sources=[1], wants="answer")
    # Escapado: así las tildes y los emojis también pueden llegar partidos.
    raw = json.dumps(whole.model_dump(), ensure_ascii=True)
    for size in (1, 2, 7, len(raw)):
        shown = []
        ai = writing(*(raw[i : i + size] for i in range(0, len(raw), size)))
        assert ai.answer("¿?", [], shown.append) == whole
        assert "".join(shown) == whole.answer
        "".join(shown).encode()  # Ningún emoji partido.


def test_does_not_show_what_it_says_before_a_file() -> None:
    shown = []
    raw = '{"wants": "xlsx", "answer": "Ahora lo armo", "sources": []}'
    assert writing(raw[:50], raw[50:]).answer("¿?", [], shown.append).wants == "xlsx"
    assert shown == []


START = '{"wants": "answer", "answer": "Sale'


@pytest.mark.parametrize(
    ("parts", "counts", "expected"),
    [
        ([errors.ServerError(503, {})], False, []),
        ([START, httpx2.ReadTimeout("venció")], True, ["Sale"]),
        ([START, ' cien"'], True, ["Sale", " cien"]),  # Se cortó sin avisar.
        ([], True, []),
    ],
)
def test_an_answer_cut_halfway_is_an_error(
    parts: list, counts: bool, expected: list[str]
) -> None:
    shown = []
    with pytest.raises(AIError) as caught:
        writing(*parts).answer("¿?", [], shown.append)
    assert (caught.value.counts, shown) == (counts, expected)


SUMMARY = {"points": [{"text": f"Punto {n}", "fragment": n} for n in (1, 2, 3)]}


def test_each_point_arrives_as_soon_as_it_is_written() -> None:
    raw = json.dumps(SUMMARY)
    seen = []
    arrived = []

    def generate_content_stream(**_kwargs):
        for letter in raw:
            seen.append(letter)
            yield make_response(letter)

    for point in make_ai(generate_content_stream=generate_content_stream).summarize([]):
        arrived.append((point.text, len(seen)))
    assert [text for text, _ in arrived] == ["Punto 1", "Punto 2", "Punto 3"]
    # Cada uno, apenas empieza el siguiente. El último, al terminar.
    assert arrived[0][1] < raw.index("Punto 2") and arrived[1][1] < raw.index("Punto 3")


def test_a_comparison_says_first_what_they_are() -> None:
    change = {"kind": "added", "text": "X", "first_quote": "", "second_quote": "Y"}
    raw = json.dumps({"related": True, "overview": "Dos contratos", "changes": [change, change]})
    for size in (1, 9, len(raw)):
        parts = [raw[i : i + size] for i in range(0, len(raw), size)]
        overview, *changes = writing(*parts).compare([], [], [], [])
        assert (overview.related, overview.overview) == (True, "Dos contratos")
        assert [c.model_dump() for c in changes] == [change, change]


def test_a_reading_cut_by_its_length_is_an_error() -> None:
    whole = json.dumps(SUMMARY)
    cut = [SimpleNamespace(finish_reason=types.FinishReason.MAX_TOKENS)]
    for raw in (whole[:60], whole):  # Aunque lo que llegó se entienda.
        ai = make_ai(generate_content_stream=lambda **_: [make_response(raw, candidates=cut)])
        with pytest.raises(AIError, match="demasiado larga") as caught:
            list(ai.summarize([]))
        assert caught.value.counts


def test_counts_the_tokens_of_everything_inside() -> None:
    def used(prompt: int, answer: int, thoughts: int | None = None) -> SimpleNamespace:
        return SimpleNamespace(
            prompt_token_count=prompt, candidates_token_count=answer, thoughts_token_count=thoughts
        )

    raw = json.dumps({"wants": "answer", "answer": "Hola", "sources": []})
    ai = make_ai(
        generate_content=lambda **_: make_response(raw, usage_metadata=used(10, 2, 3)),
        # Cada pedazo trae el total hasta ahí.
        generate_content_stream=lambda **_: [
            make_response(raw[:9], usage_metadata=used(100, 1)),
            make_response(raw[9:], usage_metadata=used(100, 7)),
        ],
    )
    ai.answer("¿?", [])  # Afuera no se cuenta.
    with counting_tokens() as outside:
        ai.answer("¿?", [])
        with counting_tokens() as inside:
            ai.answer("¿?", [], lambda _: None)
    assert (outside.input, outside.output) == (10, 5)
    assert (inside.input, inside.output) == (100, 7)

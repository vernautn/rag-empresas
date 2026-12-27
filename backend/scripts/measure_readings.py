"""Mide con la IA verdadera cuánto encuentra al resumir y al comparar, con documentos inventados.

    .\\.venv\\Scripts\\python -m scripts.measure_readings [modelo]

Usa la clave de prueba de `.env.pruebas` y gasta de su cupo: unas diez lecturas largas.
"""

import os
import re
import sys
import time
from random import Random

os.environ["APP_ENV"] = "pruebas"
os.environ["SIMULATED_AI"] = "false"
if len(sys.argv) > 1:
    os.environ["GEMINI_MODEL"] = sys.argv[1]

from app.ai import AIError, counting_tokens, get_ai  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.readings import _compare, _summarize, _Writer  # noqa: E402
from app.whole_documents import WholeDocument  # noqa: E402

PAGES = 40
FILLER = (
    "Las tareas se coordinan con anticipación y cada área avisa los cambios por escrito.",
    "El orden de trabajo se revisa al comienzo de la jornada y se ajusta si hace falta.",
    "Los registros se guardan en el lugar indicado y se consultan cuando corresponde.",
    "Las reuniones se hacen en la sala principal y se resumen en una nota breve.",
    "Cada responsable informa las novedades al siguiente turno antes de retirarse.",
    "Los materiales se piden con tiempo y se controlan al recibirlos.",
    "Las consultas generales se responden por los canales habituales.",
    "El espacio se deja ordenado y las herramientas vuelven a su lugar.",
)
# Cada dato, con lo que tiene que aparecer sí o sí. {n} cambia en cada documento.
FACTS = (
    ("La empresa proveedora es Metalúrgica Quilmes {n} S.A.", "Quilmes {n}"),
    ("El monto total del contrato es de $ {n}.450.000.", "{n}.450.000"),
    ("El pago se hace dentro de los {n} días de recibida la factura.", "{n} días"),
    ("La entrega vence el {n} de marzo de 2027.", "{n} de marzo"),
    ("La multa por atraso es del {n},5 % por semana.", "{n},5"),
    ("La garantía cubre {n} meses y no incluye daños por mal uso.", "{n} meses"),
    ("El seguro tiene que cubrir al menos USD {n}.000.", "{n}.000"),
    ("Cualquiera puede rescindir avisando con {n} días hábiles.", "{n} días hábiles"),
    ("Los conflictos se resuelven en los tribunales de Rosario {n}.", "Rosario"),
    ("La cláusula de confidencialidad dura {n} años después de terminado.", "{n} años"),
)
CHANGES = (  # Cómo dice en cada versión. Vacío: no está.
    ("El alquiler mensual es de $ 310.000.", "El alquiler mensual es de $ 345.000."),
    ("El plazo es de 24 meses.", "El plazo es de 36 meses."),
    ("Se paga del 1 al 10 de cada mes.", "Se paga del 1 al 5 de cada mes."),
    ("El ajuste es cada 6 meses.", "El ajuste es cada 4 meses."),
    ("El depósito equivale a un mes.", "El depósito equivale a dos meses."),
    ("La garante es Lucía Inventada.", "La garante es Marta Imaginaria."),
    ("Se admite una mascota chica.", ""),
    ("El dueño paga el impuesto inmobiliario.", ""),
    ("", "Se prohíbe subalquilar por día."),
    ("", "La rescisión anticipada cuesta un mes y medio."),
)


def pages_of(random: Random, sentences: list[str], count: int) -> list[str]:
    """Páginas de relleno con esas frases repartidas, incluida la primera y la última."""
    pages = [random.choices(FILLER, k=30) for _ in range(count)]
    for index, sentence in enumerate(sentences):
        if sentence:
            page = pages[round(index * (count - 1) / (len(sentences) - 1))]
            page.insert(random.randrange(len(page)), sentence)
    return [" ".join(page) for page in pages]


def document(name: str, pages: list[str]) -> WholeDocument:
    fragments = [
        {
            "chunk_id": number,
            "document_id": name,
            "filename": name,
            "page_number": number,
            "content": text,
        }
        for number, text in enumerate(pages, start=1)
    ]
    return WholeDocument(name, name, fragments)


def measured(run) -> tuple[str, str]:
    """Lo que respondió, y cuánto tardó y gastó. Si está saturada, insiste."""
    for attempt in range(5):
        writer, started = _Writer(None), time.monotonic()
        try:
            with counting_tokens() as tokens:
                run(writer)
        except AIError as error:
            if not error.temporary or attempt == 4:
                return "", f"ERROR: {error}"
            time.sleep(30)
            continue
        seconds = time.monotonic() - started
        return writer.text, f"{seconds:.0f} s, {tokens.input} + {tokens.output} tokens"
    raise AssertionError


def main() -> None:
    ai = get_ai()
    random = Random(7)
    print(get_settings().gemini_model)

    found = total = invented = 0
    for index in range(5):
        numbers = random.sample(range(11, 60), len(FACTS))
        facts = [
            [part.format(n=n) for part in fact] for fact, n in zip(FACTS, numbers, strict=True)
        ]
        pages = pages_of(random, [sentence for sentence, _ in facts], PAGES)
        whole = document(f"Contrato {index}.pdf", pages)
        text, cost = measured(lambda writer: _summarize(ai, writer, whole))
        missing = [sentence for sentence, key in facts if key not in text]
        # Un número que no está en el documento es un dato inventado. El de página no cuenta.
        plain = re.sub(r"\(pág\. \d+\)", "", text)
        wrong = [n for n in re.findall(r"\d[\d.,]*\d|\d", plain) if n not in " ".join(pages)]
        found, total = found + len(facts) - len(missing), total + len(facts)
        invented += len(wrong)
        print(f"Resumen {index + 1}: {len(facts) - len(missing)} de {len(facts)} ({cost})")
        print(f"  faltan {missing}, inventados {wrong}, puntos {text.count('(pág.')}")
    print(f"RESUMIR: {found} de {total}, inventados {invented}")

    found = total = invented = 0
    for index in range(5):
        seed = random.random()
        order = random.sample(CHANGES, len(CHANGES))
        # El mismo relleno en los dos: lo único distinto son las diez diferencias.
        old, new = (
            document(f"{name} {index}.pdf", pages_of(Random(seed), [c[side] for c in order], 12))
            for side, name in enumerate(("Viejo", "Nuevo"))
        )
        text, cost = measured(lambda writer: _compare(ai, writer, old, new))
        missing = [
            change for change in order if any(side and side[:-1] not in text for side in change)
        ]
        shown = len(re.findall(r"^(?:Cambió|Se agregó|Se sacó): ", text, re.MULTILINE))
        extra = max(shown - (len(order) - len(missing)), 0)
        found, total = found + len(order) - len(missing), total + len(order)
        invented += extra
        print(f"Comparación {index + 1}: {len(order) - len(missing)} de {len(order)} ({cost})")
        print(f"  faltan {missing}, de más {extra}, sin explicar {'Además, esto' in text}")
    print(f"COMPARAR: {found} de {total}, de más {invented}")


if __name__ == "__main__":
    main()

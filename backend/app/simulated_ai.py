"""IA simulada, para las pruebas de punta a punta: contesta siempre lo mismo y no gasta cupo.

No entiende lo que lee: copia el renglón que más palabras comparte con la pregunta. Se pide con
SIMULATED_AI=true, y solo en el entorno de pruebas: ver `get_settings`.
"""

import re
import unicodedata
import zlib
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from difflib import SequenceMatcher
from itertools import zip_longest
from time import sleep

from app.ai import EMBEDDING_DIMENSIONS, Answer, Change, FoundDate, Overview, Point
from app.date_text import calculated_dates, dates_in
from app.files import Block, Column, ExcelContent, FileFormat, Row, Sheet, WordContent

WORD_SECONDS = 0.05  # Lo que tarda en escribir cada palabra, para que se vea crecer.
MARK = "[IA simulada]"  # Va en cada respuesta, para que nadie la confunda con la verdadera.
FORMATS: dict[str, FileFormat] = {
    "excel": "xlsx",
    "planilla": "xlsx",
    "word": "docx",
    "pdf": "pdf",
}


class SimulatedAI:
    """Reemplaza a `GeminiAI`, con los mismos métodos."""

    def embed_documents(self, title: str, texts: Sequence[str]) -> list[list[float]]:
        return [_vector(text) for text in texts]

    def embed_query(self, question: str) -> list[float]:
        return _vector(question)

    def complete_question(self, question: str, history: Sequence[dict]) -> str:
        return question

    def transcribe(self, content: bytes, mime_type: str) -> str:
        return f"{MARK} Acá iría el texto de la imagen."

    def answer(
        self,
        question: str,
        fragments: Sequence[dict],
        on_text: Callable[[str], None] | None = None,
    ) -> Answer:
        if asked := re.search(rf"\b({'|'.join(FORMATS)})\b", question.lower()):
            return Answer(wants=FORMATS[asked.group()], answer="", sources=[])
        if asked := re.search(r"\b(resum|compar)", question.lower()):
            wants = "summary" if asked[1] == "resum" else "comparison"
            return Answer(wants=wants, answer="", sources=[])
        words = _words(question)
        line, number = max(
            _lines(fragments), key=lambda found: len(words & _words(found[0])), default=("", 0)
        )
        found = bool(words & _words(line))
        text = f"{MARK} {line if found else 'No encontré eso en los documentos.'}"
        if on_text:
            for word in re.findall(r"\S+\s*", text):
                on_text(word)
                sleep(WORD_SECONDS)
        return Answer(wants="answer", answer=text, sources=[number] if found else [])

    def summarize(self, fragments: Sequence[dict]) -> Iterator[Point]:
        """Cómo empieza cada página o, si no tiene, cada fragmento."""
        previous = None
        for number, fragment in enumerate(fragments, start=1):
            page = fragment["page_number"]
            if page is None or page != previous:
                sleep(WORD_SECONDS)
                start = fragment["content"].splitlines()[0][:200]
                yield Point(text=f"{MARK} {start}", fragment=number)
            previous = page

    def find_dates(self, today: date, fragments: Sequence[dict]) -> list[FoundDate]:
        """Las de cada renglón que dice que algo vence."""
        return [
            FoundDate(title=f"{MARK} Vencimiento", quote=line, start_quote="", date=str(found))
            for fragment in fragments
            for line in fragment["content"].splitlines()
            if "vence" in line.lower()
            for found in sorted(calculated_dates(line) or dates_in(line))
        ]

    def compare(
        self,
        first: Sequence[dict],
        second: Sequence[dict],
        only_in_first: Sequence[str],
        only_in_second: Sequence[str],
    ) -> Iterator[Overview | Change]:
        """Renglón por renglón. Si no comparten ninguno, no tienen nada que ver."""
        before, after = (
            [line for page in pages for line in page["text"].splitlines()]
            for pages in (first, second)
        )
        related = bool(set(before) & set(after))
        yield Overview(related=related, overview=f"{MARK} Comparé los dos documentos.")
        matcher = SequenceMatcher(None, before, after, autojunk=False)
        for kind, start, end, other_start, other_end in matcher.get_opcodes():
            for old, new in zip_longest(
                before[start:end], after[other_start:other_end], fillvalue=""
            ):
                if kind != "equal":
                    sleep(WORD_SECONDS)
                    name = "changed" if old and new else "removed" if old else "added"
                    yield Change(
                        kind=name, text="Un renglón distinto.", first_quote=old, second_quote=new
                    )

    def build_file(
        self,
        request: str,
        fragments: Sequence[dict],
        file_format: FileFormat,
        today: date,
        due_dates: Sequence[dict],
    ) -> ExcelContent | WordContent:
        """Con todos los renglones de los documentos y, si se los piden, los vencimientos."""
        texts = {"title": "Archivo simulado", "summary": f"{MARK} Armé el archivo."}
        lines = _lines(fragments)
        if due_dates and "vencimiento" in request.lower():
            lines = [(f"{due['date']} | {due['title']}", due["fragment"]) for due in due_dates]
        if file_format == "xlsx":
            rows = [Row(cells=line.split(" | "), sources=[number]) for line, number in lines]
            columns = [Column(name="Contenido", type="text", total=False)]
            return ExcelContent(**texts, sheets=[Sheet(name="Datos", columns=columns, rows=rows)])
        blocks = [
            Block(type="paragraph", text=line, table=[], sources=[number]) for line, number in lines
        ]
        return WordContent(**texts, blocks=blocks)


def _lines(fragments: Sequence[dict]) -> list[tuple[str, int]]:
    """Cada renglón, con el número del fragmento de donde salió. Sin los nombres de las columnas."""
    return [
        (line, number)
        for number, fragment in enumerate(fragments, start=1)
        for line in fragment["content"].splitlines()
        if line.strip() and not line.startswith(("Hoja: ", "Columnas: "))
    ]


def _words(text: str) -> set[str]:
    """Sin tildes ni mayúsculas, y sin las cortas, que están en cualquier texto."""
    plain = unicodedata.normalize("NFD", text.lower()).encode("ascii", "ignore").decode()
    return set(re.findall(r"\w{4,}", plain))


def _vector(text: str) -> list[float]:
    """Cada palabra suma siempre en el mismo lugar: dos textos que comparten muchas quedan cerca."""
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[0] = 1.0  # Uno todo en cero no se puede comparar.
    for word in _words(text):
        vector[zlib.crc32(word.encode()) % EMBEDDING_DIMENSIONS] += 1.0
    return vector

from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from PIL import Image
from supabase import AuthApiError

from app.ai import Answer
from app.files import ExcelContent, WordContent


def make_pdf(*page_texts: str) -> bytes:
    """PDF mínimo con una línea de texto por página."""
    page_ids = [4 + 2 * i for i in range(len(page_texts))]
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_texts)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for page_id, text in zip(page_ids, page_texts):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")

    pdf = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return pdf


def make_image(
    image_format: str = "PNG", size: tuple[int, int] = (40, 20), **options
) -> bytes:
    """Imagen lisa. Con formato PDF, equivale a una página escaneada."""
    output = BytesIO()
    Image.new("RGB", size, "white").save(output, image_format, **options)
    return output.getvalue()


class FakeQuery:
    def __init__(self, db: "FakeSupabase", table: str) -> None:
        self.db, self.name = db, table
        self.action, self.payload = "select", None
        self.filters: list[tuple[str, object]] = []
        self.allowed: tuple[str, list] | None = None
        self.window: tuple[int, int] | None = None
        self.newest_first = False

    def select(self, _columns: str) -> "FakeQuery":
        return self

    def insert(self, payload) -> "FakeQuery":
        self.action, self.payload = "insert", payload
        return self

    def update(self, payload) -> "FakeQuery":
        self.action, self.payload = "update", payload
        return self

    def delete(self) -> "FakeQuery":
        self.action = "delete"
        return self

    def eq(self, column: str, value: object) -> "FakeQuery":
        self.filters.append((column, value))
        return self

    def in_(self, column: str, values: list) -> "FakeQuery":
        self.allowed = (column, values)
        return self

    def limit(self, count: int) -> "FakeQuery":
        return self.range(0, count - 1)

    def order(self, column: str, *, desc: bool = False) -> "FakeQuery":
        self.newest_first = desc and column == "id"
        return self

    def range(self, start: int, end: int) -> "FakeQuery":
        self.window = (start, end + 1)
        return self

    def execute(self) -> SimpleNamespace:
        if (self.name, self.action) in self.db.failures:
            raise RuntimeError("falla simulada")
        rows = self.db.tables[self.name]
        if self.action == "insert":
            payload = self.payload if isinstance(self.payload, list) else [self.payload]
            new = [dict(row) for row in payload]
            if self.name == "documents":
                defaults = {
                    "status": "pending",
                    "error_message": None,
                    "created_at": datetime.now(UTC).isoformat(),
                }
                new = [defaults | row for row in new]
            if self.name == "company_invitations":
                company = {"name": "Empresa"}
                new = [{"id": str(uuid4()), "companies": company} | row for row in new]
            if self.name == "exchange_files":
                for row in new:
                    exchange = self.db.tables["conversation_exchanges"][row["exchange_id"] - 1]
                    exchange["exchange_files"] = {"name": row["name"]}
                    key = "conversation_exchanges.conversation_id"
                    row[key] = exchange["conversation_id"]
            rows.extend(new)
            return SimpleNamespace(data=[dict(row) for row in new])

        found = [r for r in rows if all(r[c] == v for c, v in self.filters)]
        if self.allowed:
            column, values = self.allowed
            found = [r for r in found if r[column] in values]
        if self.action == "update":
            for row in found:
                row.update(self.payload)
        elif self.action == "delete":
            self.db.tables[self.name] = [r for r in rows if r not in found]
        else:
            if self.newest_first:
                found = found[::-1]
            if self.window:
                found = found[slice(*self.window)]
        return SimpleNamespace(data=[dict(row) for row in found])


def make_member(
    company_id: str, user_id: str, name: str, role: str = "admin"
) -> dict:
    """Fila de company_members con la empresa incluida, como la devuelve el join."""
    return {
        "company_id": company_id,
        "user_id": user_id,
        "role": role,
        "companies": {"id": company_id, "name": name},
    }


class FakeSupabase:
    """Doble en memoria con lo mínimo que usa la API."""

    def __init__(self, users: dict[str, str], members: list[tuple[str, str]]) -> None:
        self.users = users
        self.tables: dict[str, list[dict]] = {
            "company_members": [make_member(c, u, "Empresa") for c, u in members],
            "company_invitations": [],
            "documents": [],
            "document_chunks": [],
            "conversations": [],
            "conversation_exchanges": [],
            "exchange_files": [],
        }
        self.unconfirmed: set[str] = set()
        self.files: dict[str, bytes] = {}
        self.failures: set[tuple[str, str]] = set()
        self.auth = SimpleNamespace(get_user=self._get_user)
        self.storage = SimpleNamespace(
            from_=lambda _bucket: SimpleNamespace(
                upload=self._upload, remove=self._remove
            )
        )

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def rpc(self, name: str, params: dict) -> SimpleNamespace:
        if name == "create_company":
            row = make_member(str(uuid4()), params["p_user_id"], params["p_name"])
            self.tables["company_members"].append(row)
            data = [row["companies"]]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        if name == "list_company_people":
            data = [
                {
                    "user_id": m["user_id"],
                    "email": self._email(m["user_id"]),
                    "role": m["role"],
                }
                for m in self.tables["company_members"]
                if m["company_id"] == params["p_company_id"]
            ]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        if name == "accept_company_invitation":
            deleted = (
                self.table("company_invitations")
                .delete()
                .eq("id", params["p_invitation_id"])
                .eq("email", params["p_email"])
                .execute()
                .data
            )
            data = []
            for row in deleted:
                member = make_member(
                    row["company_id"], params["p_user_id"], "Empresa", "member"
                )
                self.tables["company_members"].append(member)
                data.append(member["companies"])
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        if name == "save_exchange":
            data = self._save_exchange(params)
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        ready = {d["id"]: d for d in self.tables["documents"] if d["status"] == "ready"}
        for index, chunk in enumerate(self.tables["document_chunks"]):
            chunk["id"] = index
        if name == "rank_documents":
            texts: dict[str, int] = {}
            for c in self.tables["document_chunks"]:
                if c["company_id"] == params["p_company_id"] and c["document_id"] in ready:
                    size = len(c["content"])
                    texts[c["document_id"]] = texts.get(c["document_id"], 0) + size
            data = [
                {"document_id": i, "filename": ready[i]["filename"], "char_count": n}
                for i, n in texts.items()
            ]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        assert name == "match_document_chunks"
        found = [
            {
                "chunk_id": index,
                "document_id": c["document_id"],
                "filename": ready[c["document_id"]]["filename"],
                "page_number": c["page_number"],
                "content": c["content"],
                "similarity": 1.0,
            }
            for index, c in enumerate(self.tables["document_chunks"])
            if c["company_id"] == params["p_company_id"] and c["document_id"] in ready
        ][: params["p_match_count"]]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=found))

    def _save_exchange(self, params: dict) -> list[dict]:
        conversation_id = params["p_conversation_id"]
        if conversation_id is None:
            conversation_id = str(uuid4())
            self.tables["conversations"].append(
                {
                    "id": conversation_id,
                    "company_id": params["p_company_id"],
                    "user_id": params["p_user_id"],
                    "title": params["p_question"],
                }
            )
        names = {d["id"]: d["filename"] for d in self.tables["documents"]}
        chunks = [self.tables["document_chunks"][i] for i in params["p_chunk_ids"]]
        rows = self.tables["conversation_exchanges"]
        rows.append(
            {
                "id": len(rows) + 1,
                "conversation_id": conversation_id,
                "question": params["p_question"],
                "answer": params["p_answer"],
                "exchange_sources": [
                    {
                        "position": position,
                        "document_chunks": chunk
                        | {"documents": {"filename": names[chunk["document_id"]]}},
                    }
                    for position, chunk in enumerate(chunks, start=1)
                ],
                "exchange_files": None,
            }
        )
        return [{"conversation_id": conversation_id, "exchange_id": len(rows)}]

    def _get_user(self, token: str) -> SimpleNamespace:
        if token not in self.users:
            raise AuthApiError("invalid JWT", 403, "bad_jwt")
        user_id = self.users[token]
        confirmed = None if user_id in self.unconfirmed else "2026-01-01"
        return SimpleNamespace(
            user=SimpleNamespace(
                id=user_id, email=self._email(user_id), email_confirmed_at=confirmed
            )
        )

    def _email(self, user_id: str) -> str:
        return f"{user_id[-1]}@example.com"

    def _upload(self, path: str, content: bytes, _options: dict) -> None:
        if ("storage", "upload") in self.failures:
            raise RuntimeError("falla simulada")
        self.files[path] = content

    def _remove(self, paths: list[str]) -> None:
        if ("storage", "remove") in self.failures:
            raise RuntimeError("falla simulada")
        for path in paths:
            self.files.pop(path, None)


class FakeAI:
    def __init__(self) -> None:
        self.error: Exception | None = None
        self.sources = [1]
        self.file: ExcelContent | WordContent | None = None
        self.wants_pdf = False
        self.transcript = "Texto escaneado"
        self.seen: list[dict] = []
        self.history: list[dict] | None = None
        self.embedded = self.answered = ""

    def embed_documents(self, _title: str, texts: list[str]) -> list[list[float]]:
        self._maybe_fail()
        return [[1.0, 0.0] for _ in texts]

    def transcribe(self, _content: bytes, _mime_type: str) -> str:
        self._maybe_fail()
        return self.transcript

    def complete_question(self, question: str, history: list[dict]) -> str:
        self.history = history
        return f"completa: {question}"

    def embed_query(self, question: str) -> list[float]:
        self._maybe_fail()
        self.embedded = question
        return [1.0, 0.0]

    def answer(self, question: str, fragments: list[dict]) -> Answer:
        self.answered = question
        self.seen = fragments
        file_format = "none"
        if self.file:
            file_format = "xlsx" if isinstance(self.file, ExcelContent) else "docx"
            file_format = "pdf" if self.wants_pdf else file_format
        return Answer(answer="Respuesta", sources=self.sources, file_format=file_format)

    def build_file(
        self, request: str, fragments: list[dict], _file_format: str
    ) -> ExcelContent | WordContent:
        self.answered = request
        self.seen = fragments
        return self.file

    def _maybe_fail(self) -> None:
        if self.error:
            raise self.error

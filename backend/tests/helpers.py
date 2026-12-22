from datetime import UTC, datetime
from types import SimpleNamespace

from supabase import AuthApiError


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


class FakeQuery:
    def __init__(self, db: "FakeSupabase", table: str) -> None:
        self.db, self.name = db, table
        self.action, self.payload = "select", None
        self.filters: list[tuple[str, object]] = []
        self.window: tuple[int, int] | None = None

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

    def limit(self, count: int) -> "FakeQuery":
        return self.range(0, count - 1)

    def order(self, _column: str, *, desc: bool = False) -> "FakeQuery":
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
            rows.extend(new)
            return SimpleNamespace(data=[dict(row) for row in new])

        found = [r for r in rows if all(r[c] == v for c, v in self.filters)]
        if self.action == "update":
            for row in found:
                row.update(self.payload)
        elif self.action == "delete":
            self.db.tables[self.name] = [r for r in rows if r not in found]
        elif self.window:
            found = found[slice(*self.window)]
        return SimpleNamespace(data=[dict(row) for row in found])


class FakeSupabase:
    """Doble en memoria con lo mínimo que usa la API."""

    def __init__(self, users: dict[str, str], members: list[tuple[str, str]]) -> None:
        self.users = users
        self.tables: dict[str, list[dict]] = {
            "company_members": [{"company_id": c, "user_id": u} for c, u in members],
            "documents": [],
            "document_chunks": [],
        }
        self.files: dict[str, bytes] = {}
        self.failures: set[tuple[str, str]] = set()
        self.auth = SimpleNamespace(get_user=self._get_user)
        self.storage = SimpleNamespace(
            from_=lambda _bucket: SimpleNamespace(upload=self._upload)
        )

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def _get_user(self, token: str) -> SimpleNamespace:
        if token not in self.users:
            raise AuthApiError("invalid JWT", 403, "bad_jwt")
        return SimpleNamespace(user=SimpleNamespace(id=self.users[token]))

    def _upload(self, path: str, content: bytes, _options: dict) -> None:
        if ("storage", "upload") in self.failures:
            raise RuntimeError("falla simulada")
        self.files[path] = content

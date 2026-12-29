import re
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from PIL import Image
from supabase import AuthApiError, PostgrestAPIError

from app.ai import EMBEDDING_DIMENSIONS, Answer, Change, FoundDate, Overview, Point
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


def make_response(text: str | None, **details: object) -> SimpleNamespace:
    """Lo que devuelve la librería de Gemini."""
    return SimpleNamespace(**{"text": text, "candidates": None, "usage_metadata": None} | details)


class FakeQuery:
    def __init__(self, db: "FakeSupabase", table: str) -> None:
        self.db, self.name = db, table
        self.action, self.payload = "select", None
        self.filters: list[tuple[str, object]] = []
        self.excluded: list[tuple[str, object]] = []
        self.allowed: tuple[str, list] | None = None
        self.any_of: str | None = None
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

    def neq(self, column: str, value: object) -> "FakeQuery":
        self.excluded.append((column, value))
        return self

    def is_(self, column: str, value: str) -> "FakeQuery":
        assert value == "null"
        return self.eq(column, None)

    @property
    def not_(self) -> SimpleNamespace:
        return SimpleNamespace(is_=lambda column, _null: self.neq(column, None))

    def in_(self, column: str, values: list) -> "FakeQuery":
        self.allowed = (column, values)
        return self

    def or_(self, condition: str) -> "FakeQuery":
        assert condition.startswith("folder_id.is.null")
        self.any_of = condition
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
                    "folder_id": None,
                    "status": "uploading",
                    "error_message": None,
                    "created_at": datetime.now(UTC).isoformat(),
                    "content_hash": None,
                    "replaces": None,
                    "previous_ids": [],
                    "unread_images": None,
                    "dates_status": "none",
                    "more_dates": False,
                }
                new = [defaults | row for row in new]
                for row in new:
                    replaced = row["replaces"]
                    if replaced and any(d["replaces"] == replaced for d in rows):
                        raise PostgrestAPIError({"code": "23505", "message": "repetida"})
                    if replaced and not any(d["id"] == replaced for d in rows):
                        raise PostgrestAPIError({"code": "23503", "message": "sin documento"})
            if self.name == "company_invitations":
                invited = {(row["company_id"], row["email"]) for row in rows}
                if any((row["company_id"], row["email"]) in invited for row in new):
                    raise PostgrestAPIError({"code": "23505", "message": "repetida"})
                company = {"name": "Empresa"}
                new = [{"id": str(uuid4()), "companies": company} | row for row in new]
            if self.name == "exchange_files":
                saved = {e["id"]: e for e in self.db.tables["conversation_exchanges"]}
                for row in new:
                    if row["exchange_id"] not in saved:
                        raise PostgrestAPIError({"code": "23503", "message": "sin respuesta"})
                    exchange = saved[row["exchange_id"]]
                    exchange["exchange_files"] = {"name": row["name"]}
                    row["conversation_exchanges"] = exchange
                    key = "conversation_exchanges.conversation_id"
                    row[key] = exchange["conversation_id"]
            if self.name == "document_chunks":
                new = [{"id": len(rows) + n} | row for n, row in enumerate(new)]
            if self.name == "document_dates":
                defaults = {"status": "proposed", "review_by": None, "notice_days": None}
                new = [{"id": len(rows) + n} | defaults | row for n, row in enumerate(new, 1)]
            rows.extend(new)
            return SimpleNamespace(data=[dict(row) for row in new])

        found = [r for r in rows if all(r[c] == v for c, v in self.filters)]
        found = [r for r in found if all(r[c] != v for c, v in self.excluded)]
        if self.allowed:
            column, values = self.allowed
            found = [r for r in found if r[column] in values]
        if self.any_of:
            found = [r for r in found if r["folder_id"] is None or r["folder_id"] in self.any_of]
        if self.action == "delete" and self.name == "folders":
            used = {d["folder_id"] for d in self.db.tables["documents"]}
            if any(r["id"] in used for r in found):
                raise PostgrestAPIError({"code": "23503", "message": "en uso"})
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
        "companies": {"id": company_id, "name": name, "is_demo": False},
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
            "folders": [],
            "past_documents": [],
            "files_to_delete": [],
            "ai_usage": [],
            "document_dates": [],
            "seen_dates": [],
            "company_brand": [],
        }
        self.quotas = {"questions": 500, "files": 50, "documents": 200, "readings": 30}
        self.used = dict.fromkeys(self.quotas, 0)
        self.unconfirmed: set[str] = set()
        self.visitors: set[str] = set()  # Los que entraron a la demo sin crear una cuenta.
        self.files: dict[str, bytes] = {}
        self.failures: set[tuple[str, str]] = set()
        self.auth = SimpleNamespace(get_user=self._get_user)
        self.storage = SimpleNamespace(
            from_=lambda _bucket: SimpleNamespace(
                upload=self._upload, remove=self._remove, download=self.files.__getitem__
            )
        )

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def rpc(self, name: str, params: dict) -> SimpleNamespace:
        method = getattr(self, f"_rpc_{name}", None)
        if method:
            data = method(**{key.removeprefix("p_"): value for key, value in params.items()})
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        if name == "create_company":
            row = make_member(str(uuid4()), params["p_user_id"], params["p_name"])
            members = self.tables["company_members"]
            # Todas las que administra las creó: acá nadie le da ese rol a otra persona.
            owned = [m for m in members if (m["user_id"], m["role"]) == (row["user_id"], "admin")]
            data = []
            if len(owned) < 5:
                members.append(row)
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
                data.append(member["companies"] | {"is_admin": False})
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        if name == "save_exchange":
            data = self._save_exchange(params)
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        visible = {f["id"] for f in self._rpc_visible_folders(params["p_company_id"], params["p_user_id"])}
        chosen = params["p_document_ids"]
        ready = {
            d["id"]: d
            for d in self.tables["documents"]
            if d["status"] == "ready"
            and (d["folder_id"] is None or d["folder_id"] in visible)
            and (chosen is None or d["id"] in chosen)
        }
        for index, chunk in enumerate(self.tables["document_chunks"]):
            chunk["id"] = index
        if name == "rank_visible_documents":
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
        assert name == "search_chunks"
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

    def _rpc_visible_dates(self, company_id: str, user_id: str, today: str) -> list[dict]:
        """Sin mirar carpetas ni quién confirma: eso se prueba con la base de verdad."""
        names = {d["id"]: d["filename"] for d in self.tables["documents"] if d["status"] == "ready"}
        found = [
            row | {"filename": names[row["document_id"]]}
            for row in self.tables["document_dates"]
            if row["company_id"] == company_id and row["document_id"] in names
        ]
        return sorted(found, key=lambda row: str(row["due_on"]))

    def _rpc_visible_folders(self, company_id: str, user_id: str) -> list[dict]:
        roles = {
            m["user_id"]: m["role"]
            for m in self.tables["company_members"]
            if m["company_id"] == company_id
        }
        admin = roles.get(user_id) == "admin"
        return [
            {
                "id": f["id"],
                "name": f["name"],
                "restricted": f["restricted"],
                "user_ids": f["user_ids"] if admin else [],
            }
            for f in self.tables["folders"]
            if f["company_id"] == company_id
            and user_id in roles
            and (admin or not f["restricted"] or user_id in f["user_ids"])
        ]

    def _rpc_save_folder(
        self, company_id: str, folder_id: str | None, name: str, restricted: bool, user_ids: list
    ) -> str | None:
        folders = [f for f in self.tables["folders"] if f["company_id"] == company_id]
        if any(f["name"].lower() == name.lower() and f["id"] != folder_id for f in folders):
            raise PostgrestAPIError({"code": "23505", "message": "repetida"})
        data = {"name": name, "restricted": restricted, "user_ids": user_ids if restricted else []}
        if folder_id is None:
            row = {"id": str(uuid4()), "company_id": company_id} | data
            self.tables["folders"].append(row)
            return row["id"]
        for folder in folders:
            if folder["id"] == folder_id:
                folder.update(data)
                return folder_id
        return None

    def _own(self, company_id: str, document_id: str) -> list[dict]:
        return [
            d
            for d in self.tables["documents"]
            if (d["id"], d["company_id"]) == (document_id, company_id)
            and d["status"] != "uploading"
            and d["replaces"] is None
        ]

    def _rpc_find_duplicate(
        self,
        company_id: str,
        user_id: str,
        filename: str,
        content_hash: str,
        same_name: bool,
        folder_id: str | None,
    ) -> list[dict]:
        names = {f["id"]: f["name"] for f in self._rpc_visible_folders(company_id, user_id)}
        found = [
            {
                "id": d["id"],
                "filename": d["filename"],
                "folder_name": names.get(d["folder_id"]),
                "uploaded_by": d["uploaded_by"],
                "same_content": d["content_hash"] == content_hash and d["status"] != "failed",
            }
            for d in self.tables["documents"]
            if d["company_id"] == company_id
            and d["replaces"] is None
            and d["status"] != "uploading"
            and (d["folder_id"] is None or d["folder_id"] in names)
        ]
        found = [
            d
            for d in found
            if d["same_content"]
            or (same_name and d["filename"].casefold() == filename.casefold())
        ]
        return sorted(found, key=lambda d: not d["same_content"])[:1]

    def _rpc_finish_reading(self, document_id: str, kept: list[dict] = ()) -> bool:
        if ("documents", "swap") in self.failures:
            raise RuntimeError("falla simulada")
        documents = {d["id"]: d for d in self.tables["documents"]}
        new = documents.get(document_id)
        if new is None or new["status"] != "processing":
            return False
        changes = {"status": "ready", "error_message": None}
        if new["replaces"]:
            old = documents[new["replaces"]]
            self._remember(old, replaced_by=new["id"])
            for past in self.tables["past_documents"]:
                if past["replaced_by"] == old["id"]:
                    past["replaced_by"] = new["id"]
            for chat in self.tables["conversations"]:
                chosen = chat["document_ids"] or []
                if old["id"] in chosen:
                    chat["document_ids"] = [new["id"] if i == old["id"] else i for i in chosen]
            changes |= {
                "replaces": None,
                "previous_ids": [*old["previous_ids"], old["id"]],
                "folder_id": old["folder_id"],
                "uploaded_by": old["uploaded_by"],
            }
            pages = {row["id"]: row["page_number"] for row in kept}
            for row in self.tables["document_dates"]:
                same = row["id"] in pages
                if row["document_id"] != old["id"] or row["status"] == "proposed":
                    continue
                if same or row["status"] != "dismissed":
                    row |= {"document_id": new["id"], "page_number": pages.get(row["id"])}
                    row["review_by"] = None if same else new["uploaded_by"]
                    if not same or row["status"] == "review":
                        row["status"] = "confirmed" if same else "review"
            self._drop(old)
            self.tables["files_to_delete"].append({"storage_path": old["storage_path"]})
        new.update(changes)
        return True

    def _rpc_save_brand(
        self, company_id: str, data: dict, keep_logo: bool, logo_path: str | None
    ) -> None:
        old = next((b["logo_path"] for b in self.tables["company_brand"]), None)
        if old and not keep_logo:
            self.tables["files_to_delete"].append({"storage_path": old})
        path = old if keep_logo else logo_path
        self.tables["company_brand"] = [data | {"company_id": company_id, "logo_path": path}]

    def _rpc_discard_replacement(self, company_id: str, document_id: str) -> bool:
        for d in self.tables["documents"]:
            if (d["replaces"], d["status"]) == (document_id, "failed"):
                self._drop(d)
                self.tables["files_to_delete"].append({"storage_path": d["storage_path"]})
                return True
        return False

    def _remember(self, document: dict, replaced_by: str | None = None) -> None:
        kept = {key: document[key] for key in ("id", "company_id", "filename", "folder_id")}
        self.tables["past_documents"].append(kept | {"replaced_by": replaced_by})

    def _drop(self, document: dict) -> None:
        """Con lo que la base borra en cascada."""
        id = document["id"]
        inside = ("document_chunks", "document_dates")
        for name, column in (("documents", "id"), *((name, "document_id") for name in inside)):
            self.tables[name] = [r for r in self.tables[name] if r[column] != id]
        for exchange in self.tables["conversation_exchanges"]:
            exchange["exchange_sources"] = [
                source
                for source in exchange["exchange_sources"]
                if source["document_chunks"]["document_id"] != id
            ]

    def _rpc_search_conversations(self, company_id: str, user_id: str, text: str) -> list[dict]:
        """Solo por el nombre: lo demás se prueba con la base de verdad."""
        return [
            c | {"excerpt": None}
            for c in self.tables["conversations"]
            if (c["company_id"], c["user_id"]) == (company_id, user_id)
            and text.lower() in c["title"].lower()
        ]

    def _rpc_current_documents(self, company_id: str, document_ids: list[str]) -> list[str]:
        past = {p["id"]: p["replaced_by"] for p in self.tables["past_documents"]}
        return list(dict.fromkeys(past.get(id) or id for id in document_ids))

    def _rpc_exchange_state(
        self, company_id: str, user_id: str, exchange_ids: list[int]
    ) -> list[dict]:
        folders = {f["id"] for f in self._rpc_visible_folders(company_id, user_id)}
        is_admin = any(
            m["role"] == "admin"
            for m in self.tables["company_members"]
            if (m["company_id"], m["user_id"]) == (company_id, user_id)
        )
        current = {d["id"]: d for d in self.tables["documents"]}
        past = {p["id"]: p for p in self.tables["past_documents"]}

        def sees(id: str) -> bool:
            successor = past.get(id, {}).get("replaced_by")
            document = current.get(id) or current.get(successor) or past.get(id)
            return document is not None and document["folder_id"] in {None, *folders}

        return [
            {
                "exchange_id": e["id"],
                "hidden": not is_admin and not all(map(sees, e["document_ids"])),
                "outdated": sorted(
                    {past[i]["filename"] for i in e["document_ids"] if i in past and past[i]["replaced_by"]}
                ),
            }
            for e in self.tables["conversation_exchanges"]
            if e["id"] in exchange_ids
        ]

    def _rpc_finish_upload(self, document_id: str) -> bool:
        if ("documents", "finish") in self.failures:
            raise RuntimeError("falla simulada")
        found = [
            d
            for d in self.tables["documents"]
            if (d["id"], d["status"]) == (document_id, "uploading")
        ]
        for document in found:
            document["status"] = "pending"
        return bool(found)

    def _rpc_cancel_upload(self, document_id: str) -> str | None:
        found = [
            d
            for d in self.tables["documents"]
            if d["id"] == document_id and d["status"] in ("uploading", "failed")
        ]
        self.tables["documents"] = [d for d in self.tables["documents"] if d not in found]
        return found[0]["status"] if found else None

    def _rpc_move_document(
        self, company_id: str, document_id: str, folder_id: str | None, actor_id: str
    ) -> list[dict]:
        found = self._own(company_id, document_id)
        for document in found:
            document["folder_id"] = folder_id
        return [dict(d) for d in found]

    def _rpc_delete_document(self, company_id: str, document_id: str, actor_id: str) -> bool:
        found = self._own(company_id, document_id)
        for document in found:
            for draft in [d for d in self.tables["documents"] if d["replaces"] == document_id]:
                self._drop(draft)
                self.tables["files_to_delete"].append({"storage_path": draft["storage_path"]})
            self._remember(document)
            for past in self.tables["past_documents"]:
                if past["replaced_by"] == document_id:
                    past["folder_id"] = document["folder_id"]
            self._drop(document)
        return bool(found)

    def _rpc_set_member_role(
        self, company_id: str, user_id: str, actor_id: str, role: str | None
    ) -> str:
        members = {
            m["user_id"]: m for m in self.tables["company_members"] if m["company_id"] == company_id
        }
        admins = {id for id, m in members.items() if m["role"] == "admin"}
        if actor_id not in admins and (role or actor_id != user_id):
            return "forbidden"
        if user_id not in members:
            return "missing"
        if role != "admin" and admins == {user_id}:
            return "last_admin"
        if role:
            members[user_id]["role"] = role
        else:
            self.tables["company_members"].remove(members[user_id])
        return "done"

    def _rpc_remove_member(self, company_id: str, user_id: str, actor_id: str) -> str:
        return self._rpc_set_member_role(company_id, user_id, actor_id, None)

    def _rpc_join_demo(self, user_id: str) -> bool:
        members = self.tables["company_members"]
        demo = next((m["companies"] for m in members if m["companies"]["is_demo"]), None)
        if demo and not any((m["companies"], m["user_id"]) == (demo, user_id) for m in members):
            member = make_member(demo["id"], user_id, demo["name"], "member")
            members.append(member | {"companies": demo})
        return demo is not None

    def _rpc_get_usage(self, company_id: str) -> list[dict]:
        return [
            {"plan": "Inicial", "kind": k, "used": n, "quota": self.quotas[k], "renews_on": "2027-01-01"}
            for k, n in self.used.items()
        ]

    def _rpc_use_quota(self, company_id: str, kind: str, amount: int = 1) -> list[dict]:
        remaining = max(self.quotas[kind] - self.used[kind], 0)
        allowed = remaining >= amount
        self.used[kind] += amount * allowed
        result = {"allowed": allowed, "quota": self.quotas[kind], "remaining": remaining}
        return [result | {"renews_on": "2027-01-01"}]

    def _rpc_refund_quota(self, company_id: str, kind: str, amount: int = 1) -> None:
        self.used[kind] -= amount

    def _rpc_read_whole_document(
        self,
        company_id: str,
        user_id: str,
        document_id: str,
        first_page: int | None,
        last_page: int | None,
        max_chars: int,
    ) -> list[dict]:
        folders = {f["id"] for f in self._rpc_visible_folders(company_id, user_id)}
        found = [
            d
            for d in self.tables["documents"]
            if (d["id"], d["company_id"], d["status"]) == (document_id, company_id, "ready")
            and d["folder_id"] in {None, *folders}
        ]
        if not found:
            return []
        chunks = [
            {"id": index} | {key: c[key] for key in ("document_id", "page_number", "content")}
            for index, c in enumerate(self.tables["document_chunks"])
            if c["document_id"] == document_id
        ]
        pages = [c["page_number"] for c in chunks if c["page_number"]]
        if first_page:
            chunks = [c for c in chunks if first_page <= (c["page_number"] or 0) <= last_page]
        size = sum(len(c["content"]) for c in chunks)
        row = {key: found[0][key] for key in ("filename", "created_at", "unread_images")}
        return [
            row
            | {
                "document_id": document_id,
                "page_count": max(pages, default=None),
                "char_count": size,
                "chunk_count": len(chunks),
                "chunks": chunks if size <= max_chars else None,
            }
        ]

    def _rpc_fail_interrupted_documents(self, message: str) -> int:
        found = [d for d in self.tables["documents"] if d["status"] in ("pending", "processing")]
        for document in found:
            document.update(status="failed", error_message=message)
        self.used["documents"] -= len(found)
        return len(found)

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
                    "document_ids": None,
                }
            )
        documents = {d["id"]: d for d in self.tables["documents"]}
        chunks = [self.tables["document_chunks"][i] for i in params["p_chunk_ids"]]
        rows = self.tables["conversation_exchanges"]
        rows.append(
            {
                "id": len(rows) + 1,
                "conversation_id": conversation_id,
                "question": params["p_question"],
                "answer": params["p_answer"],
                "document_ids": params["p_document_ids"],
                "exchange_documents": [{"document_id": i} for i in params["p_document_ids"]],
                "exchange_sources": [
                    {
                        "position": position,
                        "document_chunks": chunk
                        | {"documents": documents[chunk["document_id"]]},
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
                id=user_id,
                email=self._email(user_id),
                email_confirmed_at=confirmed,
                is_anonymous=user_id in self.visitors,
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


# Del tamaño que pide la base de verdad, y siempre el mismo: todo se parece a todo.
VECTOR = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)


class FakeAI:
    def __init__(self) -> None:
        self.error: Exception | None = None
        self.text = "Respuesta"
        self.sources = [1]
        self.file: ExcelContent | WordContent | None = None
        self.wants_pdf = False
        self.wants = "answer"
        self.points: list[Point] | None = None  # Si no se eligen, uno por fragmento.
        self.related, self.overview = True, "Son dos contratos."
        self.changes: list[Change] = []
        self.dates: list[FoundDate] = []
        self.seen_for_dates: list[dict] | None = None
        self.broken: Exception | None = None  # Falla después de escribir el texto.
        self.transcript = "Texto escaneado"
        self.seen: list[dict] = []
        self.due_dates: list[dict] = []
        self.history: list[dict] | None = None
        self.embedded = self.answered = ""

    def embed_documents(self, _title: str, texts: list[str]) -> list[list[float]]:
        self._maybe_fail()
        return [VECTOR for _ in texts]

    def transcribe(self, _content: bytes, _mime_type: str) -> str:
        self._maybe_fail()
        return self.transcript

    def complete_question(self, question: str, history: list[dict]) -> str:
        self.history = history
        return f"completa: {question}"

    def embed_query(self, question: str) -> list[float]:
        self._maybe_fail()
        self.embedded = question
        return VECTOR

    def answer(
        self, question: str, fragments: list[dict], on_text: Callable[[str], None] | None = None
    ) -> Answer:
        self.answered = question
        self.seen = fragments
        if on_text and not self.file and self.wants == "answer":
            for word in re.findall(r"\S+\s*", self.text):
                on_text(word)
        if self.broken:
            raise self.broken
        wants = self.wants
        if self.file:
            wants = "xlsx" if isinstance(self.file, ExcelContent) else "docx"
            wants = "pdf" if self.wants_pdf else wants
        return Answer(wants=wants, answer=self.text, sources=self.sources)

    def summarize(self, fragments: list[dict]) -> Iterator[Point]:
        self._maybe_fail()
        self.seen = fragments
        default = [Point(text=f"Punto {n}.", fragment=n) for n in range(1, len(fragments) + 1)]
        yield from default if self.points is None else self.points
        if self.broken:
            raise self.broken

    def find_dates(self, _today: date, fragments: list[dict]) -> list[FoundDate]:
        self._maybe_fail()
        self.seen_for_dates = fragments
        return self.dates

    def compare(
        self, first: list[dict], second: list[dict], *only_in_one: list[str]
    ) -> Iterator[Overview | Change]:
        self._maybe_fail()
        self.seen = [*first, *second]
        self.only_in_one = only_in_one
        yield Overview(related=self.related, overview=self.overview)
        yield from self.changes
        if self.broken:
            raise self.broken

    def build_file(
        self,
        request: str,
        fragments: list[dict],
        _file_format: str,
        _today: date,
        due_dates: list[dict],
    ) -> ExcelContent | WordContent:
        self.answered = request
        self.seen = fragments
        self.due_dates = due_dates
        return self.file

    def _maybe_fail(self) -> None:
        if self.error:
            raise self.error

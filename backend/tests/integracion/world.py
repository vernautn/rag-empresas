"""Empresas, personas y documentos inventados, creados en la base de pruebas para un solo test."""

import json
import os
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal
from uuid import uuid4

import httpx
import psycopg
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from supabase import Client, ClientOptions, create_client

from app.config import BACKEND, get_settings
from app.db import get_supabase
from app.documents import BUCKET
from app.files import Block, WordContent
from scripts.sample_data import PASSWORD
from tests.helpers import make_image

ROOT = BACKEND.parent

# Archivo que "arma" la IA, con datos del primer fragmento.
WORD = WordContent(
    title="Informe",
    summary="Listo.",
    blocks=[Block(type="paragraph", text="Hola", table=[], sources=[1])],
)


def connect() -> psycopg.Connection:
    """Conexión directa, para ver lo que la app no muestra."""
    # Las variables PG* le ganan a lo de abajo, o lo completan: podrían llevar a otra base.
    for name in [name for name in os.environ if name.upper().startswith("PG")]:
        del os.environ[name]
    config = tomllib.loads((ROOT / "supabase" / "config.toml").read_text(encoding="utf-8"))
    return psycopg.connect(
        # La misma computadora que ya controló app/config.py.
        host=httpx.URL(get_settings().supabase_url).host,
        port=config["db"]["port"],
        dbname="postgres",
        user="postgres",
        password="postgres",  # Es la de cualquier copia local de Supabase.
        connect_timeout=3,
        autocommit=True,
    )


def public_key() -> str:
    # Como en las demás claves, lo que ya está definido le gana al archivo.
    keys = dotenv_values(ROOT / "frontend" / ".env.pruebas") | os.environ
    return keys["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]


@lru_cache
def _http() -> httpx.Client:
    """Una sola para todas las personas: preparar cada una tarda más de un segundo."""
    return httpx.Client(timeout=30)


def web_client() -> Client:
    """Se conecta como lo hace la web: con la clave pública."""
    options = ClientOptions(auto_refresh_token=False, persist_session=False, httpx_client=_http())
    return create_client(get_settings().supabase_url, public_key(), options)


@dataclass(frozen=True)
class Person:
    id: str
    email: str
    web: Client  # Con su sesión abierta.
    headers: dict[str, str]


@dataclass(frozen=True)
class Company:
    id: str

    @property
    def url(self) -> str:
        return f"/companies/{self.id}"


class World:
    """Al salir borra todo lo que creó, aunque el test haya fallado."""

    def __init__(self, client: TestClient, sql: psycopg.Connection) -> None:
        self.client, self.sql, self.db = client, sql, get_supabase()
        # Va en cada nombre y correo: no se cruza con otro test y sirve para encontrar qué borrar.
        self.tag = f"prueba-{uuid4().hex[:16]}"

    def __enter__(self) -> "World":
        return self

    def __exit__(self, *_: object) -> None:
        self.clean()

    def person(self, name: str) -> Person:
        email = f"{name}.{self.tag}@example.com"
        user = {"email": email, "password": PASSWORD, "email_confirm": True}
        user_id = self.db.auth.admin.create_user(user).user.id
        web = web_client()
        login = web.auth.sign_in_with_password({"email": email, "password": PASSWORD})
        headers = {"Authorization": f"Bearer {login.session.access_token}"}
        return Person(user_id, email, web, headers)

    def company(self, admin: Person, *members: Person) -> Company:
        response = self.client.post("/companies", json={"name": self.tag}, headers=admin.headers)
        assert response.status_code == 201, response.text
        company = Company(response.json()["id"])
        for member in members:
            self.join(company, member)
        return company

    def join(self, company: Company, person: Person, role: str = "member") -> None:
        self.sql.execute(
            "insert into public.company_members (company_id, user_id, role) values (%s, %s, %s)",
            (company.id, person.id, role),
        )

    def folder(self, admin: Person, company: Company, name: str, *allowed: Person) -> str:
        """Carpeta privada, que ven solo los administradores y esas personas."""
        body = {"name": name, "restricted": True, "user_ids": [person.id for person in allowed]}
        response = self.client.post(f"{company.url}/folders", json=body, headers=admin.headers)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def upload(
        self, person: Person, company: Company, filename: str, folder_id: str | None = None
    ) -> str:
        """Al volver ya está leído: el cliente de prueba espera a que termine todo."""
        response = self.client.post(
            f"{company.url}/documents",
            files={"file": (filename, f"Contenido de {filename}".encode())},
            data={"folder_id": folder_id} if folder_id else {},
            headers=person.headers,
        )
        assert response.status_code == 202, response.text
        document_id = response.json()["id"]
        status = self.one("select status from public.documents where id = %s", document_id)
        assert status == "ready"
        return document_id

    def brand(
        self,
        admin: Person,
        company: Company,
        name: str,
        logo: Literal["nuevo", "el que está", "ninguno"] = "nuevo",
    ) -> None:
        """Lo que llevan los archivos de la empresa."""
        response = self.client.put(
            f"{company.url}/brand",
            data={"legal_name": name, "remove_logo": logo == "ninguno"},
            files={"logo": ("logo.png", make_image())} if logo == "nuevo" else {"-": (None, "")},
            headers=admin.headers,
        )
        assert response.status_code == 204, response.text

    def ask(self, person: Person, company: Company, **body: object) -> httpx.Response:
        return self.client.post(
            f"{company.url}/questions", json={"question": "¿?"} | body, headers=person.headers
        )

    def limit(self, company: Company, kind: str, quota: int, used: int) -> None:
        """Pasa la empresa a un plan propio, con ese límite y ese uso en el mes."""
        kinds = ("questions", "files", "documents", "readings")
        quotas = dict.fromkeys(kinds, 1000) | {kind: quota}
        self.sql.execute(
            "insert into public.plans"
            " (id, name, monthly_questions, monthly_files, monthly_documents, monthly_readings)"
            " values (%s, 'Prueba', %s, %s, %s, %s)",
            (self.tag, *quotas.values()),
        )
        self.sql.execute(
            "update public.companies set plan_id = %s where id = %s", (self.tag, company.id)
        )
        if used:  # Sin nada usado, tampoco hay fila: es el primer pedido del mes.
            self.use(company, kind, used)

    def use(self, company: Company, kind: str, used: int) -> None:
        self.sql.execute(
            "insert into public.company_usage (company_id, month, kind, used)"
            " values (%s, private.current_month(), %s, %s)",
            (company.id, kind, used),
        )

    def used(self, company: Company, kind: str) -> int:
        return self.one(
            "select used from public.get_usage(%s) where kind = %s", company.id, kind
        )

    def one(self, query: str, *values: object) -> object:
        """El único dato que devuelve la consulta."""
        [[value]] = self.sql.execute(query, values).fetchall()
        return value

    def stored(self, company: Company) -> dict[str, list]:
        """Todo lo guardado de una empresa, para comprobar que nadie lo tocó."""
        tables = self.sql.execute(
            "select table_name from information_schema.columns"
            " where table_schema = 'public' and column_name = 'company_id'"
        ).fetchall()
        queries = {
            name: f"select t from public.{name} t where company_id = %s" for (name,) in tables
        }
        queries["companies"] = "select t from public.companies t where id = %s"
        for name in ("exchanges", "sources", "files", "documents"):
            table = "conversation_exchanges" if name == "exchanges" else f"exchange_{name}"
            key = "id" if name == "exchanges" else "exchange_id"
            queries[table] = (
                f"select t from public.{table} t"
                f" join public.conversation_exchanges e on e.id = t.{key}"
                " join public.conversations c on c.id = e.conversation_id where c.company_id = %s"
            )
        queries["archivos"] = "select name from storage.objects where split_part(name, '/', 1) = %s"
        return {
            table: sorted(str(row) for row in self.sql.execute(query, (company.id,)))
            for table, query in queries.items()
        }

    def clean(self) -> None:
        mine = f"%{self.tag}%"
        # Por su nombre, y no por quién participa: alguien del test puede estar en una ajena.
        found = self.sql.execute("select id from public.companies where name like %s", (mine,))
        companies = [str(id) for (id,) in found]
        files = self.sql.execute(
            "select name from storage.objects"
            " where bucket_id = %s and split_part(name, '/', 1) = any(%s)",
            (BUCKET, companies),
        ).fetchall()
        if files:
            self.db.storage.from_(BUCKET).remove([name for (name,) in files])
        self.sql.execute("delete from public.companies where id = any(%s)", (companies,))
        self.sql.execute("delete from public.plans where id = %s", (self.tag,))
        for (user_id,) in self.sql.execute(
            "select id from auth.users where email like %s", (mine,)
        ).fetchall():
            self.db.auth.admin.delete_user(str(user_id))


def answer(response: httpx.Response, identifier: object) -> tuple:
    """Lo que ve quien hizo el pedido, sin lo que cambia siempre: los identificadores."""
    # De una respuesta en vivo, el último renglón: ahí va lo que se guardó.
    body = json.loads(response.text.splitlines()[-1]) if response.content else None
    if isinstance(body, dict):
        body = body.get("exchange", body)
    if isinstance(body, dict):
        body = {key: value for key, value in body.items() if key not in ("id", "conversation_id")}
    headers = {name: value for name, value in response.headers.items() if name != "content-length"}
    return response.status_code, json.dumps(body).replace(str(identifier), "<id>"), headers

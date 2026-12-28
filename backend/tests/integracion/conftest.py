"""Tests contra la base de pruebas, con las claves de `backend/.env.pruebas`. Ver docs/desarrollo.md."""

import os
from collections.abc import Iterator
from pathlib import Path

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from google import genai
from pydantic import ValidationError

from app.ai import get_ai
from app.config import app_env, get_settings
from tests.helpers import FakeAI
from tests.integracion.world import ROOT, World, connect, public_key

CREATE = (
    "Con Docker Desktop abierto, desde backend/ corré:"
    r" .\.venv\Scripts\python -m scripts.local_env crear"
)
# Primero lo que no borra nada.
TURN_ON = f"""La base de pruebas no responde.
- Si ya la habías creado, prendela. Con Docker Desktop abierto, desde la raíz: npx supabase start
- Si todavía no existe, creala. {CREATE}"""
SERVICES = ("rest/v1/plans?select=id", "auth/v1/health", "storage/v1/bucket/documents")

os.environ.setdefault("APP_ENV", "pruebas")
# Tapa la de backend/.env.pruebas, que puede ser una que anda: acá la IA es siempre la simulada.
os.environ |= {"GEMINI_API_KEY": "inventada", "SIMULATED_AI": "false"}


def pytest_configure(config: pytest.Config) -> None:
    if config.inipath != Path(__file__).with_name("pytest.ini"):
        raise pytest.UsageError(
            "Los tests de integración se corren solos: python -m pytest tests/integracion"
        )


def pytest_sessionstart() -> None:
    """Sin la base de pruebas se corta acá, con error: saltearlos parecería que pasaron."""
    try:
        # Antes que las claves: si dijera "produccion", se leerían las verdaderas.
        if app_env() != "pruebas":
            raise RuntimeError('Estos tests son solo para APP_ENV="pruebas".')
        settings = get_settings()
        public_key()
    except (ValidationError, KeyError) as error:
        raise pytest.UsageError(f"Faltan las claves del entorno de pruebas. {CREATE}") from error
    except RuntimeError as error:
        raise pytest.UsageError(str(error)) from error

    key = {"apikey": settings.supabase_secret_key.get_secret_value()}
    try:
        for service in SERVICES:
            url = f"{settings.supabase_url}/{service}"
            httpx.get(url, headers=key, timeout=5).raise_for_status()
        with connect() as sql:
            applied = sql.execute("select version from supabase_migrations.schema_migrations")
            versions = {version for (version,) in applied}
    except (httpx.HTTPError, psycopg.Error) as error:
        raise pytest.UsageError(TURN_ON) from error
    if versions != {m.name.partition("_")[0] for m in ROOT.glob("supabase/migrations/*.sql")}:
        raise pytest.UsageError(f"La base de pruebas tiene otras migraciones. {CREATE}")


@pytest.fixture(scope="session")
def sql() -> Iterator[psycopg.Connection]:
    with connect() as connection:
        yield connection


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        pytest.fail("Los tests de integración no pueden usar la IA real")

    monkeypatch.setattr(genai.Client, "__init__", refuse)


@pytest.fixture
def ai() -> FakeAI:
    return FakeAI()


@pytest.fixture
def client(ai: FakeAI, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from app import main  # Recién acá, porque al importarla lee las claves.

    # Alcanza a los documentos de todas las empresas, y no solo a los del test: se prueba aparte.
    monkeypatch.setattr(main, "fail_interrupted", lambda: None)
    app = main.app
    app.dependency_overrides[get_ai] = lambda: ai
    # Con "with", los pedidos simultáneos corren en un solo servidor, como de verdad.
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def world(client: TestClient, sql: psycopg.Connection) -> Iterator[World]:
    with World(client, sql) as world:
        yield world

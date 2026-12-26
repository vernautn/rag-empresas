import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

# Antes de importar la app, que los lee al arrancar. Van por encima de cualquier archivo de claves.
os.environ |= {
    "APP_ENV": "pruebas",
    "SUPABASE_URL": "http://127.0.0.1:54321",
    "SUPABASE_SECRET_KEY": "inventada",
    "GEMINI_API_KEY": "inventada",
    "GEMINI_MODEL": "inventado",
    "SIMULATED_AI": "false",
    "FRONTEND_ORIGIN": "http://localhost:3000",
}

from app import documents
from app.ai import get_ai
from app.db import get_supabase
from app.extraction import read_file
from app.main import app
from tests.helpers import FakeAI, FakeSupabase

COMPANY_A = "10000000-0000-0000-0000-00000000000a"
COMPANY_B = "10000000-0000-0000-0000-00000000000b"
USER_A = "00000000-0000-0000-0000-00000000000a"
USER_B = "00000000-0000-0000-0000-00000000000b"
AUTH_A = {"Authorization": "Bearer token-a"}
AUTH_B = {"Authorization": "Bearer token-b"}

# Usan la base de pruebas: van aparte, con sus propias claves.
collect_ignore = ["integracion"]


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    terminalreporter.write_line(
        "Estos son solo los tests rápidos. Los de integración se corren aparte:"
        " python -m pytest tests/integracion"
    )


@pytest.fixture
def db() -> FakeSupabase:
    return FakeSupabase(
        users={"token-a": USER_A, "token-b": USER_B},
        members=[(COMPANY_A, USER_A), (COMPANY_B, USER_B)],
    )


@pytest.fixture
def ai() -> FakeAI:
    return FakeAI()


@pytest.fixture
def client(
    db: FakeSupabase, ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    # Abrir un proceso por documento es lento: eso se prueba en test_sandbox.py.
    monkeypatch.setattr(documents, "read_isolated", read_file)
    app.dependency_overrides[get_supabase] = lambda: db
    app.dependency_overrides[get_ai] = lambda: ai
    yield TestClient(app)
    app.dependency_overrides.clear()

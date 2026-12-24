from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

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

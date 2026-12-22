import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH_A, AUTH_B, COMPANY_A
from tests.helpers import FakeSupabase


def test_creator_can_use_the_new_company(client: TestClient) -> None:
    response = client.post("/companies", json={"name": " Nueva SA "}, headers=AUTH_A)
    assert response.status_code == 201
    company = response.json()
    assert company["name"] == "Nueva SA"

    listed = client.get("/companies", headers=AUTH_A).json()
    assert [c["id"] for c in listed] == [COMPANY_A, company["id"]]
    url = f"/companies/{company['id']}/documents"
    assert client.get(url, headers=AUTH_A).status_code == 200
    assert client.get(url, headers=AUTH_B).status_code == 404


def test_companies_require_a_session(client: TestClient) -> None:
    assert client.get("/companies").status_code == 401
    assert client.post("/companies", json={"name": "X"}).status_code == 401


@pytest.mark.parametrize("name", ["", "  ", "x" * 121, "a\x00b"])
def test_rejects_invalid_names(client: TestClient, db: FakeSupabase, name: str) -> None:
    response = client.post("/companies", json={"name": name}, headers=AUTH_A)
    assert response.status_code == 422
    assert len(db.tables["company_members"]) == 2


def test_cors_only_allows_the_frontend(client: TestClient) -> None:
    def allowed(origin: str) -> str | None:
        response = client.get("/health", headers={"Origin": origin})
        return response.headers.get("access-control-allow-origin")

    assert allowed("http://localhost:3000") == "http://localhost:3000"
    assert allowed("https://otro.example") is None

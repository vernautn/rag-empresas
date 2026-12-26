import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH_A, AUTH_B, COMPANY_A, COMPANY_B, USER_A, USER_B
from tests.helpers import FakeSupabase

INVITE_URL = f"/companies/{COMPANY_A}/invitations"
PEOPLE_URL = f"/companies/{COMPANY_A}/people"


def invite(client: TestClient, email: str = "B@example.com", headers: dict = AUTH_A):
    return client.post(INVITE_URL, json={"email": email}, headers=headers)


def join_company_a(client: TestClient) -> None:
    invitation_id = invite(client).json()["id"]
    client.post(f"/invitations/{invitation_id}/accept", headers=AUTH_B)


def test_invited_person_accepts_and_joins_as_member(client: TestClient) -> None:
    assert client.get(PEOPLE_URL, headers=AUTH_B).status_code == 404
    invitation = invite(client).json()
    assert invitation["email"] == "b@example.com"

    received = client.get("/invitations", headers=AUTH_B).json()
    assert [i["id"] for i in received] == [invitation["id"]]
    accept_url = f"/invitations/{invitation['id']}/accept"
    accepted = client.post(accept_url, headers=AUTH_B)
    assert (accepted.json()["id"], accepted.json()["is_admin"]) == (COMPANY_A, False)
    assert client.post(accept_url, headers=AUTH_B).status_code == 404

    people = client.get(PEOPLE_URL, headers=AUTH_B).json()
    assert [(p["user_id"], p["role"]) for p in people["members"]] == [
        (USER_A, "admin"),
        (USER_B, "member"),
    ]


def test_invitation_only_works_for_its_confirmed_email(
    client: TestClient, db: FakeSupabase
) -> None:
    other = invite(client, "otra@example.com").json()["id"]
    mine = invite(client).json()["id"]

    assert client.post(f"/invitations/{other}/accept", headers=AUTH_B).status_code == 404
    client.delete(f"/invitations/{other}", headers=AUTH_B)
    db.unconfirmed.add(USER_B)
    assert client.get("/invitations", headers=AUTH_B).json() == []
    assert client.post(f"/invitations/{mine}/accept", headers=AUTH_B).status_code == 404
    client.delete(f"/invitations/{mine}", headers=AUTH_B)
    assert len(db.tables["company_invitations"]) == 2


def test_members_cannot_manage_people(client: TestClient) -> None:
    join_company_a(client)
    pending = invite(client, "otra@example.com").json()["id"]

    assert invite(client, "x@example.com", AUTH_B).status_code == 403
    assert client.delete(f"{INVITE_URL}/{pending}", headers=AUTH_B).status_code == 403
    url = f"/companies/{COMPANY_A}/members/{USER_A}"
    assert client.delete(url, headers=AUTH_B).status_code == 403
    assert client.get(PEOPLE_URL, headers=AUTH_B).json()["invitations"] == []


def test_admin_cannot_cancel_invitations_of_another_company(
    client: TestClient, db: FakeSupabase
) -> None:
    invitation_id = invite(client).json()["id"]
    client.delete(f"/companies/{COMPANY_B}/invitations/{invitation_id}", headers=AUTH_B)
    assert len(db.tables["company_invitations"]) == 1
    client.delete(f"{INVITE_URL}/{invitation_id}", headers=AUTH_A)
    assert db.tables["company_invitations"] == []


def test_removed_member_loses_access_but_admin_stays(client: TestClient) -> None:
    join_company_a(client)
    members = f"/companies/{COMPANY_A}/members"
    assert client.delete(f"{members}/{USER_B}", headers=AUTH_A).status_code == 204
    assert client.get(PEOPLE_URL, headers=AUTH_B).status_code == 404
    assert client.delete(f"{members}/{USER_B}", headers=AUTH_A).status_code == 404
    last = client.delete(f"{members}/{USER_A}", headers=AUTH_A)
    assert (last.status_code, "sin administrador" in last.json()["detail"]) == (409, True)
    assert client.get(PEOPLE_URL, headers=AUTH_A).status_code == 200


def test_the_role_is_given_and_taken_by_admins(client: TestClient) -> None:
    join_company_a(client)
    a, b = (f"/companies/{COMPANY_A}/members/{user}" for user in (USER_A, USER_B))
    admin, member = {"role": "admin"}, {"role": "member"}
    assert client.patch(b, json=admin, headers=AUTH_B).status_code == 403
    assert client.patch(a, json=member, headers=AUTH_A).status_code == 409
    assert client.patch(b, json={"role": "otro"}, headers=AUTH_A).status_code == 422
    assert client.patch(b, json=admin, headers=AUTH_A).status_code == 204
    assert client.patch(a, json=member, headers=AUTH_B).status_code == 204
    assert invite(client, "x@example.com").status_code == 403
    assert client.delete(a, headers=AUTH_A).status_code == 204  # Irse se puede siempre.
    assert client.get(PEOPLE_URL, headers=AUTH_A).status_code == 404


@pytest.mark.parametrize(
    ("email", "status"), [("no-es-correo", 422), ("a@example.com", 409)]
)
def test_rejects_invalid_invitations(client: TestClient, email: str, status: int) -> None:
    assert invite(client, email).status_code == status


def test_rejects_repeated_invitation(client: TestClient) -> None:
    invite(client)
    assert invite(client).status_code == 409

"""Carga la demo pública: una empresa inventada, con sus documentos ya leídos por la IA.

    python -m scripts.demo pruebas
    python -m scripts.demo produccion

Usa las mismas rutas que la app, sin prenderla. Si ya estaba cargada, completa lo que falte: sirve
para volver a correrlo si algo falló, por ejemplo por el límite de la IA gratuita.
"""

import argparse
import os
import secrets
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
from fastapi.testclient import TestClient
from supabase import AuthApiError, Client

from scripts.demo_documents import FOLDERS, documents, logo

COMPANY = "Ñandú Azul (empresa inventada)"
# example.com no es de nadie: a esos correos no les puede llegar nada.
ADMIN = "lucia@nandu-azul.example.com"
MEMBERS = ("martin@nandu-azul.example.com", "sofia@nandu-azul.example.com")
BRAND = {
    "legal_name": "Ñandú Azul (empresa inventada)",
    "address": "Avenida Inventada 1450, Parque Industrial Los Teros",
    "email": "hola@nandu-azul.example.com",
    "footer": "Documento de demostración, con datos inventados",
    "color": "#1f5f8b",
}


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Carga la demo pública.")
    parser.add_argument("environment", choices=("pruebas", "produccion"))
    environment = parser.parse_args(arguments).environment
    # Si quien lo corre ya eligió un entorno, no se lo cambia por otro sin avisar.
    chosen = os.environ.setdefault("APP_ENV", environment)
    if chosen != environment:
        sys.exit(f'Este comando es para "{environment}", pero APP_ENV dice "{chosen}".')
    if failed := load():
        sys.exit(f"No se pudieron leer: {', '.join(failed)}. Volvé a correrlo en un minuto.")
    print("\nListo: la demo está cargada.")


def load() -> list[str]:
    """Devuelve los documentos que no se pudieron leer."""
    from app.db import get_supabase  # Recién acá: al importarse, la app lee las claves.

    db = get_supabase()
    # Una contraseña nueva cada vez, que no se guarda: nadie puede entrar con estas cuentas.
    password = f"{secrets.token_urlsafe(32)}a1"
    admin_id = _account(db, ADMIN, password)
    company_id = db.rpc("create_demo", {"p_name": COMPANY, "p_admin_id": admin_id}).execute().data
    with _signed_in(password) as api:
        url = f"/companies/{company_id}"
        _add_people(db, api, url, password)
        _save_brand(api, url)
        folders = _create_folders(api, url)
        failed = _upload(api, url, folders)
        _confirm_dates(api, url)
    return failed


def _account(db: Client, email: str, password: str) -> str:
    account = {"email": email, "password": password, "email_confirm": True}
    try:
        return db.auth.admin.create_user(account).user.id
    except AuthApiError as error:
        if error.code != "email_exists":
            raise
    page = 1
    while found := db.auth.admin.list_users(page=page, per_page=1000):
        for user in found:
            if user.email == email:
                db.auth.admin.update_user_by_id(user.id, {"password": password})
                return user.id
        page += 1
    raise RuntimeError(f"No se encontró la cuenta {email}")


@contextmanager
def _signed_in(password: str) -> Iterator[TestClient]:
    from app.db import connect
    from app.main import app

    # Aparte de la conexión de la app, que al ingresar pasaría a ser la de esta persona.
    login = connect(30)
    session = login.auth.sign_in_with_password({"email": ADMIN, "password": password}).session
    # Sin "with": no corre lo que la API hace al arrancar, que cortaría lo que otra esté leyendo.
    yield TestClient(app, headers={"Authorization": f"Bearer {session.access_token}"})
    login.auth.sign_out()


def _add_people(db: Client, api: TestClient, url: str, password: str) -> None:
    present = {person["email"] for person in _ok(api.get(f"{url}/people")).json()["members"]}
    for email in MEMBERS:
        if email in present:
            continue
        user_id = _account(db, email, password)
        invitation = _ok(api.post(f"{url}/invitations", json={"email": email})).json()
        accepted = {
            "p_invitation_id": invitation["id"],
            "p_user_id": user_id,
            "p_email": email,
        }
        db.rpc("accept_company_invitation", accepted).execute()


def _save_brand(api: TestClient, url: str) -> None:
    if not _ok(api.get(f"{url}/brand")).json()["has_logo"]:
        _ok(api.put(f"{url}/brand", data=BRAND, files={"logo": ("logo.png", logo())}))


def _create_folders(api: TestClient, url: str) -> dict[str, str]:
    folders = {folder["name"]: folder["id"] for folder in _ok(api.get(f"{url}/folders")).json()}
    for name in FOLDERS:
        if name not in folders:
            body = {"name": name, "restricted": False}
            folders[name] = _ok(api.post(f"{url}/folders", json=body)).json()["id"]
    return folders


def _upload(api: TestClient, url: str, folders: dict[str, str]) -> list[str]:
    def listed() -> dict[str, dict]:
        found = _ok(api.get(f"{url}/documents", params={"limit": 1000})).json()
        return {document["filename"]: document for document in found}

    before = listed()
    for folder, name, content in documents():
        if document := before.get(name):
            if document["status"] == "ready":
                continue
            _ok(api.delete(f"{url}/documents/{document['id']}"))
        print(f"Leyendo {name}…", flush=True)
        # Al volver ya está leído: este cliente espera a que termine todo.
        file, place = {"file": (name, content)}, {"folder_id": folders[folder]}
        _ok(api.post(f"{url}/documents", files=file, data=place))
    for name, document in listed().items():
        if document["status"] == "ready" and document["dates_status"] == "failed":
            print(f"Buscando de nuevo los vencimientos de {name}…", flush=True)
            _ok(api.post(f"{url}/documents/{document['id']}/dates"))
    return [
        name
        for name, document in listed().items()
        if document["status"] != "ready" or document["dates_status"] != "ready"
    ]


def _confirm_dates(api: TestClient, url: str) -> None:
    for date in _ok(api.get(f"{url}/dates")).json()["dates"]:
        if date["status"] == "proposed":
            _ok(api.patch(f"{url}/dates/{date['id']}", json={"status": "confirmed"}))


def _ok(response: httpx.Response) -> httpx.Response:
    if response.is_error:
        raise RuntimeError(f"{response.request.method} {response.url.path}: {response.text}")
    return response


if __name__ == "__main__":
    main()

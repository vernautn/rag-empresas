import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

BACKEND = Path(__file__).resolve().parent.parent
PRODUCTION = "https://cdxdhwmzuhavvqspccug.supabase.co"
LOCAL = "http://127.0.0.1:54321"


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Carpeta con archivos de claves inventados: ningún test lee los verdaderos."""
    for name in config.Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setattr(config, "BACKEND", tmp_path)
    config.get_settings.cache_clear()
    yield tmp_path
    config.get_settings.cache_clear()


def write_keys(file: Path, url: str, **more: str) -> None:
    keys = {"SUPABASE_URL": url, "SUPABASE_SECRET_KEY": "inventada", "GEMINI_API_KEY": "inventada"}
    file.write_text("\n".join(f"{k}={v}" for k, v in (keys | more).items()), encoding="utf-8")


@pytest.mark.parametrize("value", [None, "", "test", "Pruebas", "pruebas ", "production"])
def test_app_env_is_required(value: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    if value is None:
        monkeypatch.delenv("APP_ENV")
    else:
        monkeypatch.setenv("APP_ENV", value)

    with pytest.raises(RuntimeError, match="APP_ENV.*pruebas.*produccion"):
        config.app_env()


def test_app_env_chooses_the_file(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_keys(folder / ".env", "https://inventado.supabase.co")
    write_keys(folder / ".env.pruebas", LOCAL)

    assert config.get_settings().supabase_url == LOCAL

    monkeypatch.setenv("APP_ENV", "produccion")
    config.get_settings.cache_clear()
    assert config.get_settings().supabase_url == "https://inventado.supabase.co"


def test_app_env_is_not_read_from_the_file(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV")
    write_keys(folder / ".env", LOCAL, APP_ENV="produccion")
    write_keys(folder / ".env.pruebas", LOCAL, APP_ENV="pruebas")

    with pytest.raises(RuntimeError, match="APP_ENV"):
        config.get_settings()


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost",
        "http://localhost:54321",
        "http://LOCALHOST:54321/",
        LOCAL,
        "http://[::1]:54321",
        "https://127.0.0.1",
    ],
)
def test_local_addresses(url: str) -> None:
    assert config.is_local(url)


@pytest.mark.parametrize(
    "url",
    [
        PRODUCTION,
        PRODUCTION.upper(),
        "https://otro.supabase.co",
        "http://localhost.ejemplo.com",
        "http://ejemplo.com/localhost",
        "http://ejemplo.com?localhost",
        "http://ejemplo.com#@localhost",
        "http://localhost@otro.com",
        "http://localhost:54321@otro.com",
        "http://127.0.0.1:54321@otro.com:54321",
        "http://localhost\\@otro.com",
        "http://localhost%2eejemplo.com",
        "http://127.0.0.1.ejemplo.com",
        "http://127.0.0.10",
        "http://0.0.0.0:54321",
        "http://192.168.0.10:54321",
        "http://[::ffff:8.8.8.8]",
        "http://localhost:puerto",
        "ftp://localhost",
        "//localhost",
        "localhost:54321",
        "localhost",
        "",
        # Aunque la dirección sea local, nombrar el proyecto real no puede ser a propósito.
        f"{LOCAL}/cdxdhwmzuhavvqspccug",
    ],
)
def test_other_addresses_are_rejected(
    url: str, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not config.is_local(url)

    monkeypatch.setenv("SUPABASE_URL", url)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "clave-inventada")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-inventada")
    with pytest.raises(RuntimeError, match="SUPABASE_URL") as error:
        config.get_settings()
    assert "clave-inventada" not in str(error.value)


def test_missing_key_is_named_without_showing_the_others(folder: Path) -> None:
    (folder / ".env.pruebas").write_text(f"SUPABASE_URL={LOCAL}\nSUPABASE_SECRET_KEY=inventada")

    with pytest.raises(ValueError, match="gemini_api_key") as error:
        config.get_settings()
    assert "inventada" not in str(error.value)


def test_environment_answers_in_tests() -> None:
    response = TestClient(app).get("/environment")

    assert response.status_code == 200
    assert response.json() == {"environment": "pruebas"}


# De acá para abajo se prende de verdad una copia del servidor, con sus propios archivos de claves.


@pytest.fixture
def server(tmp_path: Path) -> Path:
    shutil.copytree(
        BACKEND / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__")
    )
    write_keys(tmp_path / ".env", "https://inventado.supabase.co")
    write_keys(tmp_path / ".env.pruebas", LOCAL)
    return tmp_path


def run(
    server: Path, app_env: str | None, *command: str, **more: str
) -> subprocess.CompletedProcess[str]:
    names = {"APP_ENV", *(name.upper() for name in config.Settings.model_fields)}
    env = {key: value for key, value in os.environ.items() if key.upper() not in names}
    env |= {"PYTHONIOENCODING": "utf-8"} | ({"APP_ENV": app_env} if app_env else {}) | more
    return subprocess.run(
        [sys.executable, *command],
        cwd=server,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )


# El puerto 0 es uno libre cualquiera: si llegara a prender, no choca con nada.
UVICORN = ("-m", "uvicorn", "app.main:app", "--port", "0")


def test_server_does_not_start_without_app_env(server: Path) -> None:
    result = run(server, None, *UVICORN)

    assert result.returncode != 0
    assert "APP_ENV" in result.stderr
    assert "Application startup complete" not in result.stderr


def test_test_server_does_not_start_against_another_computer(server: Path) -> None:
    write_keys(server / ".env.pruebas", PRODUCTION)

    result = run(server, "pruebas", *UVICORN)

    assert result.returncode != 0
    assert "SUPABASE_URL" in result.stderr
    assert "Application startup complete" not in result.stderr


@pytest.mark.parametrize("where", ["en el archivo", "al prenderlo"])
def test_production_does_not_start_with_the_simulated_ai(server: Path, where: str) -> None:
    asked = {"SIMULATED_AI": "true"}
    if where == "en el archivo":
        write_keys(server / ".env", "https://inventado.supabase.co", **asked)
        result = run(server, "produccion", *UVICORN)
    else:
        result = run(server, "produccion", *UVICORN, **asked)

    assert result.returncode != 0
    assert "SIMULATED_AI" in result.stderr
    assert "Application startup complete" not in result.stderr


@pytest.mark.parametrize(
    ("asked", "answer", "ai"),
    [
        ({}, {"environment": "pruebas"}, "GeminiAI"),
        ({"SIMULATED_AI": "false"}, {"environment": "pruebas"}, "GeminiAI"),
        (
            {"SIMULATED_AI": "true"},
            {"environment": "pruebas", "simulated_ai": True},
            "SimulatedAI",
        ),
    ],
)
def test_the_simulated_ai_is_only_used_if_asked_and_it_shows(
    server: Path, asked: dict, answer: dict, ai: str
) -> None:
    code = """
import json
from fastapi.testclient import TestClient
from app import ai, main
answer = TestClient(main.app).get("/environment").json()
print(json.dumps([answer, type(ai.get_ai()).__name__]))
"""
    result = run(server, "pruebas", "-c", code, **asked)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [answer, ai]


@pytest.mark.parametrize(
    ("app_env", "environment"),
    [("pruebas", [200, {"environment": "pruebas"}]), ("produccion", [404, {"detail": "Not Found"}])],
)
def test_environment_is_only_visible_in_tests(
    server: Path, app_env: str, environment: list
) -> None:
    code = """
import json
from fastapi.testclient import TestClient
from app import main
client = TestClient(main.app)
answers = [client.get(path) for path in ("/environment", "/health")]
print(json.dumps([main.__file__, *([a.status_code, a.json()] for a in answers)]))
"""
    result = run(server, app_env, "-c", code)

    assert result.returncode == 0, result.stderr
    used, *answers = json.loads(result.stdout)
    assert Path(used).is_relative_to(server)  # La copia, y no el servidor verdadero.
    assert answers == [environment, [200, {"status": "ok"}]]


def test_a_published_api_needs_to_know_who_asks(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "produccion")
    keys = {"url": "https://inventado.supabase.co", "FRONTEND_ORIGIN": "https://demo.example.com/"}
    write_keys(folder / ".env", **keys)
    with pytest.raises(RuntimeError, match="CLIENT_IP_HEADER"):
        config.get_settings()

    write_keys(folder / ".env", **keys, CLIENT_IP_HEADER="CF-Connecting-IP")
    # Como la manda el navegador.
    assert config.get_settings().frontend_origin == "https://demo.example.com"

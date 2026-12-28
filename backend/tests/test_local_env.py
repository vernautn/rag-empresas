import json
import socket
from pathlib import Path

import pytest
from dotenv import dotenv_values

from app import config
from app.people import NewInvitation
from scripts import local_env, sample_data, serve

ROOT = Path(__file__).resolve().parent.parent.parent
STATUS = {
    "API_URL": "http://127.0.0.1:54321",
    "SECRET_KEY": "secreta-local",
    "PUBLISHABLE_KEY": "publica-local",
    "DB_URL": "postgresql://127.0.0.1:54322/postgres",
}


class Computer:
    """Anota lo que se correría en la consola, sin tocar Docker ni la base."""

    def __init__(self) -> None:
        self.docker_host = "npipe:////./pipe/docker_engine"
        self.status = dict(STATUS)
        self.commands: list[str] = []
        self.loaded = 0
        self.demo: list[bool] = []

    def run(self, *command: str, **_options) -> str:
        line = " ".join([Path(command[0]).stem, *command[1:]])
        self.commands.append(line)
        if "context inspect" in line:
            return self.docker_host
        return json.dumps(self.status) if " status " in line else ""

    def changes(self) -> list[str]:
        return [line for line in self.commands if "context inspect" not in line]


def simulated() -> bool:
    return config.get_settings().simulated_ai


@pytest.fixture
def computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Computer:
    computer = Computer()
    for name in ("backend", "frontend"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(local_env, "ROOT", tmp_path)
    monkeypatch.setattr(config, "BACKEND", tmp_path / "backend")
    monkeypatch.setattr(local_env, "run", computer.run)
    monkeypatch.setattr(local_env, "load", lambda _db, _url: setattr(computer, "loaded", 1))
    monkeypatch.setattr(local_env.demo, "load", lambda: computer.demo.append(simulated()) or [])
    for name in config.Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    config.get_settings.cache_clear()
    yield computer
    config.get_settings.cache_clear()


def test_create_writes_the_local_keys(computer: Computer) -> None:
    local_env.main(["crear"])

    backend = dotenv_values(local_env.ROOT / "backend" / ".env.pruebas")
    assert backend["SUPABASE_URL"] == STATUS["API_URL"]
    assert backend["SUPABASE_SECRET_KEY"] == STATUS["SECRET_KEY"]
    assert backend["GEMINI_API_KEY"] == local_env.NO_GEMINI_KEY
    assert backend["FRONTEND_ORIGIN"] == "http://localhost:3010"
    frontend = dotenv_values(local_env.ROOT / "frontend" / ".env.pruebas")
    assert frontend == {
        "NEXT_PUBLIC_SUPABASE_URL": STATUS["API_URL"],
        "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY": STATUS["PUBLISHABLE_KEY"],
        "NEXT_PUBLIC_API_URL": "http://localhost:8010",
        "NEXT_PUBLIC_DEMO": "true",
    }
    assert computer.loaded
    # La demo se carga con la IA simulada, y nada más que la demo.
    assert (computer.demo, simulated()) == ([True], False)


def test_create_keeps_what_the_user_wrote(computer: Computer) -> None:
    keys = local_env.ROOT / "backend" / ".env.pruebas"
    keys.write_text(
        "SUPABASE_URL=http://127.0.0.1:1\nGEMINI_API_KEY=la-del-usuario\nGEMINI_MODEL=otro\n"
    )

    local_env.main(["crear"])
    first = keys.read_text(encoding="utf-8")
    local_env.main(["crear"])

    assert keys.read_text(encoding="utf-8") == first
    values = dotenv_values(keys)
    assert values["SUPABASE_URL"] == STATUS["API_URL"]
    assert values["GEMINI_API_KEY"] == "la-del-usuario"
    assert values["GEMINI_MODEL"] == "otro"


def test_delete_removes_the_data_and_keeps_the_keys(computer: Computer) -> None:
    local_env.main(["crear"])
    computer.commands.clear()

    local_env.main(["borrar"])

    assert any(" stop " in line and "--no-backup" in line for line in computer.commands)
    assert (local_env.ROOT / "backend" / ".env.pruebas").exists()


def test_only_local_commands_are_used(computer: Computer) -> None:
    local_env.main(["crear"])
    local_env.main(["borrar"])

    used = {line.split()[1] for line in computer.commands if line.startswith("supabase")}
    assert used == {"start", "status", "stop"}
    options = {word.partition("=")[0] for line in computer.commands for word in line.split()}
    assert not options & {"--remote", "--linked", "--db-url", "--project-ref"}


@pytest.mark.parametrize("command", ["crear", "borrar"])
@pytest.mark.parametrize(
    "host",
    [
        "ssh://root@otro.com",
        "tcp://192.168.0.10:2375",
        "npipe:////192.0.2.1/pipe/docker_engine",
        "npipe:////./UNC/192.0.2.1/pipe/docker_engine",  # Windows también llega así a otra.
        "npipe:////./pipe/../UNC/192.0.2.1/pipe/x",
        r"npipe:////./pipe/..\UNC\192.0.2.1\pipe\x",
        "npipe:////./pipe/",
        "",
    ],
)
def test_refuses_docker_on_another_computer(computer: Computer, command: str, host: str) -> None:
    computer.docker_host = host

    with pytest.raises(SystemExit, match="Docker"):
        local_env.main([command])
    assert computer.changes() == []


@pytest.mark.parametrize(
    "host",
    [
        "npipe:////./pipe/docker_engine",
        "npipe:////./pipe/dockerDesktopLinuxEngine",
        "unix:///var/run/docker.sock",
        "unix:///home/ana/.docker/desktop/docker.sock",
    ],
)
def test_accepts_docker_on_this_computer(computer: Computer, host: str) -> None:
    computer.docker_host = host

    local_env.main(["borrar"])

    assert computer.changes()


@pytest.mark.parametrize("command", ["crear", "borrar"])
def test_refuses_keys_of_another_computer(computer: Computer, command: str) -> None:
    keys = local_env.ROOT / "backend" / ".env.pruebas"
    keys.write_text("SUPABASE_URL=https://cdxdhwmzuhavvqspccug.supabase.co\n")

    with pytest.raises(SystemExit, match="SUPABASE_URL"):
        local_env.main([command])
    assert computer.changes() == []


@pytest.mark.parametrize("command", ["crear", "borrar"])
def test_refuses_to_run_in_production(
    computer: Computer, command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "produccion")

    with pytest.raises(SystemExit, match="APP_ENV"):
        local_env.main([command])
    assert computer.commands == []


def test_does_not_load_data_in_another_computer(computer: Computer) -> None:
    computer.status["API_URL"] = "https://cdxdhwmzuhavvqspccug.supabase.co"

    with pytest.raises(SystemExit, match="otra computadora"):
        local_env.main(["crear"])
    assert not computer.loaded
    assert not (local_env.ROOT / "backend" / ".env.pruebas").exists()


def test_the_app_accepts_the_sample_emails() -> None:
    for _, email, _, _ in sample_data.PEOPLE:
        assert NewInvitation(email=email).email == email


def test_serve_sets_the_environment_and_its_port(monkeypatch: pytest.MonkeyPatch) -> None:
    ports = {}
    monkeypatch.setattr(
        serve.uvicorn,
        "run",
        lambda _app, *, port, **_: ports.update({serve.os.environ["APP_ENV"]: port}),
    )
    # En esta computadora pueden estar prendidas las de verdad.
    monkeypatch.setattr(serve, "is_taken", lambda _port: False)
    for environment in ("pruebas", "produccion"):
        monkeypatch.delenv("APP_ENV", raising=False)
        serve.main([environment])

    assert ports == {"pruebas": 8010, "produccion": 8000}


def test_serve_does_not_change_an_environment_already_chosen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(serve.uvicorn, "run", lambda *_, **__: pytest.fail("prendió"))

    with pytest.raises(SystemExit, match="APP_ENV"):
        serve.main(["produccion"])


@pytest.mark.parametrize("taken", [True, False], ids=["ocupado", "libre"])
def test_serve_does_not_start_twice(taken: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """La segunda daría por perdido lo que la primera está leyendo, y recién después fallaría."""
    started = []
    monkeypatch.setattr(serve.uvicorn, "run", lambda _app, *, port, **_: started.append(port))
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))  # Uno cualquiera: el 8010 puede estar en uso.
        port = other.getsockname()[1]
        monkeypatch.setitem(serve.PORTS, "pruebas", port)
        if taken:
            other.listen()
            with pytest.raises(SystemExit, match=f"Ya hay algo prendido en el puerto {port}"):
                serve.main(["pruebas"])
        else:
            serve.main(["pruebas"])

    assert started == ([] if taken else [port])


def test_real_and_test_servers_do_not_share_ports() -> None:
    launch = json.loads((ROOT / ".claude" / "launch.json").read_text(encoding="utf-8"))
    servers = {s["name"]: (s["port"], s["runtimeArgs"][-1]) for s in launch["configurations"]}

    assert servers == {
        "backend": (8000, "produccion"),
        "frontend": (3000, "dev"),
        "backend-pruebas": (8010, "pruebas"),
        "frontend-pruebas": (3010, "dev:pruebas"),
    }
    scripts = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert " produccion dev" in scripts["dev"] and " -p " not in scripts["dev"]
    assert " pruebas dev" in scripts["dev:pruebas"] and " -p 3010" in scripts["dev:pruebas"]

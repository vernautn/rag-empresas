"""Las pruebas que corren en GitHub: que nada falle en silencio y que no lleguen claves verdaderas."""

import gzip
import re
import subprocess
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml

from app.config import PRODUCTION_PROJECT

ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOWS = {
    file.name: file.read_text(encoding="utf-8")
    for file in (ROOT / ".github" / "workflows").iterdir()
    if file.suffix in (".yml", ".yaml")
}
TEXT = WORKFLOWS["pruebas.yml"]
WORKFLOW = yaml.load(TEXT, yaml.BaseLoader)  # Deja todo como texto: si no, "on" sería True.
JOBS = WORKFLOW["jobs"].values()
STEPS = [step for job in JOBS for step in job["steps"]]
COMMANDS = [line for step in STEPS for line in step.get("run", "").splitlines()]

REAL_KEYS = re.compile(
    rb"AIza[\w-]{35}|AQ\.[\w-]{20}"  # Google
    rb"|sb_secret_[\w-]{20}|sbp_\w*[0-9a-f]{40}|postgres(ql)?://[^\s:@/]+:[^\s@]+@"  # Supabase
    rb"|gh[a-z]_\w{36}|github_pat_\w{50}"
    rb"|eyJ[\w-]+\.eyJ[\w-]+\.|-BEGIN [A-Z ]*PRIVATE KEY-"
    rb"|\bK00\d[\w+/]{27}\b"  # Backblaze
    # Las demás no se reconocen solas: se mira qué nombre tienen al lado.
    rb"|(?i:access_key(_id)?|application_key|(backup|restore|crypt|cifrado)_\w*(password|secret|key_id)"
    rb"|pgpassword|db_password|\bpassword2?(?= = ))[\"']?\s*[=:]\s*[\"']?"
    rb"(?!(?-i:[A-Z_]+)=)[\w+/=-]{20}"  # Salvo que esté vacía y abajo empiece otra.
)
# Lo que guarda scripts/backup.py, cifrado o no.
A_BACKUP = re.compile(rb'^RCLONE\0\0|^COPY "\w+"\."\w+" \(.+\) FROM stdin;', re.MULTILINE)


def has_a_key(content: bytes) -> bool:
    # PowerShell guarda en UTF-16 lo que se manda a un archivo con ">": un cero entre letra y letra.
    return bool(REAL_KEYS.search(content.replace(b"\0", b"")))


def is_a_backup(content: bytes) -> bool:
    if content.startswith(b"\x1f\x8b"):
        content = zlib.decompressobj(wbits=31).decompress(content)
    return bool(A_BACKUP.search(content))


def test_every_push_runs_everything() -> None:
    push = {"branches": ["**"], "paths-ignore": ["**/*.md"]}
    assert WORKFLOW["on"] == {"push": push}
    # Todos, y nada más: un "exit 0" antes de uno alcanza para que no corra y quede en verde.
    assert COMMANDS == [
        "python -m venv backend/.venv",
        "backend/.venv/bin/python -m pip install -r backend/requirements.txt",
        "npm ci",
        "npm --prefix frontend ci",
        ".venv/bin/python -m pytest",
        "npm test",
        "npm run lint",
        ".venv/bin/python -m scripts.local_env crear",
        "npm run build:pruebas",
        "npx tsc --noEmit",
        ".venv/bin/python -m pytest tests/integracion",
        "npx playwright install --with-deps --only-shell chromium",
        "npm run e2e",
    ]


def test_a_failure_is_never_hidden() -> None:
    assert "continue-on-error" not in TEXT
    assert not [line for line in COMMANDS if re.search(r"\|\||;|&|set \+", line)]
    assert WORKFLOW["defaults"]["run"] == {"shell": "bash"}
    assert not [step for step in STEPS if "shell" in step]
    assert not [job for job in JOBS if "if" in job]
    # Lo único con condición es guardar lo que ayuda a entender la falla.
    [evidence] = [step for step in STEPS if "if" in step]
    assert evidence["if"] == "failure()"
    assert evidence["with"]["path"] == "frontend/test-results"
    assert evidence["with"]["retention-days"] == "3"


def test_a_new_push_cancels_the_previous_run() -> None:
    assert WORKFLOW["concurrency"] == {
        "group": "pruebas-${{ github.ref }}",
        "cancel-in-progress": "true",
    }
    assert all(int(job["timeout-minutes"]) <= 20 for job in JOBS)


def test_outside_tools_have_an_exact_version() -> None:
    assert all(step["uses"].startswith("actions/") for step in STEPS if "uses" in step)
    assert all(re.fullmatch(r"ubuntu-\d\d\.\d\d", job["runs-on"]) for job in JOBS)
    versions = [v for s in STEPS for k, v in s.get("with", {}).items() if k.endswith("-version")]
    assert len(versions) == 2
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", version) for version in versions)
    # Lo que no sale de un archivo con versiones fijas, o de lo que ese archivo ya instaló.
    loose = r"npm .*\b(install|i|add)\b|pip install (?!-r )|npx (?!(playwright|tsc) )"
    assert not [line for line in COMMANDS if re.search(loose, line)]


def test_it_has_no_keys_nor_extra_permissions() -> None:
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert not [job for job in JOBS if "permissions" in job]
    [checkout] = [step for step in STEPS if "actions/checkout" in step.get("uses", "")]
    assert checkout["with"] == {"persist-credentials": "false"}
    assert not re.search(r"secrets|\benv:", TEXT)
    assert PRODUCTION_PROJECT not in TEXT


@pytest.mark.parametrize("text", WORKFLOWS.values(), ids=WORKFLOWS)
def test_no_workflow_lets_others_in(text: str) -> None:
    """Vale también para los que sí usan claves."""
    workflow = yaml.load(text, yaml.BaseLoader)
    jobs = workflow["jobs"].values()
    steps = [step for job in jobs for step in job.get("steps", [])]

    # Corre con las claves del repositorio lo que propone alguien de afuera.
    assert "pull_request_target" not in workflow["on"]
    # Cada permiso, escrito y solo para leer.
    assert "permissions" in workflow
    for permissions in [part["permissions"] for part in (workflow, *jobs) if "permissions" in part]:
        assert isinstance(permissions, dict) and set(permissions.values()) <= {"read", "none"}
    # Una versión se puede cambiar por otra con el mismo nombre; un commit, no.
    uses = re.findall(r"uses: (.+)", text)
    assert len(uses) == len([part for part in (*jobs, *steps) if "uses" in part])
    for action in uses:
        assert re.fullmatch(r"[\w.-]+(/[\w.-]+)+@[0-9a-f]{40} # v\d+\.\d+\.\d+", action)
    for step in steps:
        if step.get("uses", "").lower().startswith("actions/checkout@"):
            assert step["with"]["persist-credentials"] == "false"
        # El nombre de una rama lo elige quien sube: dentro de un comando, se ejecutaría.
        assert "${{" not in step.get("run", "")


INSTALL = (
    "python -m venv backend/.venv",
    "backend/.venv/bin/python -m pip install -r backend/requirements.txt",
)
DEPOT = {f"BACKUP_STORE_{name}" for name in ("ENDPOINT", "BUCKET", "KEY_ID", "SECRET")} | {
    "BACKUP_PASSWORD"
}
SOURCE = {"BACKUP_SOURCE_DATABASE_URL"} | {
    f"BACKUP_SOURCE_FILES_{name}" for name in ("ENDPOINT", "REGION", "KEY_ID", "SECRET")
}
# Los que usan claves: qué corre cada uno, y cuáles recibe. Los demás no pueden usar ninguna.
WITH_KEYS = {
    "copia.yml": ((*INSTALL, "npm ci", ".venv/bin/python -m scripts.backup"), DEPOT | SOURCE),
    "copia-control.yml": ((*INSTALL, ".venv/bin/python -m scripts.backup --controlar"), DEPOT),
    "copia-restaurar.yml": (
        (*INSTALL, "npm ci", ".venv/bin/python -m scripts.restore --probar"),
        DEPOT,
    ),
}


def texts(part: object, *path: str) -> Iterator[tuple[tuple[str, ...], str]]:
    """Cada texto del archivo, con el camino hasta él."""
    if isinstance(part, str):
        yield path, part
    elif isinstance(part, dict):
        for key, value in part.items():
            yield path, key
            yield from texts(value, *path, key)
    else:
        for position, value in enumerate(part):
            yield from texts(value, *path, str(position))


def dangers(text: str, commands: tuple[str, ...], keys: set[str]) -> list[str]:
    """Por dónde podrían salir las claves de un flujo que las usa."""
    workflow = yaml.load(text, yaml.BaseLoader)
    [job] = workflow["jobs"].values()
    steps, on = job["steps"], workflow["on"]
    # Las llaves dobles son lo único que trae algo de afuera, y solo pueden traer una clave.
    outside = [(path, value) for path, value in texts(workflow) if "${{" in value]
    received = {path[-1]: value for path, value in outside if path[3:4] and path[4:5] == ("env",)}
    uses = {step["uses"].split("@")[0] for step in steps if "uses" in step}
    minutes = [entry["cron"].split()[0] for entry in on["schedule"]]
    checks = {
        "entorno": job.get("environment") == "copias",
        "rama": job["if"] == "github.ref == 'refs/heads/main'",
        "disparadores": set(on) == {"schedule", "workflow_dispatch"}
        and on["workflow_dispatch"] == "",
        "en punto": all(minute.isdigit() and int(minute) % 15 for minute in minutes),
        "comandos": commands == tuple(
            line for step in steps for line in step.get("run", "").splitlines()
        ),
        "textos de afuera": len(outside) == len(received)
        and received == {name: f"${{{{ secrets.{name} }}}}" for name in keys},
        "herramientas": uses <= {"actions/checkout", "actions/setup-python", "actions/setup-node"},
        "opciones": {key for step in steps for key in step}
        <= {"name", "uses", "with", "run", "working-directory", "env"},
        "del trabajo": set(job) == {"if", "environment", "runs-on", "timeout-minutes", "steps"},
        "del flujo": set(workflow) - {"concurrency"}
        == {"name", "on", "permissions", "defaults", "jobs"},
        "consola": workflow["defaults"] == {"run": {"shell": "bash"}},
        "permisos": workflow["permissions"] == {"contents": "read"},
        "versiones": re.fullmatch(r"ubuntu-\d\d\.\d\d", job["runs-on"])
        and all(
            re.fullmatch(r"\d+\.\d+\.\d+", value)
            for step in steps
            for name, value in step.get("with", {}).items()
            if name != "persist-credentials"
        ),
    }
    return [name for name, is_right in checks.items() if not is_right]


def test_only_the_backups_use_keys() -> None:
    for name, text in WORKFLOWS.items():
        if name in WITH_KEYS:
            assert dangers(text, *WITH_KEYS[name]) == []
        else:
            assert not re.search(r"secrets|environment", text, re.IGNORECASE)
    assert WITH_KEYS.keys() <= WORKFLOWS.keys()


@pytest.mark.parametrize(
    ("old", "new", "danger"),
    [
        ("    environment: copias\n", "", "entorno"),
        ("environment: copias", "environment: otro", "entorno"),
        ("refs/heads/main", "refs/heads/otra", "rama"),
        ("  workflow_dispatch:", "  pull_request:\n  workflow_dispatch:", "disparadores"),
        ("  workflow_dispatch:", "  workflow_run:\n  workflow_dispatch:", "disparadores"),
        ("  workflow_dispatch:", "  issue_comment:\n  workflow_dispatch:", "disparadores"),
        ("  workflow_dispatch:", "  push:\n  workflow_dispatch:", "disparadores"),
        ("workflow_dispatch:", "workflow_dispatch:\n    inputs: {a: {}}", "disparadores"),
        ("37 6", "0 6", "en punto"),
        ("scripts.backup\n", "scripts.backup ${{ github.actor }}\n", "comandos"),
        ("npm ci\n", "npm ci\n          npx cualquiera\n", "comandos"),
        ("shell: bash", "shell: ${{ github.actor }}", "textos de afuera"),
        ('"24.21.0"', "${{ github.actor }}", "textos de afuera"),
        ("BACKUP_PASSWORD: ${{ secrets.", "OTRA: ${{ secrets.", "textos de afuera"),
        ("${{ secrets.BACKUP_PASSWORD }}", "${{ toJSON(secrets) }}", "textos de afuera"),
        ("jobs:", "env:\n  A: ${{ secrets.BACKUP_PASSWORD }}\njobs:", "textos de afuera"),
        ("jobs:", "env:\n  BASH_ENV: algo\njobs:", "del flujo"),
        ("actions/setup-node", "actions/github-script", "herramientas"),
        ("actions/setup-node", "actions/upload-artifact", "herramientas"),
        ("actions/setup-node", "otro/setup-node", "herramientas"),
        ("        run: .venv", "        shell: python\n        run: .venv", "opciones"),
        ("        run: .venv", "        continue-on-error: true\n        run: .venv", "opciones"),
        ("    timeout-minutes", "    container: otra\n    timeout-minutes", "del trabajo"),
        ("contents: read", "contents: write", "permisos"),
        ("ubuntu-24.04", "ubuntu-latest", "versiones"),
        ('"24.21.0"', '"24"', "versiones"),
    ],
)
def test_what_could_leak_a_key_is_noticed(old: str, new: str, danger: str) -> None:
    text = WORKFLOWS["copia.yml"]
    assert old in text
    assert danger in dangers(text.replace(old, new), *WITH_KEYS["copia.yml"])


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
@pytest.mark.parametrize(
    "parts",  # Separadas, para que este archivo no parezca tener una.
    [
        ("AIza", "x" * 35),
        ("AQ.", "x" * 20),
        ("sb_secret_", "x" * 20),
        ("sbp_", "0a" * 20),
        ("postgres://ana", ":inventada@db.example.com/postgres"),
        ("postgresql://postgres.abc", ":inventada@db.example.com:5432/postgres"),
        ("ghp_", "x" * 36),
        ("gho_", "x" * 36),
        ("github_pat_", "x" * 22, "_", "x" * 59),
        ("eyJhbGci", ".eyJyb2xl", ".firma"),
        ("-----BEGIN RSA ", "PRIVATE KEY-----"),
        ("K005", "x" * 27),
        ("BACKUP_STORE_SECRET", "=", "0a" * 32),
        ("BACKUP_SOURCE_FILES_KEY_ID", ": ", "0a" * 16),
        ("RESTORE_FILES_SECRET", "=", "0a" * 32),
        ('"BACKUP_PASSWORD"', ': "', "x" * 32, '"'),
        ("RCLONE_CONFIG_CIFRADO_PASSWORD", "=", "x" * 40),
        ("secret_access_key", " = ", "0a" * 32),
        ("password", " = ", "x" * 40),
        ("SUPABASE_DB_PASSWORD", "=", "x" * 20),
    ],
    ids=lambda parts: parts[0],
)
def test_a_key_is_noticed(parts: tuple[str, ...], encoding: str) -> None:
    assert has_a_key(f'clave = "{"".join(parts)}"\n'.encode(encoding))


def test_an_empty_template_is_not_a_key() -> None:
    template = "BACKUP_STORE_KEY_ID=\nBACKUP_STORE_SECRET=\nBACKUP_PASSWORD=\n"
    assert not has_a_key(template.encode())
    for name in template.split():  # Con cualquiera de las tres completa, sí.
        assert has_a_key(template.replace(name, name + "x" * 32).encode())


@pytest.mark.parametrize("pack", [bytes, gzip.compress], ids=["suelta", "comprimida"])
def test_a_backup_is_noticed(pack: Callable[[bytes], bytes]) -> None:
    dump = b'SET x = 1;\nCOPY "auth"' + b'."users" ("id") FROM stdin;\n1\n\\.\n'
    assert is_a_backup(pack(dump))
    assert is_a_backup(b"RCLONE" + b"\0\0" + b"cifrado")
    assert not is_a_backup(pack(b"create table public.folders (id uuid);"))


def test_the_repository_has_no_real_keys_nor_backups() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout
    files = [ROOT / name for name in listed.split("\0") if name]
    assert ROOT / "README.md" in files

    assert not [f for f in files if f.name.startswith(".env") and f.name != ".env.example"]
    # Solo el nombre del archivo: el error de un test queda escrito en GitHub.
    for is_forbidden in (has_a_key, is_a_backup):
        assert [f.name for f in files if f.is_file() and is_forbidden(f.read_bytes())] == []

"""requirements.txt: las mismas versiones en esta computadora y en GitHub."""

import re
import tomllib
from importlib.metadata import distributions
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parent.parent
TEXT = (BACKEND / "requirements.txt").read_text(encoding="utf-8")
PINNED = [Requirement(line.rstrip(" \\")) for line in re.findall(r"^\w.*", TEXT, re.MULTILINE)]
VERSIONS = {canonicalize_name(r.name): str(r.specifier).removeprefix("==") for r in PINNED}


def test_everything_has_an_exact_version_and_its_hash() -> None:
    # Con las huellas, pip además se niega a instalar algo que no esté en la lista.
    for block in re.split(r"^(?=\w)", TEXT, flags=re.MULTILINE)[1:]:
        assert re.match(r"[\w.-]+==[\w.]+ .*\\\n +--hash=sha256:[0-9a-f]{64}", block), block[:80]


def test_the_installed_versions_are_the_pinned_ones() -> None:
    installed = {canonicalize_name(d.name): d.version for d in distributions()}
    expected = {
        canonicalize_name(r.name): VERSIONS[canonicalize_name(r.name)]
        for r in PINNED
        if not r.marker or r.marker.evaluate()
    }
    assert {name: installed.get(name) for name in expected} == expected


def test_the_pinned_versions_are_the_ones_the_project_asks_for() -> None:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    for line in project["dependencies"] + project["optional-dependencies"]["dev"]:
        asked = Requirement(line)
        assert asked.specifier.contains(VERSIONS[canonicalize_name(asked.name)]), line

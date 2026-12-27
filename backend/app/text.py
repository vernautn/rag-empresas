"""Texto que se puede guardar y escribir en cualquier archivo."""

import re
from typing import Annotated

from pydantic import AfterValidator

# Ni Word, ni Excel, ni Postgres aceptan estos caracteres.
_FORBIDDEN = re.compile("[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")

Text = Annotated[str, AfterValidator(lambda text: _FORBIDDEN.sub("", text).strip())]

import pytest

from app.ai import get_ai
from app.config import get_settings


def test_the_real_ai_is_out_of_reach() -> None:
    """`backend/.env.pruebas` puede tener una clave que anda, y cada llamada gasta de verdad."""
    # Se compara antes: si falla, el error no muestra la clave.
    invented = get_settings().gemini_api_key.get_secret_value() == "inventada"
    assert invented

    with pytest.raises(pytest.fail.Exception, match="IA real"):
        get_ai()

"""La imagen de una empresa en sus Word y PDF: logo, datos, color y letra."""

from dataclasses import dataclass
from io import BytesIO
from typing import Annotated, Literal

from PIL import Image
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.text import Text

INK = "#0f2a1f"
WHITE = "#ffffff"
MIN_CONTRAST = 4.5  # Lo que piden las pautas de accesibilidad para leer cómodo.

type FontName = Literal["", "arial", "times", "verdana"]


def _line(max_length: int) -> object:
    one_line = AfterValidator(lambda text: " ".join(text.split()))
    return Annotated[Text, one_line, Field(max_length=max_length)]


class BrandData(BaseModel):
    """Todo se escribe como texto. Lo que está vacío, sale como siempre."""

    legal_name: _line(120) = ""
    tax_number: _line(30) = ""
    address: _line(200) = ""
    phone: _line(50) = ""
    email: _line(120) = ""
    website: _line(120) = ""
    footer: _line(200) = ""
    color: Annotated[
        str, StringConstraints(to_lower=True, pattern=r"^(#[0-9a-fA-F]{6})?$")
    ] = ""
    font: FontName = ""


@dataclass(frozen=True)
class Brand:
    data: BrandData
    logo: bytes | None = None  # Un PNG.

    @property
    def details(self) -> list[str]:
        """Los renglones del encabezado, debajo del nombre."""
        data = self.data
        contact = " · ".join(filter(None, (data.phone, data.email, data.website)))
        return [
            line for line in (data.tax_number and f"CUIT {data.tax_number}", data.address, contact) if line
        ]

    @property
    def has_header(self) -> bool:
        return bool(self.logo or self.data.legal_name or self.details)

    def logo_size(self, max_width: float, max_height: float) -> tuple[float, float]:
        """El más grande que entra ahí sin deformarse."""
        with Image.open(BytesIO(self.logo)) as image:
            scale = min(max_width / image.width, max_height / image.height)
            return image.width * scale, image.height * scale


def text_color(color: str) -> str:
    """Ese color, oscurecido lo que haga falta para leerlo sobre una hoja blanca."""
    while _contrast(color, WHITE) < MIN_CONTRAST:
        color = "#" + "".join(f"{int(part * 0.95):02x}" for part in _rgb(color))
    return color


def color_over(background: str) -> str:
    """Blanco o negro, lo que mejor se lea encima. Uno de los dos siempre alcanza."""
    return max((WHITE, "#000000"), key=lambda color: _contrast(color, background))


def _contrast(one: str, other: str) -> float:
    light, dark = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _luminance(color: str) -> float:
    parts = [part / 255 for part in _rgb(color)]
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _rgb(color: str) -> tuple[int, ...]:
    return tuple(bytes.fromhex(color[1:]))

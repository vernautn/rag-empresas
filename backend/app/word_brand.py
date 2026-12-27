"""Le pone a un Word la imagen de la empresa: encabezado, pie, color y letra."""

from io import BytesIO

from docx.document import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.styles.style import ParagraphStyle
from docx.table import _Cell
from docx.text.paragraph import Paragraph

from app.brand import Brand, text_color

FONTS = {"arial": "Arial", "times": "Times New Roman", "verdana": "Verdana"}
MAX_LOGO = Cm(5), Cm(1.6)
SMALL = Pt(8)


def dress(document: Document, brand: Brand) -> None:
    data, styles = brand.data, document.styles
    if data.font:
        for name in ("Normal", "Title", "Heading 1"):  # Las listas la toman de "Normal".
            _set_font(styles[name], FONTS[data.font])
    if data.color:
        color = text_color(data.color)[1:].upper()
        for name in ("Title", "Heading 1"):
            styles[name].font.color.rgb = RGBColor.from_string(color)
        for line in styles["Title"].element.iter(qn("w:bottom")):  # La raya de abajo del título.
            line.set(qn("w:color"), color)
            line.attrib.pop(qn("w:themeColor"), None)

    section = document.sections[0]
    width = section.page_width - section.left_margin - section.right_margin
    if brand.has_header:
        _write_header(section.header, width, brand)
    text, number = _columns(section.footer, width, (0.8, 0.2))
    _write(text.paragraphs[0], data.footer)
    _write(number.paragraphs[0], "Página ")
    number.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run = _write(number.paragraphs[0], "1")  # Word lo cambia por el de cada página.
    field.append(run._r)
    number.paragraphs[0]._p.append(field)


def _write_header(header, width: int, brand: Brand) -> None:
    lines = [line for line in (brand.data.legal_name, *brand.details) if line]
    cells = _columns(header, width, (0.4, 0.6) if brand.logo and lines else (1,))
    if brand.logo:
        size = [round(side) for side in brand.logo_size(*MAX_LOGO)]
        cells[0].paragraphs[0].add_run().add_picture(BytesIO(brand.logo), *size)
    for index, line in enumerate(lines):
        paragraph = cells[-1].paragraphs[0] if index == 0 else cells[-1].add_paragraph()
        run = _write(paragraph, line)
        if line == brand.data.legal_name and index == 0:
            run.bold, run.font.size = True, Pt(10)
        if brand.logo:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def _columns(container, width: int, shares: tuple[float, ...]) -> list[_Cell]:
    """Columnas sin bordes: así un texto largo baja de renglón sin pisar lo de al lado."""
    table = container.add_table(1, len(shares), width)
    table.autofit = False
    container._element.insert(0, table._tbl)  # Word pide que después haya un párrafo.
    cells = table.rows[0].cells
    for cell, column, share in zip(cells, table.columns, shares, strict=True):
        cell.width = column.width = int(width * share)
    return list(cells)


def _write(paragraph: Paragraph, text: str):
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(text)
    run.font.size = SMALL
    return run


def _set_font(style: ParagraphStyle, name: str) -> None:
    style.font.name = name
    fonts = style.element.rPr.rFonts
    fonts.set(qn("w:cs"), name)
    for key in [key for key in fonts.attrib if key.endswith("Theme")]:
        del fonts.attrib[key]  # La del tema le ganaría.

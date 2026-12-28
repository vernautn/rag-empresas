"""Los documentos de la demo. Todo es inventado: la empresa, las personas, los precios y las fechas."""

from io import BytesIO
from pathlib import Path

import docx
import reportlab
import xlsxwriter
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

CONTRACTS, STAFF, TRADE = "Contratos", "Personal", "Compras y ventas"
FOLDERS = (CONTRACTS, STAFF, TRADE)
# La que trae Pillow no tiene tildes ni eñes.
FONT = Path(reportlab.__file__).with_name("fonts") / "Vera.ttf"

LEASE = [
    """# Contrato de alquiler del depósito
Entre Inmobiliaria Cerro Imaginario, en adelante «la propietaria», y Ñandú Azul, en adelante «la inquilina», se acuerda el alquiler del depósito de la avenida Inventada 1450, Parque Industrial Los Teros.
## 1. Destino
El depósito se usa solo para guardar y despachar mercadería. Para cualquier otro uso hace falta la autorización escrita de la propietaria.
## 2. Plazo
El contrato dura 24 meses. Empieza el 1 de marzo de 2026 y vence el 28 de febrero de 2028.
## 3. Renovación
Para renovarlo, la inquilina tiene que avisar por escrito al menos 60 días antes del vencimiento. Si no avisa, tiene que devolver el depósito vacío ese día.""",
    """## 4. Precio
El alquiler es de $ 1.850.000 por mes. Se paga del 1 al 10 de cada mes, por transferencia.
## 5. Ajuste
El precio se ajusta cada 6 meses por la inflación publicada para ese período.
## 6. Atraso en el pago
Por cada día de atraso se suma un 0,3 % del alquiler. Después de 30 días de atraso, la propietaria puede terminar el contrato.
## 7. Garantía
La inquilina entrega una garantía de $ 3.700.000, equivalente a dos meses. Se devuelve dentro de los 30 días de terminado el contrato, descontando las roturas.""",
    """## 8. Gastos
La luz, el agua y la limpieza están a cargo de la inquilina. El impuesto inmobiliario y los arreglos del techo están a cargo de la propietaria.
## 9. Seguro
La inquilina tiene que mantener un seguro contra incendio por al menos $ 90.000.000 durante todo el contrato.
## 10. Terminación anticipada
Después de los primeros 6 meses, la inquilina puede irse antes avisando con 90 días. Si lo hace durante el primer año, paga un mes y medio de alquiler. Después del primer año, paga un mes.""",
]

POLICY = [
    """# Póliza de seguro de la camioneta
Aseguradora: Seguros La Lechuza (inventada). Póliza número 000-4821.
## Vehículo
Camioneta de reparto, patente ZZ 000 ZZ, modelo 2023.
## Vigencia
La póliza tiene vigencia desde el 15 de abril de 2026 hasta el 15 de abril de 2027.
## Cobertura
Cubre responsabilidad civil hasta $ 200.000.000, robo total o parcial, incendio y destrucción total. Los daños parciales por choque se cubren con una franquicia de $ 450.000 a cargo de la empresa.""",
    """## Qué no cubre
No cubre la mercadería transportada, los daños de quien maneje sin registro vigente ni los ocurridos fuera del país.
## Denuncias
Un choque o un robo se tiene que denunciar dentro de las 72 horas. Pasado ese plazo, la aseguradora puede rechazar el reclamo.
## Pago
El seguro cuesta $ 185.000 por mes y se debita el día 20.""",
]

CLEANING_A = """# Propuesta de limpieza: Brillo Norte
Servicio de limpieza para la oficina y el depósito de Ñandú Azul.
El servicio se presta tres veces por semana: lunes, miércoles y viernes.
El horario es de 7 a 10.
El precio es de $ 620.000 por mes.
Los productos de limpieza están incluidos.
Los vidrios se limpian una vez por mes.
El contrato dura 12 meses.
Se puede terminar avisando con 30 días.
La propuesta vence el 31 de enero de 2027."""

CLEANING_B = """# Propuesta de limpieza: Espuma Clara
Servicio de limpieza para la oficina y el depósito de Ñandú Azul.
El servicio se presta cinco veces por semana: de lunes a viernes.
El horario es de 18 a 20.
El precio es de $ 790.000 por mes.
Los productos de limpieza se cobran aparte, según lo que se use.
Los vidrios se limpian una vez por mes.
El contrato dura 6 meses.
Se puede terminar avisando con 15 días.
La propuesta vence el 15 de febrero de 2027."""

RULES = """# Reglamento interno
## Horario
La oficina trabaja de lunes a viernes, de 9 a 18. El depósito, de 8 a 17. Los sábados se trabaja de 9 a 13, por turnos.
## Trabajo desde casa
Quienes trabajan en la oficina pueden hacerlo desde su casa hasta dos días por semana, avisando el viernes anterior.
## Vacaciones
Hasta 5 años en la empresa corresponden 14 días corridos. De 5 a 10 años, 21 días. De 10 a 20 años, 28 días. Más de 20 años, 35 días.
Las vacaciones se piden con 45 días de anticipación. En diciembre no puede faltar más de un tercio de cada equipo a la vez.
## Licencias
Por mudanza corresponden 2 días. Por examen, 2 días por vez, con un máximo de 10 por año.
## Seguridad
En el depósito es obligatorio usar calzado de seguridad y chaleco. El autoelevador lo manejan solo las personas habilitadas.
## Gastos
Los gastos de hasta $ 50.000 los aprueba cada responsable. Los mayores, la gerencia. El comprobante se entrega dentro de los 10 días."""

PERMITS = """Habilitaciones y controles del depósito

La habilitación municipal del depósito vence el 30 de septiembre de 2027.
La recarga de los matafuegos vence el 12 de agosto de 2027.
El certificado de fumigación vence el 5 de marzo de 2027.
La revisión anual del autoelevador vence el 20 de mayo de 2027.

La fumigación la hace Control Hormiga (inventada) y se pide con 10 días de anticipación.
Quien lleva los controles es Martín.
"""

PRICES = [
    ("Yerba mate 1 kg", "Almacén", 5200, 340),
    ("Café molido 500 g", "Almacén", 9800, 120),
    ("Azúcar 1 kg", "Almacén", 1450, 610),
    ("Galletitas surtidas 400 g", "Almacén", 2300, 280),
    ("Agua mineral 2 l", "Bebidas", 1600, 450),
    ("Jugo de naranja 1 l", "Bebidas", 2750, 0),
    ("Detergente 750 ml", "Limpieza", 3100, 95),
    ("Lavandina 1 l", "Limpieza", 1900, 18),
    ("Papel higiénico x 4", "Limpieza", 3600, 210),
]

DELIVERY = [
    "REMITO 0001-00002817",
    "Proveedor: Molinos del Benteveo (inventado)",
    "Fecha: 18/12/2026",
    "",
    "120 bolsas de azúcar 1 kg",
    "60 paquetes de yerba mate 1 kg",
    "24 cajas de galletitas surtidas",
    "",
    "Faltaron 6 cajas de galletitas.",
    "Se entregan el 08/01/2027.",
    "Recibió: Sofía, depósito.",
]


def _parts(text: str) -> list[tuple[int, str]]:
    """Cada renglón, con su nivel: 1 y 2 son títulos."""
    found = []
    for line in text.splitlines():
        level = len(line) - len(line.lstrip("#"))
        found.append((level, line.lstrip("# ")))
    return found


def _pdf(title: str, pages: list[str]) -> bytes:
    output, styles, story = BytesIO(), getSampleStyleSheet(), []
    names = {0: "BodyText", 1: "Title", 2: "Heading2"}
    for number, page in enumerate(pages):
        if number:
            story.append(PageBreak())
        for level, text in _parts(page):
            story += [Paragraph(text, styles[names[level]]), Spacer(1, 6)]
    # Sin la fecha de hoy: sale siempre igual.
    SimpleDocTemplate(output, pagesize=A4, title=title, invariant=1).build(story)
    return output.getvalue()


def _word(text: str) -> bytes:
    output, document = BytesIO(), docx.Document()
    for level, line in _parts(text):
        document.add_heading(line, level) if level else document.add_paragraph(line)
    document.save(output)
    return output.getvalue()


def _excel() -> bytes:
    output = BytesIO()
    with xlsxwriter.Workbook(output, {"in_memory": True}) as book:
        sheet, bold = book.add_worksheet("Precios"), book.add_format({"bold": True})
        sheet.set_column(0, 0, 30)
        sheet.set_column(1, 3, 14)
        sheet.write_row(0, 0, ("Producto", "Rubro", "Precio", "Stock"), bold)
        for number, row in enumerate(PRICES, start=1):
            sheet.write_row(number, 0, row)
    return output.getvalue()


def _scan() -> bytes:
    """Una hoja escaneada: sin texto adentro, para que la lea la IA."""
    page = Image.new("RGB", (1000, 900), "#f4f1e8")
    draw = ImageDraw.Draw(page)
    draw.rectangle((40, 40, 960, 860), outline="#8a8577", width=3)
    for number, line in enumerate(DELIVERY):
        font = ImageFont.truetype(FONT, 38 if number == 0 else 30)
        draw.text((90, 90 + number * 66), line, fill="#23303a", font=font)
    output = BytesIO()
    page.rotate(-1.2, fillcolor="#d9d4c5", expand=True).save(output, "PNG")
    return output.getvalue()


def logo() -> bytes:
    image = Image.new("RGBA", (480, 160), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((10, 10, 150, 150), fill="#1f5f8b")
    draw.text((80, 80), "Ñ", fill="white", font=ImageFont.truetype(FONT, 88), anchor="mm")
    draw.text((172, 80), "Ñandú Azul", fill="#1f5f8b", font=ImageFont.truetype(FONT, 50), anchor="lm")
    output = BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def documents() -> list[tuple[str, str, bytes]]:
    """Carpeta, nombre y contenido. En la lista de la app, el último queda primero."""
    return [
        (TRADE, "Remito escaneado.png", _scan()),
        (TRADE, "Lista de precios.xlsx", _excel()),
        (STAFF, "Reglamento interno.docx", _word(RULES)),
        (CONTRACTS, "Habilitaciones y controles.txt", PERMITS.encode()),
        (CONTRACTS, "Propuesta de limpieza Espuma Clara.docx", _word(CLEANING_B)),
        (CONTRACTS, "Propuesta de limpieza Brillo Norte.docx", _word(CLEANING_A)),
        (CONTRACTS, "Póliza de la camioneta.pdf", _pdf("Póliza de la camioneta", POLICY)),
        (CONTRACTS, "Contrato de alquiler.pdf", _pdf("Contrato de alquiler", LEASE)),
    ]

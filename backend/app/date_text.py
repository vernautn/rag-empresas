"""Lee las fechas y los plazos escritos en un texto. Así no se confía en la cuenta de la IA."""

import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from itertools import product

MONTHS = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()
_MONTH_NUMBERS = {name[:3]: number for number, name in enumerate(MONTHS, start=1)} | {"set": 9}
_MONTH = (
    r"(ene(?:ro)?|feb(?:rero)?|mar(?:zo)?|abr(?:il)?|may(?:o)?|jun(?:io)?|jul(?:io)?|ago(?:sto)?"
    r"|se(?:p|t|pt)(?:iembre)?|oct(?:ubre)?|nov(?:iembre)?|dic(?:iembre)?)\b\.?"
)
_NUMERIC = re.compile(r"(?<![\d/.,-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?![\d/-]|[.,]\d)")
_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")
_WRITTEN = re.compile(
    rf"\b(\d{{1,2}}|primero|uno)\s*(?:º|°|ro\.?|er\.?)?(?:\s+días?)?[\s/-]+"
    rf"(?:del?\s+(?:mes\s+de\s+)?)?{_MONTH}[\s,/-]+(?:del?\s+)?(?:año\s+)?(\d{{4}})\b",
    re.IGNORECASE,
)
_NUMBER_WORDS = {
    word: number
    for number, words in {
        1: "un uno una", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete",
        8: "ocho", 9: "nueve", 10: "diez", 11: "once", 12: "doce", 15: "quince", 18: "dieciocho",
        20: "veinte", 24: "veinticuatro", 30: "treinta", 36: "treinta_y_seis",
        45: "cuarenta_y_cinco", 48: "cuarenta_y_ocho", 60: "sesenta", 90: "noventa",
        120: "ciento_veinte", 180: "ciento_ochenta",
    }.items()
    for word in words.split()
}  # fmt: skip
_DURATION = re.compile(
    r"\b(\d{1,3}|"
    + "|".join(sorted((w.replace("_", r"\s+") for w in _NUMBER_WORDS), key=len, reverse=True))
    + r")\s*(?:\(\s*(?:\d{1,3}|[a-záéíóú ]+)\s*\)\s*)?(días?|semanas?|mes(?:es)?|años?)\b"
    r"(\s+(?:h[áa]biles|laborables))?",
    re.IGNORECASE,
)
# Lo que hace pensar que un pedazo de texto dice cuándo vence algo.
_HINT = re.compile(
    r"\b(venc|caduc|expir|plazo|vigen|renov|renueva|pr[óo]rroga|prorrog|rescind|rescis|preaviso"
    r"|anticipaci[óo]n|garant[íi]a|hasta el|antes del|fecha l[íi]mite)",
    re.IGNORECASE,
)


def today() -> date:
    """En Argentina, esté donde esté el servidor. Ahí no se cambia la hora."""
    return datetime.now(timezone(timedelta(hours=-3))).date()


def dates_in(text: str) -> set[date]:
    """Primero el día y después el mes: 03/04/2027 es el 3 de abril."""
    found = set()
    for day, _, month, year in _NUMERIC.findall(text):
        found.add(_date(int(year) + 2000 * (len(year) == 2), int(month), int(day)))
    for year, month, day in _ISO.findall(text):
        found.add(_date(int(year), int(month), int(day)))
    for day, month, year in _WRITTEN.findall(text):
        number = int(day) if day.isdigit() else 1
        found.add(_date(int(year), _MONTH_NUMBERS[month[:3].lower()], number))
    return found - {None}


def calculated_dates(text: str) -> set[date]:
    """Las que salen de sumarle o restarle a una fecha de ese texto uno o dos de sus plazos.

    Dos, por "24 meses desde el 01/03/2026, avisando 60 días antes".
    """
    periods = [
        (_number(amount), unit[0].lower())
        for amount, unit, working in _DURATION.findall(text)
        if not working  # Contar los hábiles depende de los feriados.
    ]
    found = set()
    for start, (amount, unit) in product(dates_in(text), periods):
        end = _shift(start, amount, unit)
        found |= {end, _shift(start, -amount, unit)}
        if end:
            found |= {_shift(end, -other, other_unit) for other, other_unit in periods}
    return found - {None}


def says_when(text: str) -> bool:
    return bool(_HINT.search(text))


def has_dates(text: str) -> bool:
    return bool(dates_in(text) or _DURATION.search(text))


def _date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _number(text: str) -> int:
    return int(text) if text.isdigit() else _NUMBER_WORDS["_".join(text.lower().split())]


def _shift(start: date, amount: int, unit: str) -> date | None:
    try:
        if unit in "ds":
            return start + timedelta(days=amount * (7 if unit == "s" else 1))
        months = start.year * 12 + start.month - 1 + amount * (12 if unit == "a" else 1)
        year, month = divmod(months, 12)
        # Un mes después del 31 de enero es el último día de febrero.
        return date(year, month + 1, min(start.day, monthrange(year, month + 1)[1]))
    except (ValueError, OverflowError):
        return None

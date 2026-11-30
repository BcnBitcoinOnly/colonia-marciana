"""Hora del juego: todo en Europe/Madrid (nota transversal de la hora, D15)."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")


def medianoche(d: date) -> datetime:
    return datetime.combine(d, time(0), ZONA)


def medianoches(arranque: datetime, cierre: datetime) -> int:
    """Número de medianoches locales en (arranque, cierre].

    Con arranque a las 10:00 del día 1 y cierre a las 22:00 del día 5 son 4
    (D15). Es la m que usa el generador para la holgura del perecedero.
    """
    if arranque.tzinfo is None or cierre.tzinfo is None:
        raise ValueError("las fechas tienen que llevar zona horaria")
    if cierre <= arranque:
        raise ValueError("el cierre tiene que ser posterior al arranque")
    d = arranque.astimezone(ZONA).date() + timedelta(days=1)
    n = 0
    while medianoche(d) <= cierre:
        n += 1
        d += timedelta(days=1)
    return n


_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")


def formatear(dt: datetime) -> str:
    """«lunes 2 de noviembre a las 10:00 CET». Los textos públicos dicen CET (nota de la hora)."""
    l = dt.astimezone(ZONA)
    return f"{_DIAS[l.weekday()]} {l.day} de {_MESES[l.month - 1]} a las {l:%H:%M} CET"

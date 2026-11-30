"""Cantidades en centésimas enteras (plan técnico 2.1).

1 unidad = 100. Los bienes no perecederos van siempre en múltiplos de 100;
el perecedero admite cualquier entero de centésimas. Así el derretido a 2
decimales es exacto y «1,99 no cumple 2» es una comparación de enteros.
"""

import re

CENT = 100

_PATRON = re.compile(r"^([0-9]+)(?:[.,]([0-9]{1,2}))?$")


class ErrorCantidad(ValueError):
    pass


def parsear(texto: str, decimales: bool) -> int:
    """Convierte «2», «1,5» o «1.25» en centésimas. Admite coma o punto (D14.5)."""
    t = texto.strip()
    m = _PATRON.match(t)
    if not m:
        raise ErrorCantidad(f"«{texto}» no es una cantidad válida.")
    entero, frac = m.group(1), m.group(2)
    if frac is not None and not decimales:
        raise ErrorCantidad(f"«{texto}»: este bien solo admite cantidades enteras.")
    c = int(entero) * CENT + (int(frac.ljust(2, "0")) if frac else 0)
    if c <= 0:
        raise ErrorCantidad("La cantidad tiene que ser mayor que cero.")
    return c


def validar(c, decimales: bool) -> int:
    """Una cantidad que ya viene en centésimas (API de la Mini App): mismas reglas que parsear."""
    if not isinstance(c, int) or isinstance(c, bool):
        raise ErrorCantidad("La cantidad tiene que ser un número entero de centésimas.")
    if c <= 0:
        raise ErrorCantidad("La cantidad tiene que ser mayor que cero.")
    if not decimales and c % CENT:
        raise ErrorCantidad("Este bien solo admite cantidades enteras.")
    return c


def formatear(c: int) -> str:
    """Centésimas a texto con coma decimal (D14.5): 150 -> «1,50», 200 -> «2»."""
    signo = "-" if c < 0 else ""
    entero, resto = divmod(abs(c), CENT)
    if resto == 0:
        return f"{signo}{entero}"
    return f"{signo}{entero},{resto:02d}"

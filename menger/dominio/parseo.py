"""Parseo de los argumentos de /ofrecer, /dar y /cancelar.

Solo 1 bien por 1 bien, sin cestas (D14.4). Decimales solo en el perecedero,
con coma o punto (D14.5). Los mensajes de error van al jugador.
"""

import re
from dataclasses import dataclass

from .cantidades import ErrorCantidad, parsear as parsear_cantidad, validar as validar_cantidad
from .escenario import Escenario, normalizar

_USUARIO = re.compile(r"^@([A-Za-z0-9_]{1,32})$")


class ErrorParseo(ValueError):
    """`codigo` estable para el API (contrato v1.1, sección 3)."""

    def __init__(self, mensaje: str, codigo: str = "peticion_invalida"):
        super().__init__(mensaje)
        self.codigo = codigo


@dataclass(frozen=True)
class Oferta:
    da_bien: int
    da_cant: int  # centésimas
    pide_bien: int
    pide_cant: int
    destinatario: str | None  # username en minúsculas, sin @


@dataclass(frozen=True)
class Ajuste:
    destinatario: str
    bien: int
    cant: int  # con signo, centésimas
    motivo: str


@dataclass(frozen=True)
class Dar:
    destinatario: str
    bien: int
    cant: int


def _usuario(tok: str) -> str:
    m = _USUARIO.match(tok)
    if not m:
        raise ErrorParseo(f"«{tok}» no es un @usuario válido.")
    return m.group(1).lower()


def _cantidad_y_bien(cant: str, bien: str, esc: Escenario) -> tuple[int, int]:
    i = esc.resolver(bien)
    if i is None:
        quiza = esc.sugerir(bien)
        lista = ", ".join(b.nombre for b in esc.bienes)
        raise ErrorParseo(f"No conozco el bien «{bien}»." + (f" ¿Querías decir {quiza}?" if quiza else "")
                          + f" Bienes: {lista}.", "bien_desconocido")
    try:
        c = parsear_cantidad(cant, decimales=esc.bienes[i].perecedero)
    except ErrorCantidad as e:
        raise ErrorParseo(str(e), "cantidad_invalida") from None
    return i, c


USO_OFRECER = "Uso: /ofrecer <cantidad> <bien> por <cantidad> <bien> [@usuario]"
USO_DAR = "Uso: /dar @usuario <cantidad> <bien>"
USO_CANCELAR = "Uso: /cancelar <número de oferta>"
USO_AJUSTE = "Uso: /ajuste @usuario <+/-cantidad> <bien> <motivo>"


def parsear_ofrecer(args: str, esc: Escenario) -> Oferta:
    toks = args.split()
    if len(toks) not in (5, 6) or normalizar(toks[2]) != "por":
        raise ErrorParseo(USO_OFRECER)
    da_bien, da_cant = _cantidad_y_bien(toks[0], toks[1], esc)
    pide_bien, pide_cant = _cantidad_y_bien(toks[3], toks[4], esc)
    if da_bien == pide_bien:
        raise ErrorParseo("No puedes ofrecer un bien a cambio del mismo bien.", "mismo_bien")
    dest = _usuario(toks[5]) if len(toks) == 6 else None
    return Oferta(da_bien, da_cant, pide_bien, pide_cant, dest)


def parsear_dar(args: str, esc: Escenario) -> Dar:
    toks = args.split()
    if len(toks) != 3:
        raise ErrorParseo(USO_DAR)
    dest = _usuario(toks[0])
    bien, cant = _cantidad_y_bien(toks[1], toks[2], esc)
    return Dar(dest, bien, cant)


def parsear_cancelar(args: str) -> int:
    t = args.strip().lstrip("#")
    if not re.fullmatch(r"[0-9]+", t) or int(t) <= 0:
        raise ErrorParseo(USO_CANCELAR)
    return int(t)


def parsear_ajuste(args: str, esc: Escenario) -> Ajuste:
    toks = args.split(maxsplit=3)
    if len(toks) != 4 or toks[1][:1] not in "+-" or not toks[3].strip():
        raise ErrorParseo(USO_AJUSTE)
    dest = _usuario(toks[0])
    signo = -1 if toks[1][0] == "-" else 1
    bien, cant = _cantidad_y_bien(toks[1][1:], toks[2], esc)
    return Ajuste(dest, bien, signo * cant, toks[3].strip())


# --- entradas estructuradas (API de la Mini App, contrato v1.1) ---------------------------------


def _bien_y_centesimas(dato, esc: Escenario) -> tuple[int, int]:
    """{bien: inicial, cantidad_c: entero} -> (índice, centésimas), con las reglas de siempre."""
    if not isinstance(dato, dict) or not isinstance(dato.get("bien"), str):
        raise ErrorParseo("Falta el bien o la cantidad.")
    i = next((k for k, b in enumerate(esc.bienes) if b.inicial == dato["bien"]), None)
    if i is None:
        raise ErrorParseo(f"No hay ningún bien «{dato['bien']}». Bienes: "
                          + ", ".join(b.nombre for b in esc.bienes) + ".", "bien_desconocido")
    try:
        c = validar_cantidad(dato.get("cantidad_c"), decimales=esc.bienes[i].perecedero)
    except ErrorCantidad as e:
        raise ErrorParseo(f"{esc.bienes[i].nombre}: {e}", "cantidad_invalida") from None
    return i, c


def _destinatario(valor) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ErrorParseo("El destinatario tiene que ser un @usuario.")
    v = valor.strip()
    return None if not v else _usuario(v if v.startswith("@") else "@" + v)


def oferta_desde_datos(datos, esc: Escenario) -> Oferta:
    """Cuerpo de POST /api/ofertas -> Oferta, por las mismas validaciones que /ofrecer."""
    if not isinstance(datos, dict):
        raise ErrorParseo("Falta el cuerpo de la petición.")
    da_bien, da_cant = _bien_y_centesimas(datos.get("da"), esc)
    pide_bien, pide_cant = _bien_y_centesimas(datos.get("pide"), esc)
    if da_bien == pide_bien:
        raise ErrorParseo("No puedes ofrecer un bien a cambio del mismo bien.", "mismo_bien")
    return Oferta(da_bien, da_cant, pide_bien, pide_cant, _destinatario(datos.get("destinatario")))


def dar_desde_datos(datos, esc: Escenario) -> Dar:
    """Cuerpo de POST /api/dar -> Dar. Exige "confirmado": true (no tiene vuelta atrás)."""
    if not isinstance(datos, dict):
        raise ErrorParseo("Falta el cuerpo de la petición.")
    if datos.get("confirmado") is not True:
        raise ErrorParseo("Dar no tiene vuelta atrás: hay que confirmarlo antes.", "falta_confirmacion")
    bien, cant = _bien_y_centesimas({"bien": datos.get("bien"), "cantidad_c": datos.get("cantidad_c")}, esc)
    dest = _destinatario(datos.get("destinatario"))
    if dest is None:
        raise ErrorParseo("Falta el destinatario.")
    return Dar(dest, bien, cant)

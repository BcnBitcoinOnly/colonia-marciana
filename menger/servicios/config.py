"""Configuración de la partida: un TOML en data/ (contiene el tg_id del organizador; no va a git).

Ejemplo comentado en config/partida.example.toml.
"""

import ipaddress
import tomllib
from datetime import datetime
from pathlib import Path

from ..dominio import escenario
from ..dominio.calendario import ZONA
from ..generador.modelo import cargar_parametros
from .juego import ConfigPartida

RAIZ = Path(__file__).resolve().parents[2]


def _ruta(v: str) -> Path:
    p = Path(v)
    return p if p.is_absolute() else RAIZ / p


def _fecha(v) -> datetime:
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=ZONA)


def validar_escucha(valor) -> str:
    """«IP:puerto» para el API de la Mini App. Condición de diseño: solo en la
    IP de la red privada que se decida, nunca en 0.0.0.0 ni en ::. Sin nombres: una IP literal."""
    texto = str(valor).strip()
    host, _, puerto = texto.rpartition(":")
    host = host.strip("[]")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(f"api_escucha tiene que ser IP:puerto, con una IP literal: «{texto}»") from None
    if ip.is_unspecified:
        raise ValueError("api_escucha no puede ser 0.0.0.0 ni ::: el API escucha solo en la IP de WireGuard")
    if not puerto.isdigit() or not 1 <= int(puerto) <= 65535:
        raise ValueError(f"api_escucha: puerto no válido en «{texto}»")
    return f"[{ip}]:{puerto}" if ip.version == 6 else f"{ip}:{puerto}"


def cargar_config(ruta: str | Path) -> ConfigPartida:
    with open(ruta, "rb") as f:
        d = tomllib.load(f)
    faltan = [k for k in ("escenario", "modo", "arranque", "cierre", "admins", "dir_datos") if k not in d]
    if faltan:
        raise ValueError(f"faltan claves en {ruta}: {', '.join(faltan)}")
    if d["modo"] not in ("piloto", "real"):
        raise ValueError("modo tiene que ser «piloto» o «real»")
    if not d["admins"] or not all(isinstance(a, int) for a in d["admins"]):
        raise ValueError("admins tiene que ser una lista de tg_id (enteros)")
    viejas = [k for k in ("ingreso_diario", "prob_evento") if k in d]
    if viejas:
        raise ValueError(f"{', '.join(viejas)} eran del piloto C y ya no existen: el juego v2 repone hasta la "
                         "cantidad inicial cada noche (D29) y tiene un número fijo de eventos (D31, clave «eventos»)")
    opcionales = {k: d[k] for k in ("minimo_inscritos", "tope_alta", "ofertas_abiertas_max", "eventos",
                                    "altura_bloque_arranque", "bounty", "fecha_inscripcion", "fecha_charla") if k in d}
    for k in ("eventos", "altura_bloque_arranque"):
        if k in opcionales and (not isinstance(opcionales[k], int) or opcionales[k] < 0):
            raise ValueError(f"{k} tiene que ser un entero no negativo")
    if "api_escucha" in d:
        opcionales["api_escucha"] = validar_escucha(d["api_escucha"])
    if "url_miniapp" in d:
        if not str(d["url_miniapp"]).startswith("https://"):
            raise ValueError("url_miniapp tiene que empezar por https:// (Telegram solo abre Mini Apps con HTTPS)")
        opcionales["url_miniapp"] = d["url_miniapp"]
    return ConfigPartida(
        escenario=escenario.cargar(_ruta(d["escenario"])),
        modo=d["modo"],
        arranque=_fecha(d["arranque"]),
        cierre=_fecha(d["cierre"]),
        admins=tuple(d["admins"]),
        dir_datos=_ruta(d["dir_datos"]),
        parametros=cargar_parametros(_ruta(d["generador"])) if "generador" in d else None,
        **opcionales,
    )

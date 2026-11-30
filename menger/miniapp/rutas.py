"""Rutas del API de la Mini App como funciones puras sobre el dominio (contrato v1.1, sección 4).

Capa fina: traduce JSON a las MISMAS funciones del dominio que usan los comandos (D20) y los
errores del dominio a códigos HTTP. No hay reglas de juego aquí. La capa HTTP (aiohttp) solo
verifica el acceso, limita el ritmo y llama a `atender`.
"""

import json
import re
from datetime import timedelta

from ..almacen.db import iso, tx
from ..dominio import parseo
from ..servicios.juego import ErrorJuego
from . import vista

ESTADO_HTTP = {
    "peticion_invalida": 400, "bien_desconocido": 400, "cantidad_invalida": 400, "mismo_bien": 400,
    "a_ti_mismo": 400, "falta_confirmacion": 400,
    "no_inscrito": 403, "no_es_tuya": 403,
    "oferta_no_existe": 404, "usuario_no_existe": 404, "ruta_no_existe": 404,
    "partida_no_en_juego": 409, "oferta_no_abierta": 409, "oferta_propia": 409, "oferta_dirigida_a_otro": 409,
    "saldo_insuficiente": 409, "autor_sin_saldo": 409, "demasiadas_ofertas": 409,
}
VIDA_CLAVE = timedelta(hours=24)


def error(codigo: str, mensaje: str) -> tuple[int, dict]:
    return ESTADO_HTTP.get(codigo, 409), {"error": codigo, "mensaje": mensaje}


def _numero(texto: str) -> int | None:
    return int(texto) if re.fullmatch(r"[0-9]{1,9}", texto or "") else None


def _enrutar(juego, jugador, metodo: str, ruta: str, consulta: dict, cuerpo) -> tuple[int, dict]:
    yo = jugador["tg_id"]
    if metodo == "GET" and ruta == "/api/estado":
        desde = consulta.get("registro_desde")
        if desde is not None and _numero(desde) is None:
            return error("peticion_invalida", "registro_desde tiene que ser un número.")
        return 200, vista.estado(juego, jugador, _numero(desde) if desde is not None else None)
    if metodo == "POST" and ruta == "/api/ofertas":
        r = juego.ofrecer_datos(yo, parseo.oferta_desde_datos(cuerpo, juego.esc))
        return 201, {"oferta_id": r.datos["oferta_id"]}
    m = re.fullmatch(r"/api/ofertas/([0-9]{1,9})(/aceptar)?", ruta)
    if m and metodo == "POST" and m.group(2):
        r = juego.aceptar(yo, int(m.group(1)))
        if not r.ok:
            return error((r.datos or {}).get("error", "error_juego"), r.mensaje)
        return 200, {"numero": r.datos["numero"]}
    if m and metodo == "DELETE" and not m.group(2):
        juego.retirar_oferta(yo, int(m.group(1)))
        return 200, {"oferta_id": int(m.group(1)), "estado": "cancelada"}
    if metodo == "POST" and ruta == "/api/dar":
        r = juego.dar_datos(yo, parseo.dar_desde_datos(cuerpo, juego.esc))
        return 200, {"numero": r.datos["numero"]}
    return error("ruta_no_existe", f"{metodo} {ruta} no existe.")


def _guardada(juego, yo: int, clave: str):
    """La respuesta ya dada a esa clave de ese jugador, si es de las últimas 24 h."""
    f = juego.conn.execute("SELECT estado_http, cuerpo FROM idempotencia WHERE tg_id = ? AND clave = ? AND ts >= ?",
                           (yo, clave, iso(juego.reloj() - VIDA_CLAVE))).fetchone()
    return (f["estado_http"], json.loads(f["cuerpo"])) if f else None


def _guardar(juego, yo: int, clave: str, estado: int, cuerpo: dict):
    ahora = juego.reloj()
    with tx(juego.conn):
        juego.conn.execute("DELETE FROM idempotencia WHERE ts < ?", (iso(ahora - VIDA_CLAVE),))
        juego.conn.execute("INSERT OR REPLACE INTO idempotencia(tg_id, clave, estado_http, cuerpo, ts)"
                           " VALUES (?,?,?,?,?)", (yo, clave, estado, json.dumps(cuerpo, ensure_ascii=False),
                                                   iso(ahora)))


def atender(juego, jugador, metodo: str, ruta: str, consulta: dict | None = None, cuerpo=None,
            clave: str | None = None) -> tuple[int, dict]:
    """(estado HTTP, cuerpo JSON). `jugador` ya viene de acceso.jugador(): nunca del cuerpo."""
    yo = jugador["tg_id"]
    escribe = metodo in ("POST", "DELETE")
    if escribe and clave:
        if len(clave) > 128:
            return error("peticion_invalida", "Idempotency-Key demasiado larga.")
        previa = _guardada(juego, yo, clave)
        if previa is not None:
            return previa
    try:
        estado, cuerpo_r = _enrutar(juego, jugador, metodo, ruta, consulta or {}, cuerpo)
    except (ErrorJuego, parseo.ErrorParseo) as e:
        estado, cuerpo_r = error(getattr(e, "codigo", "error_juego"), str(e))
    if escribe and clave and estado < 500:
        _guardar(juego, yo, clave, estado, cuerpo_r)
    return estado, cuerpo_r

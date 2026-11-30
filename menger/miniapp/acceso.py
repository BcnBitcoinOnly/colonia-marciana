"""Quién eres en la Mini App (contrato v1.1, sección 2; requisito de diseño, 2026-10-01).

Solo juegan los invitados: toda ruta del API, también GET /api/estado, pasa por aquí.
- La identidad sale SOLO de initData verificado con el token del bot (HMAC-SHA256).
- Se ata por user.id, nunca por @handle: un handle se cambia o se reasigna, el id no.
- El id tiene que ser el de un jugador inscrito en ESTA partida (D17: la inscripción es la del bot).
Nada que mande el front (cuerpo, otras cabeceras) decide quién eres.

«signature» (Bot API 8.0+) ENTRA en el data_check_string de la validación con HMAC: solo se excluye
«hash». Comprobado con el primer initData real (2026-10-02); era el punto P11.
"""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl

VIGENCIA = timedelta(hours=24)
DESFASE_FUTURO = timedelta(minutes=5)   # relojes que se adelantan un poco


class ErrorAcceso(Exception):
    """codigo: init_data_invalido (401), init_data_caducado (401) o no_inscrito (403)."""

    ESTADO = {"init_data_invalido": 401, "init_data_caducado": 401, "no_inscrito": 403}

    def __init__(self, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.codigo, self.mensaje, self.estado = codigo, mensaje, self.ESTADO[codigo]


def _invalido():
    return ErrorAcceso("init_data_invalido", "No se ha podido comprobar quién eres. Abre la app desde Telegram.")


def firmar(campos: dict[str, str], token: str) -> str:
    """hash de initData para unos campos (lo usan las pruebas para fabricar initData válidos)."""
    datos = "\n".join(f"{k}={v}" for k, v in sorted(campos.items()))
    clave = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return hmac.new(clave, datos.encode(), hashlib.sha256).hexdigest()


def verificar(init_data: str | None, token: str, ahora: datetime, vigencia: timedelta = VIGENCIA) -> dict:
    """Devuelve el objeto «user» de initData si la firma y la fecha son buenas."""
    if not init_data:
        raise _invalido()
    try:
        pares = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise _invalido() from None
    campos = dict(pares)
    if len(campos) != len(pares):          # claves repetidas: no se adivina cuál vale
        raise _invalido()
    recibido = campos.pop("hash", "")
    # Comprobado con un initData real (2026-10-02): «signature» entra en el data_check_string;
    # solo se excluye «hash».
    if not hmac.compare_digest(firmar(campos, token), recibido):
        raise _invalido()
    try:
        fecha = datetime.fromtimestamp(int(campos["auth_date"]), timezone.utc)
        user = json.loads(campos["user"])
        uid = user["id"]
    except (KeyError, ValueError, TypeError):
        raise _invalido() from None
    if not isinstance(uid, int) or isinstance(uid, bool):
        raise _invalido()
    if fecha > ahora + DESFASE_FUTURO:
        raise _invalido()
    if ahora - fecha > vigencia:
        raise ErrorAcceso("init_data_caducado", "Tu sesión ha caducado. Cierra la app y vuelve a abrirla.")
    return user


def jugador(juego, init_data: str | None, token: str, ahora: datetime):
    """La fila de jugadores de esta partida para quien abre la app; si no lo es, no_inscrito.

    El @handle de initData no se mira: solo el id.
    """
    user = verificar(init_data, token, ahora)
    fila = juego.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (user["id"],)).fetchone()
    if fila is None:
        raise ErrorAcceso("no_inscrito", "No estás inscrito en esta partida. Para jugar, abre el bot y pulsa "
                          "Iniciar: el organizador aprobará tu solicitud. Si te dieron un código, escribe "
                          "/start y el código. Cuando estés dentro, vuelve a abrir la app.")
    return fila

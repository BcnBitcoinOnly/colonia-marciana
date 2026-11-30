"""Servidor HTTP del API de la Mini App, dentro del proceso del bot (D20).

Condiciones de diseño:
- escucha solo en `api_escucha` (una IP de red privada), nunca en 0.0.0.0;
- corre en el mismo event loop que python-telegram-bot, sin bloquearlo: las rutas llaman a
  funciones síncronas cortas sobre SQLite local, como los handlers del bot, y no ceden el
  bucle a mitad de una operación.

Capa fina: acceso (initData + inscrito), ritmo, JSON y despacho de la cola de salida tras
cada escritura, para que lo hecho desde la app salga en Mercado y Registro.
"""

import asyncio
import json
import logging

from aiohttp import web

from . import acceso, rutas
from .ritmo import Ritmo

log = logging.getLogger("menger.api")
TAM_MAXIMO = 16 * 1024
# Límites (contrato v1.1, sección 3): el proxy de delante no limita.
# Por IP, ANTES del HMAC y generoso: unas 30 personas en la misma wifi del local comparten IP
# y, sondeando cada 15 s, ya son unas 120 peticiones por minuto. Por jugador, DESPUÉS: 60 por minuto.
POR_IP_MINUTO = 600
POR_JUGADOR_MINUTO = 60
CABECERAS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _respuesta(estado: int, cuerpo: dict) -> web.Response:
    return web.json_response(cuerpo, status=estado, headers=CABECERAS,
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


def ip_origen(request: web.Request) -> str:
    """X-Real-IP la pone el proxy (sustituye la que mande el cliente). Solo el proxy llega al
    puerto (cortafuegos), así que es fiable; sin ella, la del par TCP."""
    return request.headers.get("X-Real-IP") or request.remote or "?"


def crear(juego, token: str, despachar, ritmo: Ritmo | None = None, ritmo_ip: Ritmo | None = None) -> web.Application:
    """`despachar`: corrutina sin argumentos que vacía la cola de salida hacia Telegram."""
    ritmo = ritmo or Ritmo(maximo=POR_JUGADOR_MINUTO)
    ritmo_ip = ritmo_ip or Ritmo(maximo=POR_IP_MINUTO)

    async def atender(request: web.Request) -> web.Response:
        if not ritmo_ip.permitir(ip_origen(request)):   # barato: antes de calcular ningún HMAC
            return _respuesta(429, {"error": "demasiadas_peticiones",
                                    "mensaje": "Demasiadas peticiones desde tu conexión. Espera un minuto."})
        try:
            jugador = acceso.jugador(juego, request.headers.get("X-Telegram-Init-Data"), token, juego.reloj())
        except acceso.ErrorAcceso as e:
            return _respuesta(e.estado, {"error": e.codigo, "mensaje": e.mensaje})
        if not ritmo.permitir(jugador["tg_id"]):
            return _respuesta(429, {"error": "demasiadas_peticiones",
                                    "mensaje": "Vas muy rápido. Espera un minuto y vuelve a intentarlo."})
        cuerpo = None
        if request.method == "POST" and request.can_read_body:
            try:
                cuerpo = await request.json()
            except (ValueError, UnicodeDecodeError):
                return _respuesta(*rutas.error("peticion_invalida", "El cuerpo no es JSON válido."))
        estado, salida = rutas.atender(juego, jugador, request.method, request.path, dict(request.query), cuerpo,
                                       request.headers.get("Idempotency-Key"))
        if request.method != "GET" and estado < 300:
            try:
                await despachar()
            except Exception:   # la cola se reintenta en el latido; la operación ya está hecha
                log.warning("no se pudo despachar la cola tras una escritura del API", exc_info=True)
        return _respuesta(estado, salida)

    app = web.Application(client_max_size=TAM_MAXIMO)
    app.router.add_route("*", "/api/{resto:.*}", atender)
    return app


class Servidor:
    """Arranca y para el API dentro del bucle de PTB (post_init / post_shutdown).

    Si deja de poder servir en su IP (por ejemplo, porque wg0 se reinicia y el socket se queda
    sin servir), llama a `al_perder` para que el proceso muera y systemd lo reinicie (petición
    de despliegue, 2026-10-01). Es mejor que un bot vivo con el API callado.
    """

    def __init__(self, app: web.Application, escucha: str, al_perder=None, cada: float = 30.0,
                 fallos_seguidos: int = 3, espera: float = 3.0):
        host, _, puerto = escucha.rpartition(":")
        self.app, self.host, self.puerto = app, host.strip("[]"), int(puerto)
        if self.host in ("", "0.0.0.0", "::"):
            raise ValueError("el API no escucha en todas las interfaces")
        self.al_perder, self.cada, self.fallos_seguidos, self.espera = al_perder, cada, fallos_seguidos, espera
        self.runner = None
        self._vigia = None

    async def arrancar(self):
        """Si no puede ligarse a la IP (aún no hay wg0), lanza: el arranque falla y systemd reintenta."""
        self.runner = web.AppRunner(self.app, access_log=None)   # sin log de accesos: no se registra initData
        await self.runner.setup()
        await web.TCPSite(self.runner, self.host, self.puerto).start()
        log.info("API de la Mini App escuchando en %s:%s", self.host, self.puerto)
        if self.al_perder is not None:
            self._vigia = asyncio.get_running_loop().create_task(self._vigilar())

    async def responde(self) -> bool:
        """¿Acepta conexiones en su IP y puerto? (conexión TCP a sí mismo, sin petición HTTP)."""
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(self.host, self.puerto), self.espera)
        except (OSError, asyncio.TimeoutError):
            return False
        w.close()
        try:
            await w.wait_closed()
        except OSError:
            pass
        return True

    async def _vigilar(self):
        seguidos = 0
        while True:
            await asyncio.sleep(self.cada)
            seguidos = 0 if await self.responde() else seguidos + 1
            if seguidos >= self.fallos_seguidos:
                log.error("el API ha perdido %s:%s; el proceso termina para que systemd lo reinicie",
                          self.host, self.puerto)
                self.al_perder()
                return

    async def parar(self):
        if self._vigia is not None:
            self._vigia.cancel()
            self._vigia = None
        if self.runner is not None:
            await self.runner.cleanup()
            self.runner = None

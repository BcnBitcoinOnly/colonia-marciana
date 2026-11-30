"""Adaptador de python-telegram-bot (probado con la 22.8, Bot API 10.0).

Arranque:

    TELEGRAM_BOT_TOKEN=<token del bot> .venv/bin/python -m menger.telegram.bot --config data/piloto/partida.toml

El token solo se lee de la variable de entorno. Long polling, sin webhook.

Pensado para un servicio que se arranca cada vez que arranca el host, mientras exista
data/<partida>/partida.toml. Por eso arrancar es
idempotente en cualquier estado de la partida (antes de la inscripción, a mitad o ya
cerrada): solo pone al día lo pendiente y nunca repite un cierre ni un mensaje enviado.
Un error de configuración sale con el código 2 (ver SALIDA_CONFIG).
"""

import argparse
import asyncio
import logging
import os
import sys
from datetime import time, timedelta
from pathlib import Path

from telegram import (BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats,
                      BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Update,
                      WebAppInfo)
from telegram.error import BadRequest, Forbidden, NetworkError, TelegramError
from telegram.ext import (Application, ApplicationBuilder, CallbackQueryHandler, ChatJoinRequestHandler,
                          CommandHandler, ContextTypes, Defaults)

from ..dominio.calendario import ZONA
from ..servicios.despacho import Despachador, ErrorPermanente
from ..servicios.config import RAIZ, cargar_config
from ..servicios.juego import ConfigIncompatible, Juego, ahora_utc
from . import rutas

log = logging.getLogger("menger.bot")

SALIDA_CONFIG = 2          # configuración inválida: reintentar no sirve de nada
SALIDA_API_PERDIDA = 3     # el API de la Mini App dejó de servir: systemd reinicia (Restart=on-failure)
PARTIDAS = ("piloto", "real")


class ErrorArranque(Exception):
    """El bot no puede arrancar con esta configuración."""


DESTINOS_GRUPO = {"registro": "tema_registro_id", "mercado": "tema_mercado_id",
                  "cantina": "tema_cantina_id", "general": None}


class MensajeroPTB:
    """Traduce la cola de salida a llamadas de la Bot API."""

    def __init__(self, bot, juego: Juego):
        self.bot, self.juego = bot, juego

    async def enviar(self, destino: str, payload: dict) -> int | None:
        try:
            return await self._enviar(destino, payload)
        except (Forbidden, BadRequest) as e:
            # Jugador que bloqueó al bot, mensaje ya editado, etc.: no se reintenta.
            raise ErrorPermanente(str(e)) from e

    async def _enviar(self, destino: str, payload: dict) -> int | None:
        texto = payload["texto"]
        if destino.startswith("privado:"):
            chat = int(destino.split(":", 1)[1])
            if "editar_oferta" in payload:   # oferta dirigida enviada por privado a su destinatario
                if payload.get("msg_id") is None:
                    raise ErrorPermanente("oferta sin mensaje")
                await self.bot.edit_message_text(chat_id=chat, message_id=payload["msg_id"], text=texto)
                return payload["msg_id"]
            if payload.get("enlace_grupo"):
                texto = texto.format(enlace=await self._enlace())
            teclado = _teclado(payload.get("teclado"))   # D48: Aprobar / Rechazar al organizador
            if payload.get("boton"):
                n = payload["oferta_id"]
                teclado = InlineKeyboardMarkup([[InlineKeyboardButton("Aceptar", callback_data=f"aceptar:{n}")]])
            m = await self.bot.send_message(chat_id=chat, text=texto, reply_markup=teclado)
            return m.message_id
        p = self.juego.partida()
        grupo = p["chat_grupo_id"]
        if destino not in DESTINOS_GRUPO:
            raise ErrorPermanente(f"destino desconocido: {destino}")
        if grupo is None:
            raise RuntimeError("grupo sin configurar: falta /aqui")  # pasajero: se reintenta
        if "editar_oferta" in payload:
            if payload.get("msg_id") is None:
                raise ErrorPermanente("oferta sin mensaje en Mercado")
            await self.bot.edit_message_text(chat_id=grupo, message_id=payload["msg_id"], text=texto)
            return payload["msg_id"]
        columna = DESTINOS_GRUPO[destino]
        hilo = p[columna] if columna else None
        if columna and hilo is None:
            raise RuntimeError(f"tema {destino} sin configurar: falta /aqui {destino}")
        teclado = None
        if payload.get("boton"):
            n = payload["oferta_id"]
            teclado = InlineKeyboardMarkup([[InlineKeyboardButton("Aceptar", callback_data=f"aceptar:{n}"),
                                             InlineKeyboardButton("Retirar", callback_data=f"retirar:{n}")]])
        modo = "HTML" if payload.get("formato") == "html" else None
        m = await self.bot.send_message(chat_id=grupo, message_thread_id=hilo, text=texto, reply_markup=teclado,
                                        parse_mode=modo)
        return m.message_id


    async def _enlace(self) -> str:
        """D17: enlace del grupo con solicitud de acceso; se crea una vez y se guarda."""
        p = self.juego.partida()
        if p["enlace_grupo"]:
            return p["enlace_grupo"]
        if p["chat_grupo_id"] is None:
            raise ErrorPermanente("enlace pedido sin grupo")
        enlace = await self.bot.create_chat_invite_link(chat_id=p["chat_grupo_id"], creates_join_request=True,
                                                         name="partida")
        self.juego.guardar_enlace(enlace.invite_link)
        return enlace.invite_link


def _teclado(filas) -> InlineKeyboardMarkup | None:
    if not filas:
        return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(t, callback_data=d) for t, d in fila] for fila in filas])


async def despachar(app: Application):
    """Una sola pasada a la vez: dos pasadas concurrentes podrían enviar dos veces."""
    async with app.bot_data["candado_salida"]:
        await app.bot_data["despachador"].despachar_async()


def _entrada(update: Update, args: str, bot: str | None = None) -> rutas.Entrada:
    u, chat, msg = update.effective_user, update.effective_chat, update.effective_message
    resp = msg.reply_to_message
    return rutas.Entrada(tg_id=u.id, username=u.username, nombre=u.full_name, privado=chat.type == "private",
                         chat_id=chat.id, thread_id=msg.message_thread_id if msg.is_topic_message else None,
                         args=args, responde_a=resp.message_id if resp else None, bot=bot)


def _grupo_ajeno(juego: Juego, chat, tg_id: int, nombre: str | None) -> bool:
    """Decisión de diseño (2026-09-26): solo se atiende el grupo de la partida.

    Los privados pasan siempre. Mientras la partida no tiene grupo, lo único que se
    atiende en un grupo es /aqui del organizador, que es lo que lo liga.
    """
    if chat is None or chat.type == "private":
        return False
    grupo = juego.partida()["chat_grupo_id"]
    if grupo is None:
        return not (nombre == "aqui" and tg_id in juego.cfg.admins)
    return chat.id != grupo


def _manejador(nombre: str):
    async def manejar(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user is None or update.effective_message is None:
            return
        juego: Juego = context.bot_data["juego"]
        if _grupo_ajeno(juego, update.effective_chat, update.effective_user.id, nombre):
            log.info("ignorado /%s desde el chat %s: no es el grupo de la partida", nombre, update.effective_chat.id)
            return
        texto = update.effective_message.text or ""
        args = texto.split(maxsplit=1)[1] if len(texto.split(maxsplit=1)) > 1 else ""
        e = _entrada(update, args, context.bot.username)
        for r in rutas.comando(juego, nombre, e):
            try:
                modo = "HTML" if r.html else None
                if r.privado:
                    await context.bot.send_message(chat_id=e.tg_id, text=r.texto, parse_mode=modo,
                                                   reply_markup=_teclado(r.teclado))
                else:
                    await context.bot.send_message(chat_id=e.chat_id, message_thread_id=e.thread_id,
                                                   text=r.texto, parse_mode=modo, reply_markup=_teclado(r.teclado))
            except Forbidden:
                log.warning("no se puede escribir en privado a %s", e.tg_id)
        await despachar(context.application)
    return manejar


async def _boton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat = q.message.chat if q.message else None
    if _grupo_ajeno(context.bot_data["juego"], chat, q.from_user.id, None):
        log.info("ignorado un botón desde el chat %s: no es el grupo de la partida", chat.id)
        return
    r = rutas.boton(context.bot_data["juego"], q.from_user.id, q.from_user.username, q.data or "",
                    q.message.message_id if q.message else None)
    if r.alerta:
        await q.answer(text=r.alerta[:200], show_alert=True)
    else:
        await q.answer()
    if r.editar is not None and q.message is not None:
        try:
            await q.edit_message_text(r.editar, reply_markup=_teclado(r.teclado))
        except TelegramError as e:   # mensaje ya editado, demasiado viejo o un corte de red
            log.info("no se pudo editar el mensaje del botón: %s", e)
    await despachar(context.application)


async def _solicitud(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """D17: solo entran al grupo los inscritos. De otros grupos, nada (filtro de grupo)."""
    req = update.chat_join_request
    juego: Juego = context.bot_data["juego"]
    if req.chat.id != juego.partida()["chat_grupo_id"]:
        log.info("ignorada una solicitud de entrada al chat %s: no es el grupo de la partida", req.chat.id)
        return
    if juego.inscrito(req.from_user.id):
        await req.approve()
        log.info("solicitud aprobada: %s está inscrito", req.from_user.id)
    else:
        await req.decline()
        log.info("solicitud rechazada: %s no está inscrito", req.from_user.id)


async def _error(update: object, context: ContextTypes.DEFAULT_TYPE):
    """Los cortes de red del long polling son pasajeros y PTB reintenta: una línea, sin traza."""
    if isinstance(context.error, NetworkError):
        log.warning("corte de red con Telegram (se reintenta): %s", context.error)
        return
    log.error("error no previsto", exc_info=context.error)


async def tick(context: ContextTypes.DEFAULT_TYPE):
    """Medianoche, cierre y cola de salida. Idempotente: se puede llamar de más."""
    context.bot_data["juego"].tick()
    await despachar(context.application)


def construir(juego: Juego, token: str, request=None) -> Application:
    b = (ApplicationBuilder().token(token).defaults(Defaults(tzinfo=ZONA)).concurrent_updates(False)
         .post_init(al_arrancar).post_shutdown(al_parar))
    if request is not None:
        b = b.request(request).get_updates_request(request)
    app = b.build()
    app.bot_data["juego"] = juego
    app.bot_data["despachador"] = Despachador(juego.conn, MensajeroPTB(app.bot, juego), avisar=juego.cfg.admins)
    app.bot_data["candado_salida"] = asyncio.Lock()
    for nombre in rutas.COMANDOS:
        app.add_handler(CommandHandler(nombre, _manejador(nombre)))
    app.add_handler(CallbackQueryHandler(_boton, pattern=r"^(aceptar|retirar|ok|no):\d+$|^of(:\w+)*$|^ins:(si|no):\d+$"))
    app.add_handler(ChatJoinRequestHandler(_solicitud))
    app.add_error_handler(_error)
    if juego.cfg.api_escucha:
        from ..miniapp import servidor   # solo si la partida usa la Mini App (aiohttp)
        api = servidor.crear(juego, token, lambda: despachar(app))
        def perdido():
            app.bot_data["api_perdida"] = True
            app.stop_running()          # run_polling vuelve y main sale con SALIDA_API_PERDIDA
        app.bot_data["api"] = servidor.Servidor(api, juego.cfg.api_escucha, al_perder=perdido)
    return app


def programar(app: Application, juego: Juego):
    """Medianoche a las 00:00:05 de Madrid, mensaje de la mañana a las 08:00:05 (D39), aviso de lo
    que falta a las 20:00:05 (D42), cierre a su hora y un latido cada 30 s por si acaso."""
    jq = app.job_queue
    jq.run_daily(tick, time(0, 0, 5, tzinfo=ZONA), name="medianoche")
    jq.run_daily(tick, time(8, 0, 5, tzinfo=ZONA), name="manana")
    jq.run_daily(tick, time(20, 0, 5, tzinfo=ZONA), name="aviso")   # D42
    if juego.cfg.cierre > juego.reloj():
        jq.run_once(tick, juego.cfg.cierre + timedelta(seconds=1), name="cierre")
    jq.run_repeating(tick, interval=30, first=5, name="latido")


async def al_arrancar(app: Application):
    """Nada más arrancar: pone al día medianoches y cierre pendientes y vacía la cola.

    En una partida sin arrancar o ya cerrada y completa no hace nada: ni eventos ni mensajes.
    """
    juego: Juego = app.bot_data["juego"]
    juego.tick()
    await despachar(app)
    try:
        await configurar_menu(app.bot, juego)
    except Exception as e:   # sin menú se puede jugar igual
        log.warning("no se pudo configurar el menú de comandos: %s", e)
    if "api" in app.bot_data:
        await app.bot_data["api"].arrancar()   # si no puede escuchar, el arranque falla y se ve en el log
    p = juego.partida()
    pend = juego.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0]
    log.info("arrancado: partida %s/%s en estado %s, %s mensajes pendientes",
             p["escenario_id"], p["modo"], p["estado"], pend)


async def al_parar(app: Application):
    if "api" in app.bot_data:
        await app.bot_data["api"].parar()


ADMIN_MENU = {
    "estado": "Organizador: estado de la partida",
    "codigos": "Organizador: crea códigos. Ej.: /codigos 5",
    "cerrar_inscripcion": "Organizador: cierra la inscripción y genera el reparto",
    "arrancar": "Organizador: arranca la partida",
    "pausar": "Organizador: pausa el comercio",
    "reanudar": "Organizador: reanuda el comercio",
    "ajuste": "Organizador: corrige un saldo. Ej.: /ajuste @ana +1 <bien> <motivo>",
    "exportar": "Organizador: exporta los datos",
    "aqui": "Organizador: liga este tema. Ej.: /aqui mercado",
    "publicar_reglamento": "Organizador: publica el reglamento en General",
    "plan_b": "Organizador: ofertas también en Mercado (on) o solo en la app (off)",
    "pendientes": "Organizador: solicitudes sin código por resolver",
}


def menu(juego: Juego) -> dict[str, list[tuple[str, str]]]:
    """D18 (2026-09-28): sin sinónimos; /mercado contesta por privado."""
    esc = juego.esc
    per = esc.bienes[esc.perecedero].nombre.lower()
    otro = esc.bienes[esc.no_perecederos[0]].nombre.lower()
    otro2 = esc.bienes[esc.no_perecederos[1]].nombre.lower()
    ofrecer = ("ofrecer", f"Publica una oferta. Ej.: /ofrecer 2 {per} por 1 {otro}")
    mercado_g = ("mercado", "Ofertas abiertas (te lo envío por privado)")
    jugador = [("encargo", "Tu encargo de hoy y lo que te falta (se entrega a medianoche)"),
               ("inventario", "Lo que tienes"),
               ("clasificacion", "Días cumplidos de cada uno"),
               ("dar", f"Da algo sin pedir nada. Ej.: /dar @ana 1 {otro2}"),
               ("cancelar", "Retira una oferta tuya. Ej.: /cancelar 3"),
               ("mercado", "Ofertas abiertas"),
               ("reglamento", "Las reglas del juego")]
    admin = jugador + [(c, ADMIN_MENU[c]) for c in rutas.ADMIN]
    if juego.cfg.url_miniapp:
        # D20, ajuste de D18: con la Mini App, los comandos son un plan B oculto. El menú se
        # queda en /reglamento y el botón de menú del privado abre la app.
        reglamento = [("reglamento", "Las reglas del juego")]
        return {"grupo": reglamento, "privado": reglamento,
                "admin": reglamento + [(c, ADMIN_MENU[c]) for c in rutas.ADMIN]}
    return {"grupo": [ofrecer, mercado_g], "privado": jugador, "admin": admin}


async def configurar_menu(bot, juego: Juego):
    m = menu(juego)
    cmds = {k: [BotCommand(c, d) for c, d in v] for k, v in m.items()}
    if juego.cfg.url_miniapp:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp("Jugar", WebAppInfo(juego.cfg.url_miniapp)))
    await bot.set_my_commands(cmds["grupo"], scope=BotCommandScopeAllGroupChats())
    await bot.set_my_commands(cmds["privado"], scope=BotCommandScopeAllPrivateChats())
    for a in juego.cfg.admins:
        try:
            await bot.set_my_commands(cmds["admin"], scope=BotCommandScopeChat(chat_id=a))
        except TelegramError as e:   # «Chat not found»: el admin aún no ha escrito al bot
            log.warning("sin menú de organizador para %s hasta que escriba al bot y se reinicie: %s", a, e)


def validar_despliegue(ruta_config: Path, dir_datos: Path, raiz: Path = RAIZ):
    """Lo que exige el despliegue: datos en data/piloto o data/real, y la
    configuración dentro de su propio directorio de datos (así un bot no escribe
    nunca en la partida del otro)."""
    permitidos = [(raiz / "data" / n).resolve() for n in PARTIDAS]
    d = Path(dir_datos).resolve()
    if d not in permitidos:
        raise ErrorArranque(f"dir_datos tiene que ser data/piloto o data/real, no {dir_datos}")
    if Path(ruta_config).resolve() != d / "partida.toml":
        raise ErrorArranque(f"la configuración tiene que estar en {d / 'partida.toml'}, no en {ruta_config}")


def preparar(ruta_config, token: str, request=None, reloj=ahora_utc, raiz: Path = RAIZ):
    """Todo el arranque salvo el long polling. Lo usan main y las pruebas."""
    try:
        cfg = cargar_config(ruta_config)
    except (OSError, ValueError) as e:     # tomllib.TOMLDecodeError es un ValueError
        raise ErrorArranque(f"no se puede leer {ruta_config}: {e}") from e
    validar_despliegue(Path(ruta_config), cfg.dir_datos, raiz)
    cfg.dir_datos.mkdir(parents=True, exist_ok=True)
    try:
        juego = Juego.abrir(cfg.dir_datos / "partida.sqlite", cfg, reloj)
    except ConfigIncompatible as e:
        raise ErrorArranque(str(e)) from e
    app = construir(juego, token, request)
    programar(app, juego)
    return app, juego


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="menger.telegram.bot")
    ap.add_argument("--config", required=True)
    a = ap.parse_args(argv)
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("error: falta TELEGRAM_BOT_TOKEN (pásalo como variable de entorno)", file=sys.stderr)
        return 1
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # la URL lleva el token
    logging.getLogger("apscheduler").setLevel(logging.WARNING)  # una línea por latido sobra
    try:
        app, _ = preparar(a.config, token)
    except ErrorArranque as e:
        log.error("no arranco: %s", e)
        return SALIDA_CONFIG
    app.run_polling(allowed_updates=["message", "callback_query", "chat_join_request"])
    if app.bot_data.get("api_perdida"):
        return SALIDA_API_PERDIDA
    return 0


if __name__ == "__main__":
    sys.exit(main())

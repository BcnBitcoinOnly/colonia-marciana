"""Qué hace cada comando y a quién se responde. Sin python-telegram-bot: se prueba solo.

Reglas de respuesta (plan técnico 4.3):
- Inventario, encargo, reglamento y cualquier error: siempre en privado.
- Ofrecer, cancelar y dar desde el grupo: el resultado ya se ve en Mercado o Registro;
  la confirmación va en privado.
- /mercado: siempre por privado (lista de mejoras de uso, 9).
- /dar y el asistente de /ofrecer piden confirmación con botones (mejoras 3 y 6).
- Comandos de admin: solo por privado, salvo /aqui, que se escribe dentro del tema.
"""

from dataclasses import dataclass

from ..dominio.cantidades import formatear
from ..dominio.parseo import ErrorParseo
from ..dominio.reglamento import a_html
from ..servicios.juego import ErrorJuego, Juego


@dataclass(frozen=True)
class Entrada:
    tg_id: int
    username: str | None
    nombre: str | None
    privado: bool
    chat_id: int
    thread_id: int | None
    args: str
    responde_a: int | None = None   # message_id al que responde (contraoferta, mejora 4)
    bot: str | None = None          # @usuario del bot, para los enlaces directos de /codigos


@dataclass(frozen=True)
class Respuesta:
    texto: str
    privado: bool = True   # False: en el mismo chat y tema donde se escribió
    html: bool = False
    teclado: tuple | None = None   # filas de (texto, callback_data)


@dataclass(frozen=True)
class BotonResultado:
    alerta: str | None = None      # aviso emergente para quien pulsa
    editar: str | None = None      # nuevo texto del mensaje pulsado (sin teclado si teclado es None)
    teclado: tuple | None = None


AYUDA = ("Comandos: /ofrecer <cantidad> <bien> por <cantidad> <bien> [@usuario], /retirar <n>, "
         "/dar @usuario <cantidad> <bien>, /encargo, /inventario, /clasificacion, /mercado, /reglamento.")

JUGADOR = ("start", "ofrecer", "cancelar", "dar", "inventario", "encargo", "clasificacion", "mercado", "reglamento",
           "ayuda")
# Mejoras 3 y 5; /objetivo era el nombre del encargo único y sigue valiendo (juego v2).
SINONIMOS = {"oferta": "ofrecer", "ofrece": "ofrecer", "retirar": "cancelar", "objetivo": "encargo"}
ADMIN = ("estado", "codigos", "cerrar_inscripcion", "arrancar", "pausar", "reanudar", "ajuste",
         "exportar", "aqui", "publicar_reglamento", "plan_b", "pendientes")
COMANDOS = JUGADOR + ADMIN + tuple(SINONIMOS)


def _estado(j: Juego) -> str:
    p = j.partida()
    n = j.conn.execute("SELECT COUNT(*) FROM jugadores").fetchone()[0]
    cod, usados = j.conn.execute("SELECT COUNT(*), COUNT(tg_id) FROM codigos").fetchone()
    pend = j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0]
    temas = ", ".join(f"{t}={'sí' if p[f'tema_{t}_id'] else 'NO'}" for t in j.temas())
    return (f"Estado: {p['estado']}. Modo: {p['modo']}. Inscritos: {n}. Códigos usados: {usados} de {cod}. Medianoches: {p['medianoches']}. "
            f"Grupo: {p['chat_grupo_id'] or 'NO'}. Temas: {temas}. Mensajes pendientes: {pend}.")


CODIGOS_POR_MENSAJE = 40   # con enlace, 200 códigos no caben en un mensaje (4096 caracteres)


def _codigos(codigos: list[str], bot: str | None) -> list[Respuesta]:
    """Cada código con su enlace directo: al tocarlo, Telegram manda «/start CODIGO» al bot."""
    lineas = [f"{c} https://t.me/{bot}?start={c}" if bot else c for c in codigos]
    trozos = [lineas[i:i + CODIGOS_POR_MENSAJE] for i in range(0, len(lineas), CODIGOS_POR_MENSAJE)]
    return [Respuesta(("Códigos nuevos:\n" if i == 0 else "") + "\n".join(t)) for i, t in enumerate(trozos)]


def comando(j: Juego, nombre: str, e: Entrada) -> list[Respuesta]:
    try:
        return _comando(j, nombre, e)
    except (ErrorJuego, ErrorParseo) as err:
        return [Respuesta(str(err))]


def _comando(j: Juego, nombre: str, e: Entrada) -> list[Respuesta]:
    nombre = SINONIMOS.get(nombre, nombre)
    if e.username and j.conn.execute(
            "SELECT 1 FROM jugadores WHERE tg_id = ? AND username != ?", (e.tg_id, e.username)).fetchone():
        j.actualizar_usuario(e.tg_id, e.username)
    if nombre in ADMIN and nombre != "aqui" and not e.privado:
        return [Respuesta("Los comandos de organizador van por privado.")]

    if nombre == "start":
        if not e.privado:
            return []
        if not e.args.strip():   # D48: sin código, solicitud al organizador
            return [Respuesta(j.solicitar(e.tg_id, e.username, e.nombre).mensaje)]
        return [Respuesta(j.inscribir(e.tg_id, e.username, e.nombre, e.args.strip()).mensaje)]
    if nombre == "ofrecer":
        if not e.args.strip():
            texto, teclado = asistente(j, e.tg_id, "of")
            return [Respuesta(texto, teclado=teclado)]
        args = e.args
        if e.responde_a is not None and not e.privado and "@" not in args:
            autor = j.autor_de_mensaje(e.responde_a)
            if autor and autor["tg_id"] != e.tg_id:
                args = f"{args} @{autor['username']}"   # contraoferta (mejora 4)
        return [Respuesta(j.ofrecer(e.tg_id, args).mensaje)]
    if nombre == "cancelar":
        return [Respuesta(j.cancelar(e.tg_id, e.args).mensaje)]
    if nombre == "dar":
        cid, texto = j.preparar_dar(e.tg_id, e.args)
        return [Respuesta(texto, teclado=((("Sí, dar", f"ok:{cid}"), ("No", f"no:{cid}")),))]
    if nombre == "inventario":
        return [Respuesta(j.inventario(e.tg_id))]
    if nombre == "encargo":
        return [Respuesta(j.encargo(e.tg_id))]
    if nombre == "clasificacion":
        return [Respuesta(j.clasificacion_privada(e.tg_id))]
    if nombre == "mercado":
        return [Respuesta(j.mercado(e.tg_id))]
    if nombre == "reglamento":
        return [Respuesta(a_html(parte), html=True) for parte in j.partes_reglamento()]
    if nombre == "ayuda":
        return [Respuesta(AYUDA)]

    # Organizador
    if nombre == "aqui":
        r = j.fijar_tema(e.tg_id, e.chat_id, e.thread_id, e.args)
        return [Respuesta(r.mensaje)]
    j._es_admin(e.tg_id)
    if nombre == "estado":
        return [Respuesta(_estado(j))]
    if nombre == "codigos":
        n = int(e.args) if e.args.strip().isdigit() else 0
        if not 0 < n <= 200:
            return [Respuesta("Uso: /codigos <cuántos> (1-200)")]
        return _codigos(j.crear_codigos(n), e.bot)
    if nombre == "pendientes":
        avisos = j.pendientes(e.tg_id)
        if not avisos:
            return [Respuesta("No hay solicitudes pendientes.")]
        return [Respuesta(a["texto"], teclado=tuple(tuple(map(tuple, f)) for f in a["teclado"])) for a in avisos]
    if nombre == "cerrar_inscripcion":
        return [Respuesta(j.cerrar_inscripcion(e.tg_id).mensaje)]
    if nombre == "arrancar":
        return [Respuesta(j.arrancar(e.tg_id).mensaje)]
    if nombre == "pausar":
        return [Respuesta(j.pausar(e.tg_id).mensaje)]
    if nombre == "reanudar":
        return [Respuesta(j.reanudar(e.tg_id).mensaje)]
    if nombre == "ajuste":
        return [Respuesta(j.ajuste(e.tg_id, e.args).mensaje)]
    if nombre == "exportar":
        return [Respuesta(f"Exportado en {j.exportar()}")]
    if nombre == "plan_b":
        return [Respuesta(j.plan_b(e.tg_id, e.args).mensaje)]
    if nombre == "publicar_reglamento":
        return [Respuesta(j.publicar_reglamento(e.tg_id).mensaje)]
    return [Respuesta(AYUDA)]


BOTON_VIEJO = "Ese botón es de una oferta que ya no existe."
MAX_ASISTENTE = 5   # cantidades que ofrece el asistente como botones


def _oferta_de_su_mensaje(j: Juego, n: int, msg_id: int | None):
    """Decisión de diseño (2026-09-27): un botón de oferta solo vale en el mensaje de esa oferta."""
    o = j.conn.execute("SELECT autor, msg_mercado_id FROM ofertas WHERE id = ?", (n,)).fetchone()
    if msg_id is None or o is None or o["msg_mercado_id"] != msg_id:
        raise ErrorJuego(BOTON_VIEJO)
    return o


def asistente(j: Juego, tg_id: int, data: str) -> tuple[str, tuple]:
    """/ofrecer guiado con botones (mejora 3). El estado viaja en callback_data:
    of -> of:<da> -> of:<da>:<n> -> of:<da>:<n>:<pide> -> of:<da>:<n>:<pide>:<m> (confirmación)."""
    j._jugador(tg_id)
    j._en_juego()
    esc = j.esc
    partes = data.split(":")[1:]
    nombres = {b.inicial: b.nombre for b in esc.bienes}
    cancelar = (("Cancelar", "of:x"),)
    if any(p not in nombres and not p.isdigit() for p in partes) or len(partes) > 4:
        raise ErrorJuego("Botón desconocido.")
    saldos = j.saldos(tg_id)
    if not partes:
        botones = [(f"{nombres[b]} ({formatear(saldos[b])})", f"of:{b}") for b in nombres if saldos.get(b, 0) >= 100]
        if not botones:
            raise ErrorJuego("No tienes nada entero que ofrecer.")
        return "¿Qué das?", tuple(botones[i:i + 3] for i in range(0, len(botones), 3)) + (cancelar,)
    da = partes[0]
    if len(partes) == 1:
        tope = min(MAX_ASISTENTE, saldos.get(da, 0) // 100)
        return (f"¿Cuánto {nombres[da]} das?",
                (tuple((str(n), f"of:{da}:{n}") for n in range(1, tope + 1)), cancelar))
    n = partes[1]
    if len(partes) == 2:
        otros = [(nombres[b], f"of:{da}:{n}:{b}") for b in nombres if b != da]
        return (f"Das {n} {nombres[da]}. ¿Qué pides a cambio?",
                tuple(otros[i:i + 3] for i in range(0, len(otros), 3)) + (cancelar,))
    pide = partes[2]
    if len(partes) == 3:
        return (f"Das {n} {nombres[da]}. ¿Cuánto {nombres[pide]} pides?",
                (tuple((str(m), f"of:{da}:{n}:{pide}:{m}") for m in range(1, MAX_ASISTENTE + 1)), cancelar))
    cid, texto = j.preparar_oferta(tg_id, f"{n} {da} por {partes[3]} {pide}")
    return texto, ((("Publicar", f"ok:{cid}"), ("Cancelar", f"no:{cid}")),)


def boton(j: Juego, tg_id: int, username: str | None, data: str, msg_id: int | None) -> BotonResultado:
    """Botones: Aceptar y Retirar en Mercado; asistente y confirmaciones por privado."""
    try:
        if username and j.conn.execute(
                "SELECT 1 FROM jugadores WHERE tg_id = ? AND username != ?", (tg_id, username)).fetchone():
            j.actualizar_usuario(tg_id, username)
        tipo, _, resto = data.partition(":")
        if tipo in ("aceptar", "retirar") and resto.isdigit():
            n = int(resto)
            o = _oferta_de_su_mensaje(j, n, msg_id)
            if tipo == "aceptar":
                return BotonResultado(alerta=j.aceptar(tg_id, n).mensaje)
            if o["autor"] != tg_id:
                return BotonResultado(alerta="Solo quien publicó la oferta puede retirarla.")
            return BotonResultado(alerta=j.cancelar(tg_id, str(n)).mensaje)
        if tipo == "of":
            if resto == "x":
                return BotonResultado(editar="Vale, no publico nada.")
            texto, teclado = asistente(j, tg_id, data)
            return BotonResultado(editar=texto, teclado=teclado)
        if tipo == "ins":   # D48: Aprobar / Rechazar una solicitud sin código
            decision, _, quien = resto.partition(":")
            if decision in ("si", "no") and quien.isdigit():
                r = j.resolver_solicitud(tg_id, int(quien), decision == "si")
                return BotonResultado(editar=r.mensaje)
        if tipo in ("ok", "no") and resto.isdigit():
            r = j.confirmar(tg_id, int(resto), tipo == "ok")
            return BotonResultado(alerta=r.mensaje, editar=r.mensaje)
        return BotonResultado(alerta="Botón desconocido.")
    except (ErrorJuego, ErrorParseo) as err:
        return BotonResultado(alerta=str(err))

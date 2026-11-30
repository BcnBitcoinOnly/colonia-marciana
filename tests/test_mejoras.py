"""Lista de mejoras tras la primera prueba con Telegram real (2026-10-01).

D16 (reglamento), D17 (acceso al grupo), D18 (menú), D19 (singular y plural), la lista de
mejoras de uso de diseno-funcional.md (con su encaje con D18), el consejo de fijar
los chats y los logs sin ruido. Contra el Telegram falso, por el código real de PTB.
"""

import logging
import sqlite3

import pytest

from menger.almacen import db
from menger.dominio import escenario, reglamento
from menger.dominio.parseo import ErrorParseo, parsear_ofrecer
from menger.servicios import textos
from menger.servicios.juego import Juego
from menger.telegram import bot as mbot
from menger.telegram import rutas
from menger.telegram.ensayo import TEMAS
from menger.telegram.falso_http import TOKEN_FALSO, TelegramHTTPFalso
from apoyo import ADMIN, Reloj, config, partida
from conftest import RAIZ
from test_telegram import correr, montar


def eventos(j):
    return j.conn.execute("SELECT COUNT(*) FROM eventos").fetchone()[0]


async def pulsar(app, tg, tg_id, msg, data=None):
    await app.process_update(tg.pulsar(app.bot, tg_id, f"jug{tg_id}", msg.message_id, data))


# --- D19 y sugerencias ------------------------------------------------------------------------


def test_d19_singular_y_plural(marte, aldea):
    assert aldea.resolver("semilla") == aldea.resolver("Semillas") == aldea.resolver("s")
    assert aldea.resolver("leches") == aldea.resolver("leche")
    assert marte.resolver("espora") == marte.resolver("ESPORAS")
    assert marte.resolver("hielos") == marte.resolver("hielo") == 0
    assert marte.resolver("regolitos") == marte.resolver("Regolito")
    o = parsear_ofrecer("2 semilla por 1 tintes", aldea)
    assert (o.da_bien, o.pide_bien) == (aldea.resolver("Semillas"), aldea.resolver("Tinte"))


def test_d19_variantes_y_escenarios_sin_choques(marte, aldea):
    assert escenario.variantes("Semillas") == {"semillas", "semilla", "semillases", "semillass"}
    assert "leche" in escenario.variantes("Leches") and "pan" in escenario.variantes("Panes")
    assert {"hielo", "hielos", "hieloes"} == escenario.variantes("Hielo")
    # Dos nombres que solo se distinguen en singular o plural comparten inicial, y eso ya se
    # rechaza; la comprobación de D19 queda como red por si cambia la regla de las iniciales.
    for esc in (marte, aldea):
        formas = [escenario.variantes(b.nombre) | {b.inicial.lower()} for b in esc.bienes]
        assert all(not (formas[i] & formas[k]) for i in range(6) for k in range(i + 1, 6))


def test_mejora_2_sugerencia_y_ejemplo_con_sus_bienes(tmp_path):
    j, _ = partida(tmp_path)
    with pytest.raises(ErrorParseo) as e:
        j.ofrecer(1, "1 musgp por 1 hielo")
    t = str(e.value)
    assert "¿Querías decir Musgo?" in t and "Bienes: Hielo, Musgo" in t
    # D44: ni el perecedero (Hielo) ni 1 a 1. Da Esporas (tiene 3) y pide Musgo (le falta).
    assert "Ejemplo con tus bienes: /ofrecer 2 esporas por 3 musgo" in t
    with pytest.raises(ErrorParseo, match="Ejemplo con tus bienes: /dar @usuario 1 esporas"):
        j.dar(1, "@jug2 hielo")


def test_d44_el_ejemplo_no_usa_el_bien_de_alta_demanda(tmp_path):
    """Con Musgo de alta demanda, el ejemplo pide Fibra, el siguiente bien que le falta."""
    j, _ = partida(tmp_path)
    j.conn.execute("UPDATE partida SET bien_alta_demanda = 'M'")
    assert j._ejemplo(1) == ("Esporas", "Fibra")
    j.conn.execute("UPDATE partida SET bien_alta_demanda = 'E'")
    assert j._ejemplo(1) == ("Fibra", "Musgo")        # sin Esporas: Fibra (1) antes que Poliuretano (1)
    texto = textos.ejemplo_oferta(*j._ejemplo(1))
    assert "/ofrecer 2 fibra por 3 musgo" in texto


# --- mejoras 1, 7 y 8, y plurales -----------------------------------------------------------------


def test_mejora_1_inventario_con_progreso(tmp_path):
    j, _ = partida(tmp_path)
    t = j.inventario(1)                  # tiene 5 H, 1 F, 3 E, 1 P; encargo 2 M, 2 F, 2 R
    assert "- 5 Hielo\n" in t
    assert "- 1 Fibra de 2 del encargo de hoy: te falta 1" in t
    assert "- 0 Musgo de 2 del encargo de hoy: te falta 2" in t
    assert j.encargo(1).startswith("Tu encargo de hoy (día 1 de 5, secreto).")   # /encargo; /objetivo es sinónimo


def test_mejora_7_ejemplo_al_arrancar(tmp_path):
    j, _ = partida(tmp_path)
    priv = [json for (json,) in j.conn.execute("SELECT payload_json FROM salida WHERE destino = 'privado:1'")]
    assert any("escribe en el tema Mercado, por ejemplo: /ofrecer 2 esporas por 3 musgo" in p for p in priv)   # D44


def test_mejora_8_motivo_de_un_aceptar_fallido(tmp_path):
    j, _ = partida(tmp_path)
    j.ofrecer(2, "1 musgo por 2 fibra")
    with pytest.raises(Exception) as e:
        j.aceptar(1, 1)                  # tiene 1 Fibra
    assert str(e.value) == ("Te falta 1 Fibra: la oferta pide 2 Fibra y tienes 1. La oferta sigue abierta.")


def test_resumen_en_singular():
    assert textos.resumen_dia(4, 1, 1) == "Resumen del día 4: 1 operación, 1 jugador activo."
    assert textos.resumen_dia(4, 0, 2) == "Resumen del día 4: 0 operaciones, 2 jugadores activos."


# --- D16 y consejo de fijar ---------------------------------------------------------------------------


def test_d16_y_consejo_en_el_reglamento(marte, aldea):
    m, a = reglamento.renderizar(marte), reglamento.renderizar(aldea)
    assert "Hemos prohibido el dinero" not in m and "cómo nace" not in m
    assert "**En la colonia no hay dinero:** está prohibido pagar con sats" in m
    assert "**En la aldea no hay dinero:**" in a
    for t in (m, a):
        assert "fija arriba el chat con el bot y el grupo" in t and "/retirar" in t and "por privado" in t


# --- adaptador: sinónimos, contraoferta, Retirar, /dar, asistente y /mercado -------------------------------


def test_sinonimos_oferta_ofrece_y_retirar(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(1, "/oferta 1 hielo por 1 musgo", "mercado")
        await cmd(1, "/ofrece 1 hielo por 1 regolito", "mercado")
        assert tg.oferta(1) and tg.oferta(2)
        await cmd(1, "/retirar 2")
        assert j.conn.execute("SELECT estado FROM ofertas WHERE id = 2").fetchone()[0] == "cancelada"
    correr(caso())


def test_mejora_4_contraoferta_respondiendo(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(1, "/ofrecer 1 hielo por 2 musgo", "mercado")
        await app.process_update(tg.comando(app.bot, 2, "jug2", "/ofrecer 1 musgo por 1 hielo",
                                            TEMAS["mercado"], responde_a=tg.oferta(1).message_id))
        assert tg.oferta(2).texto == "Oferta #2: @jug2 da 1 Musgo por 1 Hielo (solo para @jug1)"
        # Responder a algo que no es una oferta no dirige nada; y con @ explícito, manda el @.
        await app.process_update(tg.comando(app.bot, 2, "jug2", "/ofrecer 1 musgo por 1 hielo @jug3",
                                            TEMAS["mercado"], responde_a=tg.oferta(1).message_id))
        assert tg.oferta(3).texto.endswith("(solo para @jug3)")
    correr(caso())


def test_mejora_5_boton_retirar(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        m = tg.oferta(1)
        assert m.botones == ["aceptar:1", "retirar:1"]
        await pulsar(app, tg, 2, m, "retirar:1")
        assert tg.alertas[-1] == (2, "Solo quien publicó la oferta puede retirarla.")
        await pulsar(app, tg, 1, m, "retirar:1")
        assert tg.alertas[-1] == (1, "Oferta #1 retirada.")
        assert m.botones == [] and m.texto.endswith("[retirada por su autor]")
    correr(caso())


def test_mejora_6_dar_pide_confirmacion_y_vale_una_vez(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        antes = eventos(j)
        await cmd(2, "/dar @jug1 1 musgo", "mercado")             # en el grupo: la confirmación va por privado
        conf = tg.confirmacion(2)
        assert conf.chat_id == 2 and conf.texto.startswith("¿Das 1 Musgo a @jug1 sin pedir nada a cambio?")
        assert eventos(j) == antes
        await pulsar(app, tg, 2, conf, conf.botones[1])           # «No»
        assert eventos(j) == antes and conf.texto == "Vale, no hago nada."
        await cmd(2, "/dar @jug1 1 musgo")
        conf = tg.confirmacion(2)
        await pulsar(app, tg, 2, conf)                             # «Sí, dar»
        assert eventos(j) == antes + 1 and j.saldo(1, "M") == 100
        assert conf.texto.startswith("Hecho: operación") and conf.botones == []
        await app.process_update(tg.pulsar(app.bot, 2, "jug2", conf.message_id, f"ok:{2}"))   # doble pulsación
        assert eventos(j) == antes + 1 and tg.alertas[-1] == (2, "Ese botón ya no vale.")
        await app.process_update(tg.pulsar(app.bot, 3, "jug3", conf.message_id, f"ok:{2}"))   # otra persona
        assert eventos(j) == antes + 1
    correr(caso())


def test_mejora_3_asistente_de_ofrecer(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(1, "/ofrecer", "mercado")                         # sin argumentos: asistente por privado
        m = next(x for x in reversed(list(tg.mensajes.values())) if x.chat_id == 1 and x.botones)
        assert m.texto == "¿Qué das?" and "of:H" in m.botones and "of:M" not in m.botones   # no tiene Musgo
        for paso in ("of:H", "of:H:2", "of:H:2:M", "of:H:2:M:1"):
            await pulsar(app, tg, 1, m, paso)
        assert m.texto == "¿Publico en Mercado esta oferta: das 2 Hielo por 1 Musgo?"
        assert j.conn.execute("SELECT COUNT(*) FROM ofertas").fetchone()[0] == 0
        ok = m.botones[0]
        await pulsar(app, tg, 1, m, ok)
        await pulsar(app, tg, 1, m, ok)                             # doble pulsación: una sola oferta
        assert j.conn.execute("SELECT COUNT(*) FROM ofertas").fetchone()[0] == 1
        assert tg.oferta(1).texto == "Oferta #1: @jug1 da 2 Hielo por 1 Musgo"
        await cmd(1, "/ofrecer")
        m2 = next(x for x in reversed(list(tg.mensajes.values())) if x.chat_id == 1 and x.botones)
        await pulsar(app, tg, 1, m2, "of:x")
        assert m2.texto == "Vale, no publico nada." and m2.botones == []
    correr(caso())


def test_mejora_9_mercado_por_privado_con_numeros(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        n = len(tg.en(tg.grupo_id, TEMAS["mercado"]))
        await cmd(2, "/mercado", "mercado")
        assert len(tg.en(tg.grupo_id, TEMAS["mercado"])) == n
        assert tg.en(2)[-1].texto == "Ofertas abiertas:\nOferta #1: @jug1 da 1 Hielo por 1 Musgo"
    correr(caso())


def test_consejo_de_fijar_al_inscribirse(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        assert any(textos.CONSEJO_FIJAR in m.texto for m in tg.en(1))
    correr(caso())


# --- D17: enlace con solicitud de acceso ------------------------------------------------------------


def test_d17_enlace_al_inscribirse_y_solicitudes(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)          # /aqui antes de los /start
        enlaces = [m for m in tg.mensajes.values() if "Este es el grupo de la partida" in m.texto]
        assert {m.chat_id for m in enlaces} == {1, 2, 3}
        assert all("https://t.me/+falso1" in m.texto for m in enlaces)
        assert len(tg.enlaces) == 1 and tg.enlaces[0]["creates_join_request"] is True   # se crea una vez
        assert j.partida()["enlace_grupo"] == "https://t.me/+falso1"
        await app.process_update(tg.solicitud(app.bot, 2, "jug2"))
        await app.process_update(tg.solicitud(app.bot, 77, "intruso"))
        await app.process_update(tg.solicitud(app.bot, 2, "jug2", grupo=-100555))   # otro grupo: nada
        assert tg.solicitudes == [("aprobada", tg.grupo_id, 2), ("rechazada", tg.grupo_id, 77)]
    correr(caso())


def test_d17_inscritos_antes_de_ligar_el_grupo_reciben_el_enlace(tmp_path):
    async def caso():
        reloj = Reloj()
        j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()
        c = j.crear_codigos(1)[0]
        await app.process_update(tg.comando(app.bot, 5, "cinco", f"/start {c}"))
        assert not any("grupo de la partida" in m.texto for m in tg.en(5))
        await app.process_update(tg.comando(app.bot, ADMIN, "organizador", "/aqui mercado", TEMAS["mercado"]))
        await app.process_update(tg.comando(app.bot, ADMIN, "organizador", "/aqui registro", TEMAS["registro"]))
        assert sum("grupo de la partida" in m.texto for m in tg.en(5)) == 1
    correr(caso())


def test_d17_migracion_de_una_base_sin_enlace(tmp_path):
    ruta = tmp_path / "vieja.sqlite"
    c = sqlite3.connect(ruta)
    c.execute("CREATE TABLE partida(id INTEGER PRIMARY KEY, escenario_id TEXT, modo TEXT, estado TEXT,"
              " ts_arranque TEXT, ts_cierre TEXT, medianoches INTEGER, chat_grupo_id INTEGER)")
    c.commit()
    c.close()
    conn = db.conectar(ruta)
    assert "enlace_grupo" in {r[1] for r in conn.execute("PRAGMA table_info(partida)")}
    db.conectar(ruta)                                         # idempotente


# --- D18: menú de comandos ---------------------------------------------------------------------------


def test_d18_menu_por_alcance_sin_sinonimos(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await mbot.al_arrancar(app)
        assert tg.menus["all_group_chats"] == ["ofrecer", "mercado"]
        assert tg.menus["all_private_chats"] == ["encargo", "inventario", "clasificacion", "dar", "cancelar", "mercado",
                                                 "reglamento"]
        admin = tg.menus[f"chat:{ADMIN}"]
        assert admin[:7] == tg.menus["all_private_chats"] and {"estado", "arrancar", "aqui"} <= set(admin)
        todos = sum(tg.menus.values(), [])
        assert not {"oferta", "ofrece", "retirar", "start", "ayuda"} & set(todos)
        m = mbot.menu(j)
        assert dict(m["grupo"])["mercado"] == "Ofertas abiertas (te lo envío por privado)"
        assert "hielo" in dict(m["grupo"])["ofrecer"]           # bienes del escenario activo
    correr(caso())


# --- logs sin ruido ---------------------------------------------------------------------------------------


def test_corte_de_red_en_una_linea(caplog):
    from telegram.error import NetworkError

    async def caso():
        ctx = type("C", (), {"error": NetworkError("httpx.ReadError: ")})()
        with caplog.at_level(logging.INFO, logger="menger.bot"):
            await mbot._error(None, ctx)
    correr(caso())
    r = [x for x in caplog.records if x.name == "menger.bot"]
    assert len(r) == 1 and r[0].levelno == logging.WARNING and r[0].exc_info is None


def test_apscheduler_a_warning(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN_FALSO)
    mbot.main(["--config", str(tmp_path / "no-existe.toml")])
    assert logging.getLogger("apscheduler").level == logging.WARNING

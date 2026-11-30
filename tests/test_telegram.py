"""Adaptador de python-telegram-bot contra el Telegram falso a nivel HTTP (hito 3)."""

import asyncio
import json
from datetime import timedelta

import pytest

from menger.servicios.config import cargar_config
from menger.servicios.juego import Juego
from menger.telegram import bot as mbot
from menger.telegram import rutas
from menger.telegram.ensayo import TEMAS, ensayar, transcripcion
from menger.telegram.falso_http import TOKEN_FALSO, TelegramHTTPFalso
from apoyo import ADMIN, DOTACIONES, OBJETIVOS, Reloj, config, fijar_reparto
from conftest import RAIZ


def correr(coro):
    return asyncio.run(coro)


async def montar(tmp_path, jugadores=3, tg=None):
    reloj = tg.reloj if tg else Reloj()
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
    tg = tg or TelegramHTTPFalso(reloj=reloj)
    app = mbot.construir(j, TOKEN_FALSO, request=tg)
    await app.initialize()

    async def cmd(tg_id, texto, tema=None, username="auto"):
        u = ("organizador" if tg_id == ADMIN else f"jug{tg_id}") if username == "auto" else username
        await app.process_update(tg.comando(app.bot, tg_id, u, texto, TEMAS.get(tema)))

    for t in TEMAS:
        await cmd(ADMIN, f"/aqui {t}", t)
    for i, c in enumerate(j.crear_codigos(jugadores), start=1):
        await cmd(i, f"/start {c}")
    fijar_reparto(j, OBJETIVOS, DOTACIONES)
    await cmd(ADMIN, "/arrancar")
    return j, tg, app, cmd, reloj


@pytest.fixture(scope="module")
def ensayo(tmp_path_factory):
    return correr(ensayar(tmp_path_factory.mktemp("ensayo") / "p", n=5, semilla="5eed"))


def test_ensayo_completo(ensayo):
    assert ensayo["coincide"] and ensayo["pendientes"] == 0
    j = ensayo["juego"]
    assert j.partida()["estado"] == "cerrada"
    assert [r[0] for r in j.conn.execute("SELECT dia FROM hashes ORDER BY dia")] == [1, 2, 3, 4, 5]


def test_ensayo_cada_cosa_en_su_sitio(ensayo):
    tg, g = ensayo["tg"], ensayo["grupo"]
    registro = [m.texto for m in tg.en(g, TEMAS["registro"])]
    permitidos = ("Arranca la partida", "Operación", "Hash del día", "Resumen del día", "Partida cerrada",
                  "Clasificación tras el día", "Noche ", "Papeletas del sorteo", "Nadie ha cumplido")
    assert registro and all(t.startswith(permitidos) for t in registro)
    mercado = tg.en(g, TEMAS["mercado"])
    assert all(m.texto.startswith(("Oferta #", "No hay ofertas", "Ofertas abiertas")) for m in mercado)
    ofertas = [m for m in mercado if m.texto.startswith("Oferta #")]
    assert ofertas and all(m.boton is None and m.ediciones for m in ofertas)   # todas cerradas y sin botón
    assert tg.en(g, TEMAS["cantina"]) == []
    grupo = [m.texto for m in tg.mensajes.values() if m.chat_id == g and m.thread_id is not None]
    assert not any("secreto" in t or "Tu inventario" in t or "Control del día" in t or "te toca" in t
                   for t in grupo)
    assert "Control del día 2" in "\n".join(m.texto for m in tg.en(1_000_000))
    assert "Tema registro" in transcripcion(ensayo) and "Privado con sim1" in transcripcion(ensayo)


def test_boton_aceptar_y_alertas(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(1, "/ofrecer 1 hielo por 1 musgo @jug3", "mercado")
        m = tg.oferta(1)
        # Dirigida: va por privado a su destinatario, no al tablón (feedback del piloto, 2026-10-05).
        assert m.boton == "aceptar:1" and m.chat_id == 3 and m.thread_id is None
        assert tg.en(tg.grupo_id, TEMAS["mercado"]) == []
        await app.process_update(tg.pulsar(app.bot, 2, "jug2", m.message_id))   # un tercero que forzara el botón
        assert tg.alertas[-1] == (2, "No existe la oferta #1.")
        await app.process_update(tg.pulsar(app.bot, 3, "jug3", m.message_id))
        assert tg.alertas[-1][1].startswith("Hecho: operación")
        assert m.boton is None and m.texto.endswith("[aceptada por @jug3]")
        assert j.saldo(3, "H") == 300
    correr(caso())


def test_respuestas_privadas_y_admin_por_privado(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        g = tg.grupo_id
        antes = len(tg.en(g, TEMAS["mercado"]))
        await cmd(1, "/inventario", "mercado")                     # en el grupo: responde en privado
        await cmd(1, "/ofrecer 2 oro por 1 musgo", "mercado")      # error: en privado
        await cmd(ADMIN, "/pausar", "mercado")                     # admin en el grupo: no
        assert len(tg.en(g, TEMAS["mercado"])) == antes
        privados = [m.texto for m in tg.en(1)]
        assert any(t.startswith("Tu inventario") for t in privados)
        assert any(t.startswith("No conozco el bien «oro».") and "Ejemplo con tus bienes: /ofrecer 2 " in t
                   for t in privados)
        assert tg.en(ADMIN)[-1].texto == "Los comandos de organizador van por privado."
        assert j.partida()["estado"] == "en_juego"
        antes = len(tg.en(g, TEMAS["mercado"]))
        await cmd(2, "/mercado", "mercado")                        # /mercado: siempre por privado (mejora 9)
        assert len(tg.en(g, TEMAS["mercado"])) == antes
        assert tg.en(2)[-1].texto == "No hay ofertas abiertas."
        await cmd(1, "/pausar")                                    # no admin
        assert tg.en(1)[-1].texto == "Solo el organizador puede usar ese comando."
    correr(caso())


def test_start_exige_usuario_y_se_ignora_en_grupo(tmp_path):
    async def caso():
        reloj = Reloj()
        j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()
        c = j.crear_codigos(1)[0]
        await app.process_update(tg.comando(app.bot, 5, None, f"/start {c}"))
        assert "nombre de usuario" in tg.en(5)[-1].texto
        await app.process_update(tg.comando(app.bot, 5, "cinco", f"/start {c}", thread_id=12))
        assert j.conn.execute("SELECT COUNT(*) FROM jugadores").fetchone()[0] == 0
        await app.process_update(tg.comando(app.bot, 5, "cinco", f"/start {c}"))
        assert j.conn.execute("SELECT username FROM jugadores").fetchone()[0] == "cinco"
        # Si cambia su @usuario, el bot lo actualiza con el siguiente update.
        await app.process_update(tg.comando(app.bot, 5, "cinco_nuevo", "/ayuda"))
        assert j.conn.execute("SELECT username FROM jugadores").fetchone()[0] == "cinco_nuevo"
    correr(caso())


def test_codigos_con_enlace_directo_y_estado(tmp_path):
    """/codigos da cada código con su enlace t.me/<bot>?start=CODIGO; al tocarlo, Telegram manda
    «/start CODIGO», que es la inscripción de siempre. Con muchos, va en varios mensajes."""
    async def caso():
        reloj = Reloj()
        j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()
        await app.process_update(tg.comando(app.bot, ADMIN, "org", "/codigos 45"))
        primero, segundo = (m.texto.splitlines() for m in tg.en(ADMIN)[-2:])
        assert primero[0] == "Códigos nuevos:" and len(primero) == 41 and len(segundo) == 5
        c, enlace = primero[1].split()
        assert enlace == f"https://t.me/menger_falso_bot?start={c}"
        await app.process_update(tg.comando(app.bot, 5, "cinco", f"/start {c}"))
        assert j.inscrito(5)
        await app.process_update(tg.comando(app.bot, ADMIN, "org", "/estado"))
        assert "Inscritos: 1. Códigos usados: 1 de 45." in tg.en(ADMIN)[-1].texto
    correr(caso())


def test_solicitud_sin_codigo_aprobada_y_rechazada(tmp_path):
    """D48: /start sin código avisa al organizador con Aprobar y Rechazar; al aprobar, se inscribe
    como con un código (enlace del grupo incluido) y el organizador ve el resultado en el mismo mensaje."""
    async def caso():
        reloj = Reloj()
        j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()

        async def cmd(tg_id, u, texto, tema=None):
            await app.process_update(tg.comando(app.bot, tg_id, u, texto, TEMAS.get(tema)))
        for t in TEMAS:
            await cmd(ADMIN, "org", f"/aqui {t}", t)
        await cmd(7, "siete", "/start")
        assert tg.en(7)[-1].texto.startswith("Solicitud enviada.")
        aviso = tg.en(ADMIN)[-1]
        assert aviso.texto == "@siete (Persona 7) quiere jugar." and aviso.botones == ["ins:si:7", "ins:no:7"]
        await cmd(7, "siete", "/start")                              # repetida: no vuelve a avisar
        assert "ya está enviada" in tg.en(7)[-1].texto and tg.en(ADMIN)[-1] is aviso
        await cmd(8, "ocho", "/start")
        await app.process_update(tg.pulsar(app.bot, 7, "siete", aviso.message_id, "ins:si:7"))
        assert not j.inscrito(7)                                     # solo el organizador
        await app.process_update(tg.pulsar(app.bot, ADMIN, "org", aviso.message_id, "ins:si:7"))
        assert j.inscrito(7), tg.alertas
        assert aviso.ediciones[-1] == "Solicitud de @siete: aprobada."
        assert any("grupo de la partida" in m.texto for m in tg.en(7))
        assert any(m.texto.startswith("Inscripción hecha.") for m in tg.en(7))
        await app.process_update(tg.pulsar(app.bot, ADMIN, "org", aviso.message_id, "ins:no:7"))
        assert j.inscrito(7) and aviso.ediciones[-1] == "La solicitud de @siete ya estaba aprobada."
        await cmd(ADMIN, "org", "/pendientes")
        pend = tg.en(ADMIN)[-1]
        assert pend.texto == "@ocho (Persona 8) quiere jugar." and pend.botones == ["ins:si:8", "ins:no:8"]
        await app.process_update(tg.pulsar(app.bot, ADMIN, "org", pend.message_id, "ins:no:8"))
        assert not j.inscrito(8) and tg.en(8)[-1].texto.startswith("El organizador no ha aprobado")
        await cmd(8, "ocho", "/start")                               # rechazada: no vuelve a avisar
        assert tg.en(8)[-1].texto.startswith("El organizador no ha aprobado")
        await cmd(ADMIN, "org", "/pendientes")
        assert tg.en(ADMIN)[-1].texto == "No hay solicitudes pendientes."
        await cmd(ADMIN, "org", "/start")                            # el organizador no se pide permiso
        assert tg.en(ADMIN)[-1].texto.startswith("Eres el organizador.")
        assert j.conn.execute("SELECT COUNT(*) FROM solicitudes WHERE tg_id = ?", (ADMIN,)).fetchone()[0] == 0
    correr(caso())


def test_jugador_que_bloquea_al_bot_no_atasca_la_cola(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        tg.bloqueados.add(1)
        await cmd(2, "/dar @jug1 1 musgo")
        await app.process_update(tg.pulsar(app.bot, 2, "jug2", tg.confirmacion(2).message_id))
        estados = dict(j.conn.execute("SELECT estado, COUNT(*) FROM salida GROUP BY estado").fetchall())
        assert estados.get("pendiente", 0) == 0 and estados["descartado"] >= 1
        assert tg.en(tg.grupo_id, TEMAS["registro"])[-1].texto.startswith("Operación")
    correr(caso())


def test_fallo_pasajero_se_reintenta_en_orden(tmp_path):
    async def caso():
        j, tg, app, cmd, reloj = await montar(tmp_path)
        await cmd(2, "/dar @jug1 1 musgo")
        tg.fallar_siguientes = 2       # falla la edición del botón y el primer envío de la cola
        await app.process_update(tg.pulsar(app.bot, 2, "jug2", tg.confirmacion(2).message_id))
        assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] >= 1
        await mbot.tick(type("C", (), {"application": app, "bot_data": app.bot_data})())
        assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] == 0
        textos = [m.texto for m in tg.en(tg.grupo_id, TEMAS["registro"])]
        assert textos[-1].startswith("Operación") and textos[0].startswith("Arranca")
    correr(caso())


def _avisos_de_descarte(tg):
    return [m.texto for m in tg.en(ADMIN) if m.texto.startswith("No se ha podido publicar en Registro")]


def test_genesis_descartada_avisa_al_organizador(tmp_path):
    """2026-10-26 (juego real): si Telegram rechaza un envío a un tema del grupo (TOPIC_CLOSED por
    permisos), el mensaje se descarta sin reintento; al menos el organizador tiene que enterarse."""
    async def caso():
        reloj = Reloj()
        tg = TelegramHTTPFalso(reloj=reloj)
        tg.temas_cerrados.add(TEMAS["registro"])
        j, tg, app, cmd, reloj = await montar(tmp_path, tg=tg)        # /arrancar publica la génesis
        assert not tg.en(tg.grupo_id, TEMAS["registro"])
        avisos = _avisos_de_descarte(tg)
        assert len(avisos) == 1 and "topic_closed" in avisos[0].lower() and "Publícalo a mano." in avisos[0]
        assert "Arranca la partida. Hash de génesis:" in avisos[0]
        assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] == 0
    correr(caso())


def test_hash_de_la_noche_descartado_avisa_al_organizador(tmp_path):
    async def caso():
        j, tg, app, cmd, reloj = await montar(tmp_path)
        tg.temas_cerrados.add(TEMAS["registro"])                     # se cierra después de arrancar
        reloj.a(2, 0, 0)
        reloj.t += timedelta(seconds=5)
        await mbot.tick(type("C", (), {"application": app, "bot_data": app.bot_data})())
        avisos = _avisos_de_descarte(tg)
        assert any("Hash del día 1:" in a for a in avisos)
        h = j.conn.execute("SELECT payload_json FROM salida WHERE payload_json LIKE '%Hash del día 1:%'"
                           " AND destino = 'registro'").fetchone()[0]
        assert json.loads(h)["texto"] in next(a for a in avisos if "Hash del día 1:" in a)   # entero, para copiarlo
        assert not any(m.texto.startswith("No se ha podido") for m in tg.en(1))   # a los jugadores, nada
    correr(caso())


def test_medianoche_por_el_programador(tmp_path):
    async def caso():
        j, tg, app, cmd, reloj = await montar(tmp_path)
        reloj.a(2, 0, 0)
        reloj.t += timedelta(seconds=5)
        await mbot.tick(type("C", (), {"application": app, "bot_data": app.bot_data})())
        registro = [m.texto for m in tg.en(tg.grupo_id, TEMAS["registro"])]
        assert [t.split(":")[0] for t in registro[-3:]] == ["Hash del día 1", "Resumen del día 1",
                                                             "Clasificación tras el día 1 (días cumplidos)"]
        assert not any("se sublima" in m.texto for m in tg.en(1))     # lo de la noche, a las 08:00 (D39)
        reloj.a(2, 8, 0)
        reloj.t += timedelta(seconds=5)
        await mbot.tick(type("C", (), {"application": app, "bot_data": app.bot_data})())
        assert any("se sublima" in m.texto and "Día 2 de 5." in m.texto for m in tg.en(1))
    correr(caso())


def test_programar_tareas(tmp_path):
    async def caso():
        j, tg, app, cmd, reloj = await montar(tmp_path)
        mbot.programar(app, j)
        jobs = {jb.name: jb for jb in app.job_queue.jobs()}
        assert set(jobs) == {"medianoche", "manana", "aviso", "cierre", "latido"}
        trig = jobs["medianoche"].job.trigger
        assert str(trig.timezone) == "Europe/Madrid"
        assert "hour='0'" in str(trig) and "minute='0'" in str(trig) and "second='5'" in str(trig)
        trig = jobs["aviso"].job.trigger                  # D42
        assert str(trig.timezone) == "Europe/Madrid" and "hour='20'" in str(trig) and "second='5'" in str(trig)
        assert jobs["cierre"].job.trigger.run_date == j.cfg.cierre + timedelta(seconds=1)
    correr(caso())


def test_sin_token_no_arranca(monkeypatch, capsys):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert mbot.main(["--config", str(RAIZ / "config" / "partida.example.toml")]) == 1
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_config_de_ejemplo_y_errores(tmp_path):
    cfg = cargar_config(RAIZ / "config" / "partida.example.toml")
    assert cfg.modo == "piloto" and cfg.escenario.id == "aldea"
    assert str(cfg.arranque.tzinfo) == "Europe/Madrid" and cfg.arranque.hour == 10
    mal = tmp_path / "mal.toml"
    mal.write_text('escenario = "escenarios/aldea.toml"\nmodo = "otro"\narranque = "2026-11-02T10:00"\n'
                   'cierre = "2026-11-06T22:00"\nadmins = [1]\ndir_datos = "data/x"\n')
    with pytest.raises(ValueError, match="modo"):
        cargar_config(mal)


def test_reglamento_publicado_en_general_con_fechas(tmp_path):
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        await cmd(ADMIN, "/publicar_reglamento")
        general = tg.en(tg.grupo_id, None)
        # Dos mensajes, en orden (decisión de diseño, 2026-10-10): el segundo empieza en «Por la noche».
        assert len(general) == 2
        uno, dos = general[0].texto, general[1].texto
        assert uno.startswith("<b>Bienvenid") and dos.startswith("<b>Por la noche.</b>")
        assert all(len(m.texto) < 4096 for m in general)
        t = uno + "\n\n" + dos
        assert "lunes 2 de noviembre a las 10:00 CET" in t and "viernes 6 de noviembre a las 22:00 CET" in t
        assert "(5 días, de lunes 2 de noviembre a las 10:00 CET a viernes 6 de noviembre" in uno
        assert "{" not in t and "**" not in t and "<b>Cómo se juega</b>" in uno
        assert "&lt;cantidad&gt;" in uno and "<code>/start TUCODIGO</code>" in uno
        assert "<b>Transparencia</b>" in dos and "<!--" not in t
        assert "en 2 mensajes" in tg.en(ADMIN)[-1].texto and "Fíjalos a mano" in tg.en(ADMIN)[-1].texto
        await cmd(2, "/reglamento")
        assert [m.texto for m in tg.en(2)[-2:]] == [uno, dos]
    correr(caso())


def test_otro_grupo_se_ignora(tmp_path):
    """Decisión de diseño (2026-09-26): ni eventos ni mensajes para updates de otro grupo."""
    async def caso():
        j, tg, app, cmd, _ = await montar(tmp_path)
        otro = -100555

        def foto():
            return (j.conn.execute("SELECT COUNT(*) FROM eventos").fetchone()[0],
                    j.conn.execute("SELECT COUNT(*) FROM ofertas").fetchone()[0],
                    j.conn.execute("SELECT COUNT(*) FROM salida").fetchone()[0],
                    tuple(j.partida()), len(tg.mensajes), len(tg.alertas))

        antes = foto()
        for tg_id, texto in [(1, "/ofrecer 1 hielo por 1 musgo"), (2, "/dar @jug1 1 musgo"),
                             (1, "/inventario"), (ADMIN, "/aqui mercado"), (ADMIN, "/pausar"),
                             (7, "/start ABCDEF12"), (2, "/mercado")]:
            await app.process_update(tg.comando(app.bot, tg_id, f"jug{tg_id}", texto, thread_id=12, grupo=otro))
        assert foto() == antes
        # Un botón pulsado sobre un mensaje de otro grupo tampoco hace nada.
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        antes = foto()
        m = tg.oferta(1)
        u = tg.pulsar(app.bot, 3, "jug3", m.message_id).to_dict()
        u["callback_query"]["message"]["chat"] = {"id": otro, "type": "supergroup", "title": "Otro", "is_forum": True}
        from telegram import Update
        await app.process_update(Update.de_json(u, app.bot))
        assert foto() == antes
        assert j.saldo(3, "H") == 200
    correr(caso())


def test_sin_grupo_solo_aqui_del_organizador(tmp_path):
    async def caso():
        reloj = Reloj()
        j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()
        await app.process_update(tg.comando(app.bot, 5, "cinco", "/aqui mercado", thread_id=12))
        await app.process_update(tg.comando(app.bot, 5, "cinco", "/mercado", thread_id=12))
        assert j.partida()["chat_grupo_id"] is None and tg.mensajes == {}
        await app.process_update(tg.comando(app.bot, ADMIN, "organizador", "/aqui mercado", thread_id=12))
        assert j.partida()["chat_grupo_id"] == tg.grupo_id
    correr(caso())


def test_reglamento_dias_de_comercio_salen_de_las_fechas(tmp_path):
    from datetime import datetime
    from menger.dominio.calendario import ZONA
    cfg = config(tmp_path)
    cfg.cierre = datetime(2026, 11, 5, 22, 0, tzinfo=ZONA)
    j = Juego.abrir(tmp_path / "p.sqlite", cfg)
    assert "(4 días, de lunes 2 de noviembre a las 10:00 CET a jueves 5 de noviembre" in j.texto_reglamento()


def test_boton_de_otra_partida_no_acepta_la_oferta_nueva(tmp_path):
    """Decisión de diseño (2026-09-27): Aceptar solo vale si el mensaje pulsado es el de la oferta.
    Caso real: una prueba deja botones en Mercado y el piloto vuelve a numerar desde 1."""
    async def caso():
        (tmp_path / "humo").mkdir()
        (tmp_path / "piloto").mkdir()
        _, tg, app_humo, cmd_humo, _ = await montar(tmp_path / "humo")
        await cmd_humo(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        viejo = tg.oferta(1)
        await app_humo.shutdown()
        # Base nueva, mismo grupo y mismos temas.
        j, tg, app, cmd, _ = await montar(tmp_path / "piloto", tg=tg)
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        nuevo = next(m for m in tg.mensajes.values() if m.texto.startswith("Oferta #1:") and m is not viejo)
        assert viejo.boton == nuevo.boton == "aceptar:1" and viejo.message_id != nuevo.message_id
        await app.process_update(tg.pulsar(app.bot, 3, "jug3", viejo.message_id))
        assert tg.alertas[-1] == (3, rutas.BOTON_VIEJO)
        assert j.saldo(3, "H") == 200 and j.conn.execute("SELECT estado FROM ofertas WHERE id = 1").fetchone()[0] == "abierta"
        await app.process_update(tg.pulsar(app.bot, 3, "jug3", nuevo.message_id))
        assert tg.alertas[-1][1].startswith("Hecho: operación")
        assert j.saldo(3, "H") == 300
    correr(caso())

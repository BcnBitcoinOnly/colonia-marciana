"""D22: con la Mini App, el grupo es Registro y Mercado, y las ofertas viven solo en la app.
/plan_b on las vuelve a publicar en Mercado (D20, plan B oculto)."""

import asyncio

from menger.dominio.reglamento import a_html
from menger.miniapp import rutas as api
from menger.servicios.juego import Juego
from menger.telegram import bot as mbot
from menger.telegram.ensayo import TEMAS
from menger.telegram.falso_http import TOKEN_FALSO, TelegramHTTPFalso
from apoyo import ADMIN, DOTACIONES, OBJETIVOS, Reloj, config, fijar_reparto


def correr(coro):
    return asyncio.run(coro)


async def montar_app(tmp_path):
    reloj = Reloj()
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, url_miniapp="https://aldea.ejemplo/"), reloj)
    tg = TelegramHTTPFalso(reloj=reloj)
    app = mbot.construir(j, TOKEN_FALSO, request=tg)
    await app.initialize()

    async def cmd(tg_id, texto, tema=None):
        u = "organizador" if tg_id == ADMIN else f"jug{tg_id}"
        await app.process_update(tg.comando(app.bot, tg_id, u, texto, TEMAS.get(tema)))

    for t in ("registro", "cantina"):
        await cmd(ADMIN, f"/aqui {t}", t)
    for i, c in enumerate(j.crear_codigos(3), start=1):
        await cmd(i, f"/start {c}")
    fijar_reparto(j, OBJETIVOS, DOTACIONES)
    await cmd(ADMIN, "/arrancar")
    return j, tg, app, cmd


def ofertas_en_mercado(tg):
    return [m for m in tg.mensajes.values() if m.chat_id == tg.grupo_id and m.texto.startswith("Oferta #")]


def test_con_app_las_ofertas_no_salen_en_el_grupo(tmp_path):
    async def caso():
        j, tg, app, cmd = await montar_app(tmp_path)
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")          # el plan B oculto sigue funcionando
        assert j.conn.execute("SELECT COUNT(*) FROM ofertas").fetchone()[0] == 1
        assert ofertas_en_mercado(tg) == []
        estado = api.atender(j, j._jugador(2), "GET", "/api/estado")[1]
        assert [o["id"] for o in estado["ofertas"]] == [1]                 # vive en la app
        await cmd(1, "/retirar 1")
        assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE payload_json LIKE '%editar_oferta%'").fetchone()[0] == 0
        await cmd(ADMIN, "/aqui general_no", "cantina")
        assert tg.en(ADMIN)[-1].texto == "Uso: /aqui registro | cantina | mercado (dentro del tema)."
    correr(caso())


def test_plan_b_on_publica_y_off_deja_de_publicar(tmp_path):
    async def caso():
        j, tg, app, cmd = await montar_app(tmp_path)
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")           # #1, solo en la app
        await cmd(2, "/plan_b on", "mercado")                              # no admin: nada
        await cmd(ADMIN, "/plan_b on", "mercado")                          # admin en el grupo: nada
        assert ofertas_en_mercado(tg) == [] and not j.ofertas_en_grupo()
        await cmd(ADMIN, "/plan_b on")                                     # sin tema Mercado: se niega
        assert tg.en(ADMIN)[-1].texto.startswith("Primero crea el tema Mercado") and not j.ofertas_en_grupo()
        await cmd(ADMIN, "/aqui mercado", "mercado")                       # el organizador crea el tema y lo liga
        await cmd(ADMIN, "/plan_b on")
        assert tg.en(ADMIN)[-1].texto.endswith("Publicadas ahora 1 que estaban abiertas.")
        m1 = tg.oferta(1)
        assert m1.botones == ["aceptar:1", "retirar:1"] and m1.thread_id == TEMAS["mercado"]   # en Mercado
        await cmd(1, "/ofrecer 1 hielo por 1 regolito", "mercado")        # #2, ya en Mercado
        assert tg.oferta(2).botones == ["aceptar:2", "retirar:2"]
        await app.process_update(tg.pulsar(app.bot, 2, "jug2", m1.message_id))   # se acepta en el grupo
        assert j.saldo(2, "H") == 100 and m1.botones == []
        await cmd(ADMIN, "/plan_b off")
        await cmd(1, "/ofrecer 1 hielo por 1 esporas", "mercado")         # #3, solo en la app
        assert len(ofertas_en_mercado(tg)) == 2
        await cmd(1, "/retirar 2")                                        # la publicada se edita al cerrarse
        assert tg.oferta(2).texto.endswith("[retirada por su autor]")
        # El interruptor sobrevive a un reinicio.
        await cmd(ADMIN, "/plan_b on")
        j2 = Juego.abrir(tmp_path / "p.sqlite", j.cfg, j.reloj)
        assert j2.ofertas_en_grupo()
    correr(caso())


def test_reglamento_con_app_sin_comandos_ni_cantina(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, url_miniapp="https://colonia.ejemplo/"), Reloj())
    t = j.texto_reglamento()
    for fuera in ("/ofrecer", "/dar", "/retirar", "/inventario", "/mercado", "**Mercado**", "Menger", "{", "}"):
        assert fuera not in t, fuera
    assert "## La app" in t and "**Jugar**" in t and "**En la colonia no hay dinero:**" in t
    assert "**Cantina**: para negociar" in t
    assert "/start TUCODIGO" in t                                          # la inscripción sigue en el bot
    assert all(len(a_html(p)) < 4096 for p in j.partes_reglamento())
    sin_app = Juego.abrir(tmp_path / "q.sqlite", config(tmp_path), Reloj()).texto_reglamento()
    assert "/ofrecer" in sin_app and "Cantina" in sin_app                 # sin app, como antes

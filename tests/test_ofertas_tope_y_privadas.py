"""Feedback del piloto (decisión de 2026-10-05): como mucho 3 ofertas abiertas por jugador,
y una oferta dirigida solo la ven su autor y su destinatario, por ningún otro canal."""

import asyncio
import json

import pytest

from menger.miniapp import rutas as api
from menger.servicios.juego import ErrorJuego, Juego
from menger.telegram import bot as mbot
from menger.telegram.ensayo import TEMAS
from menger.telegram.falso_http import TOKEN_FALSO, TelegramHTTPFalso
from apoyo import ADMIN, DOTACIONES, OBJETIVOS, Reloj, config, fijar_reparto, inscribir


def partida(tmp_path, **kw):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, **kw), Reloj())
    inscribir(j, 3)
    fijar_reparto(j, OBJETIVOS, DOTACIONES)
    j.arrancar(ADMIN)
    return j


# --- tope de ofertas abiertas -------------------------------------------------------------------


def test_como_mucho_3_abiertas(tmp_path):
    j = partida(tmp_path, ofertas_abiertas_max=3)
    for _ in range(3):
        j.ofrecer(1, "1 hielo por 1 musgo")
    with pytest.raises(ErrorJuego) as e:
        j.ofrecer(1, "1 hielo por 1 musgo")
    assert e.value.codigo == "demasiadas_ofertas"
    j.cancelar(1, "1")                                   # al retirar una, se puede otra
    j.ofrecer(1, "1 hielo por 1 musgo")
    j.ofrecer(2, "1 musgo por 1 hielo")                  # el tope es por jugador
    estado, cuerpo = api.atender(j, j._jugador(1), "POST", "/api/ofertas",
                                 cuerpo={"da": {"bien": "H", "cantidad_c": 100}, "pide": {"bien": "M", "cantidad_c": 100}})
    assert (estado, cuerpo["error"]) == (409, "demasiadas_ofertas")
    p = api.atender(j, j._jugador(1), "GET", "/api/estado")[1]["partida"]
    assert p["ofertas_abiertas_max"] == 3 and "ingreso_diario" not in p


def test_sin_tope_configurado_no_hay_limite(tmp_path):
    j = partida(tmp_path)
    for _ in range(6):
        j.ofrecer(1, "1 hielo por 1 musgo")


# --- ofertas dirigidas: solo autor y destinatario ---------------------------------------------------


def _ve(j, tg_id):
    return [o["id"] for o in api.atender(j, j._jugador(tg_id), "GET", "/api/estado")[1]["ofertas"]]


def test_dirigida_solo_la_ven_autor_y_destinatario(tmp_path):
    j = partida(tmp_path)
    abierta = j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"]
    dirigida = j.ofrecer(1, "1 hielo por 1 regolito @jug3").datos["oferta_id"]
    assert _ve(j, 1) == [abierta, dirigida] and _ve(j, 3) == [abierta, dirigida]
    assert _ve(j, 2) == [abierta]                                            # app
    assert "@jug3" not in j.mercado(2) and "@jug3" in j.mercado(3)           # /mercado
    # Un tercero no puede ni saber que existe: aceptar y retirar dicen «no existe».
    for intento in (lambda: j.aceptar(2, dirigida), lambda: j.cancelar(2, str(dirigida))):
        with pytest.raises(ErrorJuego) as e:
            intento()
        assert e.value.codigo == "oferta_no_existe"
    assert api.atender(j, j._jugador(2), "POST", f"/api/ofertas/{dirigida}/aceptar")[1]["error"] == "oferta_no_existe"
    assert api.atender(j, j._jugador(2), "DELETE", f"/api/ofertas/{dirigida}")[1]["error"] == "oferta_no_existe"
    # Ningún mensaje de la cola sobre la dirigida va a un sitio que vea el tercero (jug2) ni al grupo.
    for destino, payload in j.conn.execute("SELECT destino, payload_json FROM salida").fetchall():
        if f"#{dirigida}" in json.loads(payload).get("texto", "") or json.loads(payload).get("oferta_id") == dirigida:
            assert destino not in ("mercado", "privado:2", "registro", "cantina", "general"), destino


def test_dirigida_con_plan_b_va_por_privado_y_se_edita_alli(tmp_path):
    async def caso():
        reloj = Reloj()
        j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)   # sin app: ofertas al grupo
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()

        async def cmd(tg_id, texto, tema=None):
            u = "organizador" if tg_id == ADMIN else f"jug{tg_id}"
            await app.process_update(tg.comando(app.bot, tg_id, u, texto, TEMAS.get(tema)))
        for t in ("registro", "mercado"):
            await cmd(ADMIN, f"/aqui {t}", t)
        for i, c in enumerate(j.crear_codigos(3), start=1):
            await cmd(i, f"/start {c}")
        fijar_reparto(j, OBJETIVOS, DOTACIONES)
        await cmd(ADMIN, "/arrancar")
        await cmd(1, "/ofrecer 1 hielo por 1 musgo @jug3", "mercado")
        await cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        m = tg.oferta(1)
        assert m.chat_id == 3 and m.botones == ["aceptar:1"]                  # al destinatario, por privado
        assert [x.texto[:9] for x in tg.en(tg.grupo_id, TEMAS["mercado"])] == ["Oferta #2"]   # al tablón, solo la abierta
        assert not any("#1" in x.texto for x in tg.en(2))                     # el tercero no recibe nada
        await cmd(2, "/mercado")
        assert "Oferta #1" not in tg.en(2)[-1].texto
        await cmd(1, "/retirar 1")
        assert m.texto.endswith("[retirada por su autor]") and m.botones == []  # se edita donde se mandó
    asyncio.run(caso())

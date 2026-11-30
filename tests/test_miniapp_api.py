"""API de la Mini App por HTTP (contrato v2.0), contra el Telegram falso.

Una sola verdad (D20): lo hecho desde la app sale en Mercado y Registro, y lo hecho con
comandos se ve en la app. Las pruebas usan el cliente de pruebas de aiohttp en el mismo
proceso (loopback), nunca la red.
"""

import asyncio
import json
import socket
from urllib.parse import urlencode

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from menger.miniapp import servidor
from menger.miniapp.acceso import firmar
from menger.miniapp.ritmo import Ritmo
from menger.servicios.config import validar_escucha
from menger.telegram import bot as mbot
from menger.telegram.ensayo import TEMAS
from menger.telegram.falso_http import TOKEN_FALSO, TelegramHTTPFalso
from menger.servicios.juego import Juego
from apoyo import ADMIN, Reloj, config
from test_telegram import montar


def correr(coro):
    return asyncio.run(coro)


def init_data(juego, uid, username=None):
    user = {"id": uid, "first_name": "X", **({"username": username} if username else {})}
    campos = {"auth_date": str(int(juego.reloj().timestamp())), "user": json.dumps(user)}
    return urlencode({**campos, "hash": firmar(campos, TOKEN_FALSO)})


async def montar_api(tmp_path, ritmo=None):
    j, tg, app, cmd, reloj = await montar(tmp_path)
    web = servidor.crear(j, TOKEN_FALSO, lambda: mbot.despachar(app), ritmo)
    cliente = TestClient(TestServer(web))
    await cliente.start_server()

    async def pedir(uid, metodo, ruta, cuerpo=None, clave=None, cabeceras=None):
        h = {"X-Telegram-Init-Data": init_data(j, uid, f"jug{uid}")} if uid else {}
        if clave:
            h["Idempotency-Key"] = clave
        h.update(cabeceras or {})
        r = await cliente.request(metodo, ruta, json=cuerpo, headers=h)
        return r.status, await r.json()
    return j, tg, app, cmd, pedir, cliente


def oferta(da, n, pide, m, dest=None):
    return {"da": {"bien": da, "cantidad_c": n}, "pide": {"bien": pide, "cantidad_c": m}, "destinatario": dest}


# --- acceso -----------------------------------------------------------------------------------


def test_sin_acceso_no_hay_datos(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        for ruta in ("/api/estado", "/api/ofertas"):
            st, b = await pedir(None, "GET" if ruta.endswith("estado") else "POST", ruta, oferta("H", 100, "M", 100))
            assert st == 401 and set(b) == {"error", "mensaje"} and b["error"] == "init_data_invalido"
        st, b = await pedir(77, "GET", "/api/estado")                   # firma buena, no inscrito
        assert st == 403 and b == {"error": "no_inscrito", "mensaje": b["mensaje"]}
        # Ninguna cabecera ni campo propio cambia quién eres.
        st, b = await pedir(1, "GET", "/api/estado", cabeceras={"X-User-Id": "2"})
        assert b["yo"] == {"usuario": "jug1"}
        await cl.close()
    correr(caso())


# --- estado -------------------------------------------------------------------------------------


def test_estado_solo_lo_propio_y_lo_publico(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        await cmd(2, "/ofrecer 1 musgo por 1 hielo", "mercado")
        st, e = await pedir(1, "GET", "/api/estado")
        assert st == 200 and e["version"] == 2
        p = e["partida"]
        assert p["estado"] == "en_juego" and p["dia"] == 1 and p["dias_totales"] == 5
        assert p["arranque"] == "2026-11-02T09:00:00Z" and p["proxima_medianoche"] == "2026-11-02T23:00:00Z"
        assert p["premio_sats"] is None and p["tasa_perecedero_pct"] == 10       # bounty «[importe]»
        assert e["escenario_textos"]["lugar"] == "la colonia"
        assert e["inventario"] == [{"bien": "H", "cantidad_c": 500, "tras_medianoche_c": 450},
                                   {"bien": "F", "cantidad_c": 100}, {"bien": "E", "cantidad_c": 300},
                                   {"bien": "P", "cantidad_c": 100}]
        assert e["encargo"] == {"dia": 1, "entrega": "medianoche",
                                "bienes": [{"bien": "M", "cantidad_c": 200}, {"bien": "F", "cantidad_c": 200},
                                           {"bien": "R", "cantidad_c": 200}]}
        assert e["mis_dias"] == {"dias": [], "cumplidos": 0, "racha": 0}
        assert e["clasificacion"] == {"tras_dia": 0, "grupos": []} and e["sorteo"] == {"bloque": None}
        assert "ingreso_diario" not in p and "cierre" not in e
        assert [o["id"] for o in e["ofertas"]] == [1] and e["ofertas"][0]["autor"] == "jug2"
        texto = json.dumps(e)
        for prohibido in ("saldos", "objetivos", "volumen", "ranking", "tg_id"):
            assert prohibido not in texto
        await cl.close()
    correr(caso())


# --- escrituras: una sola verdad ---------------------------------------------------------------------


def test_ofrecer_desde_la_app_sale_en_mercado_y_se_acepta_con_el_boton(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        st, b = await pedir(1, "POST", "/api/ofertas", oferta("H", 150, "M", 100))
        assert st == 201 and b == {"oferta_id": 1}
        m = tg.oferta(1)
        assert m.texto == "Oferta #1: @jug1 da 1,50 Hielo por 1 Musgo" and m.botones == ["aceptar:1", "retirar:1"]
        await app.process_update(tg.pulsar(app.bot, 2, "jug2", m.message_id))   # se acepta en Telegram
        assert j.saldo(2, "H") == 150
        st, e = await pedir(1, "GET", "/api/estado")
        assert e["ofertas"] == [] and e["registro"][-1]["tipo"] == "INTERCAMBIO"
        assert e["mis_ofertas_cerradas"][0]["id"] == 1 and e["mis_ofertas_cerradas"][0]["estado"] == "aceptada"
        await cl.close()
    correr(caso())


def test_aceptar_desde_la_app_publica_en_registro(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        await cmd(2, "/ofrecer 1 musgo por 1 hielo", "mercado")             # por comando
        st, b = await pedir(1, "POST", "/api/ofertas/1/aceptar")              # por la app
        assert st == 200 and b == {"numero": 1}
        assert tg.en(tg.grupo_id, TEMAS["registro"])[-1].texto.startswith("Operación 1: @jug2 da 1 Musgo a @jug1")
        assert tg.oferta(1).botones == []
        st, e = await pedir(1, "GET", "/api/estado")
        r = e["registro"][-1]
        assert (r["numero"], r["de"], r["a"], r["da"], r["recibe"], r["oferta_id"]) == \
            (1, "jug2", "jug1", {"bien": "M", "cantidad_c": 100}, {"bien": "H", "cantidad_c": 100}, 1)
        await cl.close()
    correr(caso())


def test_errores_de_aceptar(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        await pedir(1, "POST", "/api/ofertas", oferta("H", 100, "M", 100))            # #1 de jug1
        await pedir(1, "POST", "/api/ofertas", oferta("H", 100, "R", 100, "jug3"))    # #2 solo para jug3
        await pedir(2, "POST", "/api/ofertas", oferta("M", 100, "R", 900))            # #3 pide 9 R
        assert (await pedir(1, "POST", "/api/ofertas/1/aceptar"))[1]["error"] == "oferta_propia"
        assert (await pedir(2, "POST", "/api/ofertas/2/aceptar"))[1]["error"] == "oferta_no_existe"   # oculta
        assert (await pedir(2, "POST", "/api/ofertas/99/aceptar"))[0] == 404
        st, b = await pedir(3, "POST", "/api/ofertas/3/aceptar")                 # jug3 tiene 3 R
        assert st == 409 and b["error"] == "saldo_insuficiente" and "sigue abierta" in b["mensaje"]
        j.conn.execute("UPDATE ofertas SET da_cant_c = 9900 WHERE id = 1")       # el autor ya no tiene
        st, b = await pedir(3, "POST", "/api/ofertas/1/aceptar")
        assert st == 409 and b["error"] == "autor_sin_saldo"
        st, e = await pedir(1, "GET", "/api/estado")
        assert [o["id"] for o in e["ofertas"]] == [2, 3]
        assert e["mis_ofertas_cerradas"][0]["estado"] == "fallida"
        await cl.close()
    correr(caso())


def test_retirar_y_dar(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        await pedir(1, "POST", "/api/ofertas", oferta("H", 100, "M", 100))
        st, b = await pedir(2, "DELETE", "/api/ofertas/1")
        assert st == 403 and b["error"] == "no_es_tuya"
        assert (await pedir(1, "DELETE", "/api/ofertas/1")) == (200, {"oferta_id": 1, "estado": "cancelada"})
        assert (await pedir(1, "DELETE", "/api/ofertas/1"))[1]["error"] == "oferta_no_abierta"
        dar = {"destinatario": "jug2", "bien": "H", "cantidad_c": 100}
        assert (await pedir(1, "POST", "/api/dar", dar))[1]["error"] == "falta_confirmacion"
        st, b = await pedir(1, "POST", "/api/dar", {**dar, "confirmado": True})
        assert st == 200 and j.saldo(2, "H") == 100
        assert tg.en(tg.grupo_id, TEMAS["registro"])[-1].texto.endswith("sin contrapartida.")
        await cl.close()
    correr(caso())


def test_validacion_como_los_comandos(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        casos = [(oferta("H", 100, "H", 100), "mismo_bien"), (oferta("Z", 100, "M", 100), "bien_desconocido"),
                 (oferta("M", 150, "H", 100), "cantidad_invalida"), (oferta("H", 0, "M", 100), "cantidad_invalida"),
                 (oferta("H", 100, "M", 100, "jug1"), "a_ti_mismo"), (oferta("H", 100, "M", 100, "nadie"),
                                                                      "usuario_no_existe"),
                 ({"da": {"bien": "H", "cantidad_c": 100}}, "peticion_invalida")]
        for cuerpo, err in casos:
            assert (await pedir(1, "POST", "/api/ofertas", cuerpo))[1]["error"] == err, err
        st, b = await pedir(1, "POST", "/api/ofertas", oferta("H", 155, "M", 100))   # el perecedero admite centésimas
        assert st == 201
        await cl.close()
    correr(caso())


# --- idempotencia y ritmo -------------------------------------------------------------------------


def test_idempotencia_por_jugador(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        a = await pedir(1, "POST", "/api/ofertas", oferta("H", 100, "M", 100), clave="k-1")
        b = await pedir(1, "POST", "/api/ofertas", oferta("H", 100, "M", 100), clave="k-1")
        assert a == b == (201, {"oferta_id": 1})
        c = await pedir(2, "POST", "/api/ofertas", oferta("M", 100, "H", 100), clave="k-1")   # otro jugador
        assert c == (201, {"oferta_id": 2})
        assert j.conn.execute("SELECT COUNT(*) FROM ofertas").fetchone()[0] == 2
        assert len([m for m in tg.mensajes.values() if m.texto.startswith("Oferta #")]) == 2
        await cl.close()
    correr(caso())


def test_mas_de_60_por_minuto_es_429(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path, ritmo=Ritmo(maximo=3))
        for _ in range(3):
            assert (await pedir(1, "GET", "/api/estado"))[0] == 200
        st, b = await pedir(1, "GET", "/api/estado")
        assert st == 429 and b["error"] == "demasiadas_peticiones"
        assert (await pedir(2, "GET", "/api/estado"))[0] == 200            # el límite es por jugador
        await cl.close()
    correr(caso())


def test_registro_desde(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        for _ in range(3):
            await pedir(1, "POST", "/api/dar", {"destinatario": "jug2", "bien": "E", "cantidad_c": 100,
                                                 "confirmado": True})
        st, e = await pedir(1, "GET", "/api/estado?registro_desde=1")
        assert [r["numero"] for r in e["registro"]] == [2, 3]
        assert (await pedir(1, "GET", "/api/estado?registro_desde=x"))[1]["error"] == "peticion_invalida"
        await cl.close()
    correr(caso())


# --- configuración, arranque en el bucle de PTB y menú ---------------------------------------------


def test_nunca_en_todas_las_interfaces():
    for malo in ("0.0.0.0:8080", "[::]:8080", ":::8080", "menger.local:8080", "192.0.2.20", "192.0.2.20:0"):
        with pytest.raises(ValueError):
            validar_escucha(malo)
    assert validar_escucha("192.0.2.10:8088") == "192.0.2.10:8088"
    with pytest.raises(ValueError):
        servidor.Servidor(None, "0.0.0.0:8088")


def _puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_admin_sin_chat_no_tumba_el_boton_jugar(tmp_path):
    """Juego real, 2026-10-26: el organizador aún no había escrito al bot y «Chat not found» cortaba
    configurar_menu antes del botón «Jugar». Ahora el botón va primero y cada admin en su try."""
    async def caso():
        cfg = config(tmp_path, url_miniapp="https://menger.ejemplo/")
        j = Juego.abrir(tmp_path / "p.sqlite", cfg, Reloj())
        tg = TelegramHTTPFalso()
        tg.chats_sin_abrir.add(ADMIN)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()
        await mbot.configurar_menu(app.bot, j)
        assert tg.boton_menu["web_app"]["url"] == "https://menger.ejemplo/"
        assert tg.menus["all_private_chats"] == ["reglamento"] and f"chat:{ADMIN}" not in tg.menus
        tg.chats_sin_abrir.clear()                                      # escribe al bot y se reinicia
        await mbot.configurar_menu(app.bot, j)
        assert "pendientes" in tg.menus[f"chat:{ADMIN}"]
    correr(caso())


def test_arranca_y_para_con_el_bot_en_el_mismo_bucle(tmp_path):
    async def caso():
        reloj = Reloj()
        puerto = _puerto_libre()
        cfg = config(tmp_path, api_escucha=f"127.0.0.1:{puerto}", url_miniapp="https://menger.ejemplo/")
        j = Juego.abrir(tmp_path / "p.sqlite", cfg, reloj)
        tg = TelegramHTTPFalso(reloj=reloj)
        app = mbot.construir(j, TOKEN_FALSO, request=tg)
        await app.initialize()
        await app.post_init(app)                                         # como run_polling
        async with aiohttp.ClientSession() as s:
            async with s.get(f"http://127.0.0.1:{puerto}/api/estado") as r:
                assert r.status == 401 and r.headers["Cache-Control"] == "no-store"
        # D20: con la Mini App, menú mínimo y botón de menú que abre la app.
        assert tg.menus["all_group_chats"] == ["reglamento"] and tg.menus["all_private_chats"] == ["reglamento"]
        assert "arrancar" in tg.menus[f"chat:{ADMIN}"]
        assert tg.boton_menu["type"] == "web_app" and tg.boton_menu["web_app"]["url"] == "https://menger.ejemplo/"
        await app.post_shutdown(app)
        with pytest.raises(aiohttp.ClientConnectorError):
            async with aiohttp.ClientSession() as s:
                await s.get(f"http://127.0.0.1:{puerto}/api/estado")
        await app.shutdown()
    correr(caso())


# --- límites y vigilancia del bind (2026-10-01) ------------------------------------------------


def test_limite_por_ip_antes_del_hmac(tmp_path):
    async def caso():
        j, tg, app, cmd, pedir, cl = await montar_api(tmp_path)
        web = servidor.crear(j, TOKEN_FALSO, lambda: mbot.despachar(app), ritmo_ip=Ritmo(maximo=2))
        c = TestClient(TestServer(web))
        await c.start_server()
        h = {"X-Real-IP": "203.0.113.7", "X-Telegram-Init-Data": "falso"}
        assert [(await c.get("/api/estado", headers=h)).status for _ in range(3)] == [401, 401, 429]
        # La tercera no llega a calcular el HMAC: 429 aunque la firma sea mala.
        otra = {"X-Real-IP": "203.0.113.8", "X-Telegram-Init-Data": init_data(j, 1)}
        assert (await c.get("/api/estado", headers=otra)).status == 200       # otra IP, otro contador
        await c.close()
        await cl.close()
    correr(caso())


def test_si_pierde_el_bind_avisa_para_morir(tmp_path):
    async def caso():
        perdido = []
        puerto = _puerto_libre()
        srv = servidor.Servidor(servidor.crear(None, TOKEN_FALSO, None), f"127.0.0.1:{puerto}",
                                al_perder=lambda: perdido.append(1), cada=0.05, fallos_seguidos=2, espera=0.2)
        await srv.arrancar()
        assert await srv.responde()
        await asyncio.sleep(0.2)
        assert perdido == []                       # mientras sirve, no pasa nada
        await srv.runner.cleanup()                 # el socket deja de servir; la vigilancia sigue
        srv.runner = None
        for _ in range(40):
            if perdido:
                break
            await asyncio.sleep(0.05)
        assert perdido == [1]
        await srv.parar()
    correr(caso())


def test_al_perder_el_api_el_bot_sale_con_3(tmp_path, monkeypatch):
    async def caso():
        cfg = config(tmp_path, api_escucha=f"127.0.0.1:{_puerto_libre()}")
        j = Juego.abrir(tmp_path / "p.sqlite", cfg, Reloj())
        app = mbot.construir(j, TOKEN_FALSO, request=TelegramHTTPFalso())
        paradas = []
        monkeypatch.setattr(type(app), "stop_running", lambda self: paradas.append(1))
        app.bot_data["api"].al_perder()
        assert paradas == [1] and app.bot_data["api_perdida"] is True
        assert mbot.SALIDA_API_PERDIDA == 3 and mbot.SALIDA_API_PERDIDA != mbot.SALIDA_CONFIG   # 2 no reinicia
    correr(caso())


# --- juego v2 (contrato v2.0: D28-D40) --------------------------------------------------------------

def _completar(j, tg):
    """Le da a tg, con un AJUSTE en el libro, lo que le falta del encargo de hoy: así la medianoche
    hace una entrega de verdad (los días cumplidos salen del libro, D28)."""
    for b, c in j.encargo_de(tg).items():
        falta = c - j.saldo(tg, b)
        if falta > 0:
            j._evento("AJUSTE", j._nueva_operacion(), None, tg, b, falta, j.dia_de_encargo(), motivo="prueba")


def _medianoche(j, reloj, dia, completan=()):
    for tg in completan:
        _completar(j, tg)
    reloj.a(dia + 1, 0, 1)
    j.tick()


def test_v2_encargo_de_hoy_y_nunca_el_de_manana(tmp_path):
    from apoyo import DOTACIONES
    from test_juego_v2 import POR_DIA, _partida
    from menger.miniapp import vista
    j, reloj = _partida(tmp_path)
    jug = lambda t: j.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (t,)).fetchone()
    e = vista.estado(j, jug(1))
    assert e["encargo"] == {"dia": 1, "entrega": "medianoche",
                            "bienes": [{"bien": "M", "cantidad_c": 200}, {"bien": "F", "cantidad_c": 200}]}
    # El encargo del día 2 (R y P) no aparece en ningún sitio de la respuesta hasta su medianoche.
    assert set(e) & {"encargos", "encargo_manana", "encargos_futuros"} == set()
    assert {"R", "P"}.isdisjoint(x["bien"] for x in e["encargo"]["bienes"])
    reloj.a(2, 0, 1)
    j.tick()
    e = vista.estado(j, jug(1))
    assert e["encargo"]["dia"] == 2 and e["encargo"]["bienes"] == [{"bien": "R", "cantidad_c": 200},
                                                                  {"bien": "P", "cantidad_c": 200}]
    for dia in (3, 4, 5):
        reloj.a(dia, 0, 1)
        j.tick()
    e = vista.estado(j, jug(1))
    assert e["encargo"]["dia"] == 5 and e["encargo"]["entrega"] == "cierre"


def test_v2_mis_dias_clasificacion_igual_que_el_registro(tmp_path):
    from test_juego_v2 import _partida, mensajes
    from menger.miniapp import vista
    from menger.servicios import textos
    j, reloj = _partida(tmp_path)
    jug = lambda t: j.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (t,)).fetchone()
    _medianoche(j, reloj, 1, completan=(1,))         # día 1: solo jug1
    _medianoche(j, reloj, 2, completan=(1, 2))       # días 2 y 3: jug1 y jug2
    _medianoche(j, reloj, 3, completan=(1, 2))
    e = vista.estado(j, jug(1))
    assert e["mis_dias"] == {"dias": [{"dia": 1, "cumplido": True}, {"dia": 2, "cumplido": True},
                                      {"dia": 3, "cumplido": True}], "cumplidos": 3, "racha": 3}
    c = e["clasificacion"]
    assert c == {"tras_dia": 3, "grupos": [{"dias": 3, "jugadores": [{"usuario": "jug1", "racha": 3}]},
                                           {"dias": 2, "jugadores": [{"usuario": "jug2", "racha": 2}]}]}
    assert "jug3" not in json.dumps(c)                # D38 c: sin ceros
    # Es la misma que el Registro publicó tras la medianoche 3.
    publicada = [t for t in mensajes(j, "registro") if t.startswith("Clasificación tras el día 3")][-1]
    assert publicada == textos.clasificacion(j.clasificacion(3), 3, 5)
    for g in c["grupos"]:
        for x in g["jugadores"]:
            assert f"@{x['usuario']}" in publicada
    # La de jug3 (sin días) es la suya y no se publica a los demás.
    e3 = vista.estado(j, jug(3))
    assert e3["mis_dias"]["cumplidos"] == 0 and e3["mis_dias"]["racha"] == 0
    assert e3["clasificacion"] == c                   # pública: la misma para todos


def test_v2_sin_inventarios_ajenos_ni_numero_de_eventos(tmp_path):
    from test_juego_v2 import _partida
    from menger.miniapp import vista
    from menger.servicios import noche_diaria
    j, reloj = _partida(tmp_path, altura_bloque_arranque=870_000)
    # Un plan con eventos en las noches 2 y 4: antes de que pasen, nada en la respuesta los delata.
    rep = json.loads(j.partida()["reparto_json"])
    rep["eventos"] = {"2": {"tipo": "cosecha", "orden": [1, 2, 3, 4, 5]}, "4": {"tipo": "plaga", "orden": [3, 1, 2, 4, 5]}}
    j.conn.execute("UPDATE partida SET reparto_json = ?", (json.dumps(rep),))
    jug = lambda t: j.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (t,)).fetchone()
    e = vista.estado(j, jug(1))
    texto = json.dumps(e)
    assert e["eventos"] == [] and e["sorteo"] == {"bloque": 870_720}
    for prohibido in ("eventos_totales", "plan", "orden", "cantidad_inicial", "sal", "saldos", "tg_id"):
        assert f'"{prohibido}"' not in texto
    assert set(e["partida"]) >= {"premio_sats", "ofertas_abiertas_max"} and "eventos" not in e["partida"]
    # Solo mi inventario: ni el de jug2 ni el de jug3 salen en ningún campo.
    assert {x["bien"]: x["cantidad_c"] for x in e["inventario"]} == {b: c for b, c in j.saldos(1).items() if c > 0}
    reloj.a(3, 0, 1)
    j.tick()                                          # noches 1 y 2: la 2 tiene la cosecha
    e = vista.estado(j, jug(1))
    assert e["eventos"] == [{"noche": 2, "tipo": "cosecha", "bien": "M"}]   # orden[0] = 1, Musgo


def test_v2_cosecha_por_guarda_se_ve_como_cosecha(tmp_path):
    from test_juego_v2 import _partida
    from menger.miniapp import vista
    j, _ = _partida(tmp_path)
    j._evento("EVENTO", 950, None, 1, "M", 100, 1, motivo="cosecha-por-guarda")
    e = vista.estado(j, j.conn.execute("SELECT * FROM jugadores WHERE tg_id = 1").fetchone())
    assert e["eventos"] == [{"noche": 1, "tipo": "cosecha", "bien": "M"}]
    assert "guarda" not in json.dumps(e)


def test_v2_cierre_y_sorteo(tmp_path):
    from test_juego_v2 import _partida
    from menger.miniapp import vista
    j, reloj = _partida(tmp_path, altura_bloque_arranque=870_000, bounty="30.000")
    jug = lambda t: j.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (t,)).fetchone()
    for dia, completan in ((1, (1,)), (2, (1,)), (3, ()), (4, (1,))):
        _medianoche(j, reloj, dia, completan)
    reloj.a(5, 23)                                    # el día 5 no se completa a mano
    j.tick()
    assert j.partida()["estado"] == "cerrada"
    e = vista.estado(j, jug(1))
    assert e["partida"]["premio_sats"] == 30000
    # El reparto de esta prueba está hecho a mano (no sale del generador, así que no garantiza
    # «esperar no basta»): la reposición puede completar el día 5. Lo que se comprueba es que el
    # cierre cuenta lo que dice el libro: los días 1, 2 y 4 seguro, y el 5 si hubo ENTREGA.
    dias = {r[0] for r in j.conn.execute("SELECT DISTINCT dia FROM eventos WHERE tipo = 'ENTREGA' AND de = 1")}
    assert {1, 2, 4} <= dias and 3 not in dias
    assert e["cierre"] == {"dias_cumplidos": len(dias), "papeletas": len(dias)}
    assert e["encargo"] is None                       # cerrada: ya no hay nada que hacer (D40-bis)
    assert e["sorteo"] == {"bloque": 870_720}
    assert [x["dia"] for x in e["mis_dias"]["dias"]] == [1, 2, 3, 4, 5] and e["mis_dias"]["racha"] == next(k for k in range(6) if 5 - k not in dias)
    assert vista.estado(j, jug(2))["cierre"] == {"dias_cumplidos": 0, "papeletas": 0}


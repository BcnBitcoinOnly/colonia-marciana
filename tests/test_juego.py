"""Servicios de la partida (plan técnico 5.2 y parte de 5.6)."""

import json
import sqlite3
import threading

import pytest

from menger.almacen import db
from menger.servicios.juego import ErrorJuego, Juego
from apoyo import ADMIN, Reloj, config, inscribir, partida, fijar_reparto


def saldo(j, tg, bien):
    return j.saldo(tg, bien)


# --- inscripción ---------------------------------------------------------------

def test_inscripcion(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), Reloj())
    c1, c2 = j.crear_codigos(2)
    assert j.inscribir(1, "Ana", "Ana", c1.lower()).ok
    with pytest.raises(ErrorJuego, match="usuario"):
        j.inscribir(2, None, "Sin", c2)             # D14.3: hace falta @usuario
    with pytest.raises(ErrorJuego, match="código"):
        j.inscribir(2, "bob", "Bob", c1)            # código ya usado
    with pytest.raises(ErrorJuego, match="código"):
        j.inscribir(2, "bob", "Bob", "NOEXISTE")
    with pytest.raises(ErrorJuego, match="Ya estás"):
        j.inscribir(1, "ana2", "Ana", c2)
    with pytest.raises(ErrorJuego, match="ya está inscrito"):
        j.inscribir(2, "ANA", "Otra", c2)           # usuario repetido sin distinguir mayúsculas


def test_aviso_de_cada_alta_al_organizador(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), Reloj())
    c1, c2 = j.crear_codigos(2)
    j.inscribir(1, "Ana", "Ana", c1)
    with pytest.raises(ErrorJuego):
        j.inscribir(2, "bob", "Bob", c1)            # rechazada: no avisa
    j.inscribir(2, "bob", "Bob", c2)
    avisos = [json.loads(r["payload_json"])["texto"] for r in j.conn.execute(
        "SELECT payload_json FROM salida WHERE destino = ? ORDER BY id", (f"privado:{ADMIN}",))]
    assert avisos == ["Inscrito 1: @Ana.", "Inscrito 2: @bob."]


def test_solicitudes_sin_codigo(tmp_path):
    """D48: casos de borde de la solicitud sin código."""
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), Reloj())
    with pytest.raises(ErrorJuego, match="usuario"):
        j.solicitar(1, None, "Sin")
    with pytest.raises(ErrorJuego, match="organizador"):
        j.pendientes(1)
    assert j.solicitar(1, "ana", "Ana").ok and j.solicitar(2, "bob", None).ok
    with pytest.raises(ErrorJuego, match="organizador"):
        j.resolver_solicitud(1, 1, True)
    # Entra con un código mientras la solicitud está pendiente: queda resuelta.
    j.inscribir(1, "ana", "Ana", j.crear_codigos(1)[0])
    assert j.resolver_solicitud(ADMIN, 1, True).mensaje == "La solicitud de @ana ya estaba aprobada."
    with pytest.raises(ErrorJuego, match="Ya estás"):
        j.solicitar(1, "ana", "Ana")
    # Otro con el mismo @usuario ya inscrito: no se puede aprobar y sigue pendiente.
    j.solicitar(3, "ANA", None)
    with pytest.raises(ErrorJuego, match="No se puede aprobar a @ANA: Ese @usuario ya está inscrito"):
        j.resolver_solicitud(ADMIN, 3, True)
    assert [a["texto"] for a in j.pendientes(ADMIN)] == ["@bob quiere jugar.", "@ANA quiere jugar."]
    # Aprobar crea un código interno ya usado; /estado lo cuenta.
    j.resolver_solicitud(ADMIN, 2, True)
    assert tuple(j.conn.execute("SELECT COUNT(*), COUNT(tg_id) FROM codigos").fetchone()) == (2, 2)
    with pytest.raises(ErrorJuego, match="no existe"):
        j.resolver_solicitud(ADMIN, 99, True)


def test_en_el_real_el_organizador_no_se_inscribe(tmp_path):
    """En el juego real el organizador solo organiza; en el piloto sí podía jugar."""
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, modo="real"), Reloj())
    with pytest.raises(ErrorJuego, match="organizador no juega"):
        j.inscribir(ADMIN, "org", None, j.crear_codigos(1)[0])
    assert j.solicitar(ADMIN, "org", None).mensaje.startswith("Eres el organizador.")
    assert j.conn.execute("SELECT COUNT(*) FROM solicitudes").fetchone()[0] == 0
    p = Juego.abrir(tmp_path / "q.sqlite", config(tmp_path), Reloj())
    assert p.inscribir(ADMIN, "org", None, p.crear_codigos(1)[0]).ok


def test_al_cerrar_la_inscripcion_las_solicitudes_caducan(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, modo="real"), Reloj())
    inscribir(j, 5)
    j.solicitar(50, "tarde", None)
    j.cerrar_inscripcion(ADMIN)                                 # 5 < mínimo: plan B, también cierra
    assert j.conn.execute("SELECT estado FROM solicitudes").fetchone()[0] == "caducada"
    privados = [json.loads(r["payload_json"])["texto"] for r in j.conn.execute(
        "SELECT payload_json FROM salida WHERE destino = 'privado:50'")]
    assert privados[-1].startswith("La inscripción se ha cerrado")
    with pytest.raises(ErrorJuego, match="cerrada"):
        j.solicitar(51, "otro", None)
    with pytest.raises(ErrorJuego, match="cerrada"):
        j.solicitar(50, "tarde", None)


def test_umbral_d8_en_modo_real(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, modo="real"), Reloj())
    inscribir(j, 5)
    r = j.cerrar_inscripcion(ADMIN)
    assert not r.ok and j.partida()["estado"] == "plan_b"


def test_menos_de_3_no_llama_al_generador(tmp_path, monkeypatch):
    """Decisión de diseño (2026-09-27): mensaje claro y la inscripción sigue abierta."""
    from menger.generador import nucleo

    def no(*a, **k):
        raise AssertionError("no se tenía que llamar al generador")
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, esc="aldea"), Reloj())
    c = j.crear_codigos(3)
    salida = lambda: j.conn.execute("SELECT COUNT(*) FROM salida").fetchone()[0]
    for n in range(3):
        antes = salida()   # el aviso de cada alta al organizador
        with monkeypatch.context() as m:
            m.setattr(nucleo, "generar", no)
            with pytest.raises(ErrorJuego) as e:
                j.cerrar_inscripcion(ADMIN)
        assert str(e.value) == f"Hacen falta al menos 3 jugadores para generar el reparto; ahora hay {n}."
        assert j.partida()["estado"] == "inscripcion"
        assert salida() == antes
        j.inscribir(n + 1, f"jug{n + 1}", None, c[n])
    assert j.cerrar_inscripcion(ADMIN, semilla="abcd").ok and j.partida()["estado"] == "generada"


def test_piloto_genera_y_arranca(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, esc="aldea"), Reloj())
    inscribir(j, 5)
    with pytest.raises(ErrorJuego, match="organizador"):
        j.cerrar_inscripcion(1)
    assert j.cerrar_inscripcion(ADMIN, semilla="abcdef01").ok
    r = j.arrancar(ADMIN)
    assert len(r.datos["genesis"]) == 64
    for tg in range(1, 6):
        for dia in range(1, 6):                                  # D28: un encargo por día, 12 u (D37)
            enc = j.encargo_de(tg, dia)
            assert 2 <= len(enc) <= 3 and sum(enc.values()) == 1200
        assert all(j.saldo(tg, b) < c for b, c in j.encargo_de(tg).items())   # nadie empieza cubierto
    assert j.encargo_de(1) == j.encargo_de(1, 1)                 # al arrancar, el vigente es el del día 1


# --- ofertas e intercambios ----------------------------------------------------------

def test_intercambio_basico(tmp_path):
    j, _ = partida(tmp_path)
    oid = j.ofrecer(1, "2 hielo por 1 musgo").datos["oferta_id"]
    with pytest.raises(ErrorJuego):
        j.aceptar(1, oid)                                # no la propia
    r = j.aceptar(3, oid)
    assert r.ok
    assert (saldo(j, 1, "H"), saldo(j, 1, "M"), saldo(j, 3, "H"), saldo(j, 3, "M")) == (300, 100, 400, 100)
    legs = j.conn.execute("SELECT * FROM eventos WHERE operacion_id = ?", (r.datos["operacion_id"],)).fetchall()
    assert len(legs) == 2 and {l["tipo"] for l in legs} == {"INTERCAMBIO"}
    with pytest.raises(ErrorJuego, match="abierta"):
        j.aceptar(2, oid)                                # ya aceptada


def test_oferta_dirigida(tmp_path):
    j, _ = partida(tmp_path)
    oid = j.ofrecer(1, "1 h por 1 m @jug3").datos["oferta_id"]
    with pytest.raises(ErrorJuego, match="No existe la oferta"):   # para un tercero, oculta
        j.aceptar(2, oid)
    assert j.aceptar(3, oid).ok


def test_d14_6_falla_el_autor_cierra_la_oferta(tmp_path):
    j, _ = partida(tmp_path)
    oid = j.ofrecer(2, "3 musgo por 1 hielo").datos["oferta_id"]
    j.dar(2, "@jug3 1 musgo")                            # el autor se queda con 2 musgos
    r = j.aceptar(1, oid)
    assert not r.ok
    assert j.conn.execute("SELECT estado FROM ofertas WHERE id = ?", (oid,)).fetchone()[0] == "fallida"


def test_d14_6_falla_el_aceptante_la_oferta_sigue_abierta(tmp_path):
    j, _ = partida(tmp_path)
    oid = j.ofrecer(1, "1 hielo por 5 regolito").datos["oferta_id"]
    with pytest.raises(ErrorJuego, match="sigue abierta"):
        j.aceptar(2, oid)                                # tiene 4 regolitos
    assert j.conn.execute("SELECT estado FROM ofertas WHERE id = ?", (oid,)).fetchone()[0] == "abierta"


def test_ofertas_sin_reserva(tmp_path):
    """D6: dos ofertas que juntas superan el inventario; la segunda aceptada falla."""
    j, _ = partida(tmp_path)
    a = j.ofrecer(1, "4 hielo por 1 musgo").datos["oferta_id"]
    b = j.ofrecer(1, "4 hielo por 1 regolito").datos["oferta_id"]
    assert j.aceptar(3, a).ok
    assert not j.aceptar(2, b).ok
    assert saldo(j, 1, "H") == 100


def test_cancelar(tmp_path):
    j, _ = partida(tmp_path)
    oid = j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"]
    with pytest.raises(ErrorJuego):
        j.cancelar(2, str(oid))
    j.cancelar(1, str(oid))
    with pytest.raises(ErrorJuego, match="abierta"):
        j.aceptar(2, oid)


def test_dar_y_decimales_de_hielo(tmp_path):
    j, _ = partida(tmp_path)
    j.dar(1, "@jug2 1,25 hielo")
    assert (saldo(j, 1, "H"), saldo(j, 2, "H")) == (375, 125)
    with pytest.raises(ErrorJuego, match="No tienes"):
        j.dar(2, "@jug1 2 hielo")
    with pytest.raises(ErrorJuego):
        j.dar(1, "@jug1 1 hielo")
    with pytest.raises(ErrorJuego, match="no está en la partida"):
        j.dar(1, "@nadie 1 hielo")


def test_atomicidad_fallo_entre_patas(tmp_path, monkeypatch):
    j, _ = partida(tmp_path)
    oid = j.ofrecer(1, "2 hielo por 1 musgo").datos["oferta_id"]
    original = j._evento
    llamadas = []

    def roto(*a, **k):
        llamadas.append(a)
        if len(llamadas) == 2:
            raise RuntimeError("corte entre patas")
        return original(*a, **k)

    monkeypatch.setattr(j, "_evento", roto)
    antes = j.conn.execute("SELECT COUNT(*) FROM eventos").fetchone()[0]
    with pytest.raises(RuntimeError):
        j.aceptar(3, oid)
    assert j.conn.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == antes
    assert j.conn.execute("SELECT estado FROM ofertas WHERE id = ?", (oid,)).fetchone()[0] == "abierta"
    assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE payload_json LIKE '%Operación%'").fetchone()[0] == 0


def test_dos_aceptar_concurrentes(tmp_path):
    j, reloj = partida(tmp_path)
    oid = j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"]
    ruta = tmp_path / "partida.sqlite"
    resultados, barrera = [], threading.Barrier(2)

    def aceptar(tg):
        otro = Juego(db.conectar(ruta), j.cfg, reloj)
        barrera.wait()
        try:
            resultados.append(otro.aceptar(tg, oid).ok)
        except ErrorJuego:
            resultados.append(False)

    hilos = [threading.Thread(target=aceptar, args=(tg,)) for tg in (2, 3)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sorted(resultados) == [False, True]
    assert j.conn.execute("SELECT COUNT(*) FROM eventos WHERE tipo = 'INTERCAMBIO'").fetchone()[0] == 2


def test_ajuste(tmp_path):
    j, _ = partida(tmp_path)
    with pytest.raises(ErrorJuego):
        j.ajuste(1, "@jug2 +1 fibra error")
    j.ajuste(ADMIN, "@jug2 +1 fibra error de reparto")
    assert saldo(j, 2, "F") == 100
    with pytest.raises(ErrorJuego, match="negativo"):
        j.ajuste(ADMIN, "@jug2 -2 fibra quitar")
    ev = j.conn.execute("SELECT * FROM eventos WHERE tipo = 'AJUSTE'").fetchone()
    assert ev["motivo"] == "error de reparto"


def test_pausa(tmp_path):
    j, _ = partida(tmp_path)
    j.pausar(ADMIN)
    with pytest.raises(ErrorJuego, match="pausa"):
        j.ofrecer(1, "1 hielo por 1 musgo")
    j.reanudar(ADMIN)
    assert j.ofrecer(1, "1 hielo por 1 musgo").ok


def test_consultas_y_privacidad(tmp_path):
    j, _ = partida(tmp_path)
    assert "5 Hielo" in j.inventario(1)
    assert "2 Musgo" in j.encargo(1)
    j.dar(1, "@jug2 0,5 hielo")
    assert "4,50 Hielo" in j.inventario(1)
    textos = [r["payload_json"] for r in j.conn.execute("SELECT payload_json FROM salida WHERE destino = 'registro'")]
    # D5: el Registro no publica dotaciones
    assert not any("DOTACION" in t or "dotación" in t.lower() for t in textos)


def test_triggers_de_eventos(tmp_path):
    j, _ = partida(tmp_path)
    with pytest.raises(sqlite3.DatabaseError, match="solo admite INSERT"):
        j.conn.execute("UPDATE eventos SET cantidad_c = 1")
    with pytest.raises(sqlite3.DatabaseError, match="solo admite INSERT"):
        j.conn.execute("DELETE FROM eventos")
    with pytest.raises(sqlite3.DatabaseError, match="saldo negativo"):
        j.conn.execute("INSERT INTO eventos(ts, dia, tipo, operacion_id, de, a, bien, cantidad_c)"
                       " VALUES ('x', 1, 'TRANSFERENCIA', 99, 1, 2, 'H', 100000)")
    with pytest.raises(sqlite3.IntegrityError):
        j.conn.execute("INSERT INTO eventos(ts, dia, tipo, operacion_id, a, bien, cantidad_c)"
                       " VALUES ('x', 1, 'AJUSTE', 99, 2, 'H', 100)")


def test_mercado_cabe_en_un_mensaje(tmp_path):
    j, _ = partida(tmp_path)
    for _ in range(150):
        j.ofrecer(1, "1 hielo por 1 musgo")
    t = j.mercado()
    assert len(t) < 4096 and t.endswith("más.")

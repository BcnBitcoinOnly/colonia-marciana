"""Juego real v2 (D28-D39, plan técnico 15.10): encargo del día, mensaje de la mañana,
clasificación, génesis v2 con el bloque del sorteo, sorteo comprobable, configuración y los
exports v1 de los pilotos, que se siguen verificando."""

import hashlib
import json

import pytest

from menger.almacen import export
from menger.servicios import sorteo
from menger.servicios.config import cargar_config
from menger.servicios.juego import ErrorJuego, Juego
from apoyo import ADMIN, ARRANQUE, CIERRE, DOTACIONES, Reloj, config, fijar_reparto, inscribir
from conftest import RAIZ


def mensajes(j, destino):
    return [json.loads(r[0])["texto"] for r in j.conn.execute(
        "SELECT payload_json FROM salida WHERE destino = ? ORDER BY id", (destino,))]


# Un encargo distinto cada día para el jugador 1 (marte: 0 H, 1 M, 2 F, 3 R, 4 E, 5 P).
POR_DIA = [[{1: 2, 2: 2}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{3: 2, 5: 2}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{4: 1, 5: 1}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{1: 1, 3: 1}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{2: 1, 4: 1}, {0: 3, 2: 3}, {3: 4, 4: 2}]]


def _partida(tmp_path, encargos=POR_DIA, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    reloj = Reloj()
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, **kw), reloj)
    inscribir(j, 3)
    fijar_reparto(j, encargos, DOTACIONES)
    j.arrancar(ADMIN)
    return j, reloj


# --- el encargo del día ---------------------------------------------------------------------------

def test_el_encargo_vigente_cambia_con_la_medianoche_no_con_el_reloj(tmp_path):
    j, reloj = _partida(tmp_path)
    assert j.encargo_de(1) == {"M": 200, "F": 200}
    reloj.a(2, 0, 0)                                  # ya es día 2, pero la medianoche no se ha hecho
    assert j.dia_de_encargo() == 1 and j.encargo_de(1) == {"M": 200, "F": 200}
    j.tick()
    assert j.dia_de_encargo() == 2 and j.encargo_de(1) == {"R": 200, "P": 200}
    assert j.encargo(1).startswith("Tu encargo de hoy (día 2 de 5, secreto).")
    assert "- 2 Regolito: tienes 0, te falta 2" in j.encargo(1)


def test_todos_los_encargos_estan_desde_el_arranque(tmp_path):
    j, _ = _partida(tmp_path)
    assert j.conn.execute("SELECT COUNT(DISTINCT dia) FROM encargos").fetchone()[0] == 5
    assert j.encargo_de(1, 5) == {"F": 100, "E": 100}


def test_el_ultimo_dia_se_entrega_al_cierre(tmp_path):
    j, reloj = _partida(tmp_path)
    reloj.a(5, 9)
    j.tick()
    cinco = [t for t in mensajes(j, "privado:1") if "Día 5 de 5." in t]
    assert len(cinco) == 1 and "Si lo tienes completo al cierre, a las 22:00, se entrega" in cinco[0]
    assert "Se entrega al cierre, a las 22:00, todo o nada:" in j.encargo(1)
    assert "Si lo tienes completo a medianoche, se entrega" in j._narrado(1, 4)


def test_antes_de_arrancar_no_hay_encargo(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), Reloj())
    inscribir(j, 3)
    assert j.dia_de_encargo() == 0 and j.encargo(1).startswith("Todavía no hay encargo")


# --- mensajes de la mañana (D39) ---------------------------------------------------------------

def test_dia_1_con_el_arranque_y_los_demas_a_las_ocho(tmp_path):
    j, reloj = _partida(tmp_path, esc="aldea")
    primero = mensajes(j, "privado:1")[0]
    assert primero.startswith("Tu inventario:") and "Día 1 de 5." in primero
    reloj.a(2, 7, 59)
    j.tick()
    assert not any("Día 2 de 5." in t for t in mensajes(j, "privado:1"))
    reloj.a(2, 8, 0)
    j.tick()
    j.tick()
    dos = [t for t in mensajes(j, "privado:1") if "Día 2 de 5." in t]
    assert len(dos) == 1 and dos[0].startswith("Noche 1:")
    # El narrado de la aldea, con la lista del encargo de hoy.
    assert any(v.format(lista="2 Semillas y 2 Resina") in dos[0] for v in j.esc.narrado)


def test_la_variante_narrada_sale_de_la_sal(tmp_path):
    j, _ = _partida(tmp_path, esc="aldea")
    a = j._narrado(1, 3)
    assert a == j._narrado(1, 3)
    j.conn.execute("UPDATE partida SET sal = ?", ("ff" * 16,))
    otras = {j._narrado(t, d) for t in (1, 2, 3) for d in (1, 2, 3, 4, 5)}
    assert len(otras) > 1


def test_no_hay_mensaje_de_la_manana_despues_del_cierre(tmp_path):
    j, reloj = _partida(tmp_path)
    reloj.a(5, 23)                                    # el bot estuvo caído desde el arranque
    j.tick()
    assert not any(t.startswith("Noche ") for t in mensajes(j, "privado:1"))
    assert j.partida()["estado"] == "cerrada"


# --- clasificación (D35, D38 c) ------------------------------------------------------------------

def test_clasificacion_empates_racha_y_sin_ceros(tmp_path):
    j, reloj = _partida(tmp_path)
    for tg, dias in ((1, (1, 2, 3)), (2, (2, 3)), (3, ())):
        for d in dias:                                # entregas a mano: solo cuenta el libro
            j._evento("ENTREGA", 900 + d, tg, None, "H" if tg == 1 else "M", 1, d)
    clas = j.clasificacion(3)
    assert [(f["usuario"], f["dias"], f["racha"]) for f in clas] == [("jug1", 3, 3), ("jug2", 2, 2), ("jug3", 0, 0)]
    from menger.servicios import textos
    t = textos.clasificacion(clas, 3, 5)
    assert t == ("Clasificación tras el día 3 (días cumplidos):\n"
                 "- 3 días: @jug1 (racha de 3 días)\n- 2 días: @jug2 (racha de 2 días)")
    assert "jug3" not in t
    empate = [{"usuario": "a", "dias": 2, "racha": 1}, {"usuario": "b", "dias": 2, "racha": 0}]
    assert textos.clasificacion(empate, 4, 5).endswith("- 2 días: @a, @b")
    assert textos.clasificacion([], 1, 5).endswith("nadie ha cumplido todavía ningún encargo.")


# --- génesis v2 y bloque del sorteo (D38 a) ------------------------------------------------------

def test_bloque_del_sorteo_comprometido_en_el_genesis(tmp_path):
    j, _ = _partida(tmp_path, altura_bloque_arranque=870_000)
    horas = (CIERRE - ARRANQUE).total_seconds() / 3600     # 108
    assert j.partida()["bloque_sorteo"] == 870_000 + 6 * int(horas) + 72 == 870_720
    assert mensajes(j, "registro")[0] == ("Arranca la partida. El sorteo usará el bloque de Bitcoin de altura 870720. "
                                          f"Hash de génesis: {j.partida()['hash_genesis']}")
    # Otra altura, otro génesis: la altura forma parte del compromiso.
    j2, _ = _partida(tmp_path / "otra", altura_bloque_arranque=870_001)
    assert j2.partida()["hash_genesis"] != j.partida()["hash_genesis"]


def test_modo_real_exige_la_altura(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, modo="real", minimo_inscritos=3), Reloj())
    inscribir(j, 3)
    fijar_reparto(j, POR_DIA, DOTACIONES)
    with pytest.raises(ErrorJuego, match="altura_bloque_arranque"):
        j.arrancar(ADMIN)
    assert j.partida()["estado"] == "generada"


def test_el_genesis_cubre_los_encargos_de_todos_los_dias(tmp_path):
    a, _ = _partida(tmp_path / "a")
    otros = [list(d) for d in POR_DIA]
    otros[4] = [{2: 1, 5: 1}] + POR_DIA[4][1:]           # solo cambia el encargo del día 5 del jugador 1
    b, _ = _partida(tmp_path / "b", encargos=otros)
    assert a.partida()["hash_genesis"] != b.partida()["hash_genesis"]


def test_la_partida_dura_cuatro_noches(tmp_path):
    from dataclasses import replace
    from datetime import timedelta
    j = Juego.abrir(tmp_path / "p.sqlite", replace(config(tmp_path), cierre=CIERRE - timedelta(days=1)), Reloj())
    inscribir(j, 3)
    with pytest.raises(ErrorJuego, match="4 noches"):
        j.cerrar_inscripcion(ADMIN, semilla="abcd")


# --- sorteo (D34) -------------------------------------------------------------------------------

PAP = b"num,papeletas\n1,3\n4,1\n7,2\n"


def test_sorteo_reproducible_y_comprobable():
    sal, bloque = "ab" * 16, "00000000000000000002" + "c" * 44
    g = sorteo.ganador(sal, bloque, PAP)
    esperado = int(hashlib.sha256(sal.encode() + bloque.encode() + PAP).hexdigest(), 16) % 6
    assert g["indice"] == esperado and g["total"] == 6
    assert g["num"] == [1, 1, 1, 4, 7, 7][esperado]
    assert sorteo.ganador(sal, bloque.upper(), PAP) == g          # el hash en mayúsculas es el mismo
    ganadores = {sorteo.ganador(sal, f"{k:064x}", PAP)["num"] for k in range(200)}
    assert ganadores == {1, 4, 7}                                   # con otro bloque, otro resultado


def test_sorteo_sin_papeletas_y_entradas_invalidas():
    assert sorteo.ganador("ab" * 16, "c" * 64, b"num,papeletas\n") is None
    with pytest.raises(sorteo.ErrorSorteo):
        sorteo.ganador("ab" * 16, "no-es-un-hash", PAP)
    with pytest.raises(sorteo.ErrorSorteo):
        sorteo.ganador("ab" * 16, "c" * 64, b"num,papeletas\n4,1\n1,3\n")       # no canónico
    with pytest.raises(sorteo.ErrorSorteo):
        sorteo.ganador("ab" * 16, "c" * 64, b"num,dias\n1,3\n")


def test_herramienta_del_sorteo(tmp_path, capsys):
    import runpy
    import sys
    (tmp_path / "papeletas.csv").write_bytes(PAP)
    (tmp_path / "jugadores.csv").write_text("num,username\n1,ana\n4,bea\n7,cai\n")
    argv = sys.argv
    sys.argv = ["sorteo", "--export", str(tmp_path), "--sal", "ab" * 16, "--bloque", "c" * 64]
    try:
        with pytest.raises(SystemExit) as e:
            runpy.run_path(str(RAIZ / "herramientas" / "sorteo.py"), run_name="__main__")
    finally:
        sys.argv = argv
    assert e.value.code == 0
    g = sorteo.ganador("ab" * 16, "c" * 64, PAP)
    nombre = {1: "ana", 4: "bea", 7: "cai"}[g["num"]]
    assert f"Gana el jugador {g['num']}: @{nombre}" in capsys.readouterr().out


# --- configuración ---------------------------------------------------------------------------------

def _toml(tmp_path, extra):
    d = tmp_path / "data"
    d.mkdir(exist_ok=True)
    ruta = d / "partida.toml"
    ruta.write_text(f'escenario = "{RAIZ / "escenarios" / "marte.toml"}"\nmodo = "piloto"\n'
                    f'arranque = "2026-11-02T10:00"\ncierre = "2026-11-06T22:00"\nadmins = [1]\n'
                    f'dir_datos = "{d}"\n' + extra)
    return ruta


def test_config_v2(tmp_path):
    cfg = cargar_config(_toml(tmp_path, "eventos = 1\naltura_bloque_arranque = 870000\n"))
    assert (cfg.eventos, cfg.altura_bloque_arranque) == (1, 870000)
    for viejo in ("ingreso_diario = 1\n", "prob_evento = 0.5\n"):
        with pytest.raises(ValueError, match="piloto C"):
            cargar_config(_toml(tmp_path, viejo))
    with pytest.raises(ValueError, match="entero"):
        cargar_config(_toml(tmp_path, "eventos = -1\n"))


# --- exports v1 de los pilotos ---------------------------------------------------------------------

def test_un_export_v1_se_sigue_verificando():
    """Un export del encargo único (objetivos.csv, génesis v1), fabricado con la fórmula de entonces."""
    sal = "12" * 16
    eventos = (b"id,ts,dia,tipo,operacion_id,de,a,bien,cantidad_c,oferta_id,motivo\n"
               b"1,2026-10-05T08:00:00Z,0,DOTACION,0,,1,H,500,,\n"
               b"2,2026-10-05T08:00:00Z,0,DOTACION,0,,2,M,300,,\n"
               b"3,2026-10-05T10:00:00Z,1,TRANSFERENCIA,1,1,2,H,100,,\n"
               b"4,2026-10-05T22:00:00Z,1,INGRESO,2,,1,M,100,,ingreso\n")
    objetivos = b"num,bien,cantidad_c\n1,M,200\n2,H,200\n"
    dia0 = eventos.split(b"\n")
    g = hashlib.sha256(b"menger-genesis\n" + b"\n".join(dia0[:3]) + b"\n" + objetivos + sal.encode()).hexdigest()
    d1 = hashlib.sha256(g.encode() + dia0[0] + b"\n" + b"\n".join(dia0[3:5]) + b"\n").hexdigest()
    cadena = export.recalcular_cadena(eventos, objetivos, sal, dias=1)
    assert cadena == {0: g, 1: d1}


def test_un_export_v2_sin_sus_ficheros_no_se_verifica(tmp_path):
    j, reloj = _partida(tmp_path)
    out = j.exportar()
    with pytest.raises(ValueError, match="cantidades.csv"):
        export.recalcular_cadena((out / "eventos.csv").read_bytes(), (out / "encargos.csv").read_bytes(), "00" * 16)


# --- /clasificacion por privado (fase 3) -----------------------------------------------------------

def test_clasificacion_por_privado(tmp_path):
    j, reloj = _partida(tmp_path)
    assert j.clasificacion_privada(1) == "Todavía no hay clasificación: sale tras la primera medianoche."
    reloj.a(2, 0, 0)
    j.tick()
    t = j.clasificacion_privada(1)
    assert t.startswith("Clasificación tras el día 1 (días cumplidos):")
    assert t.endswith("de 1.") and "Tú llevas" in t
    # Es la misma que publicó el Registro esa noche.
    assert t.split("\n\nTú llevas")[0] in mensajes(j, "registro")

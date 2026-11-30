"""El juego real v2 entero, de la inscripción al cierre, por el código real del bot contra el
Telegram falso (plan técnico 15.10): generador diario de 12 u, encargo de cada día, entrega,
reposición, 2 eventos, clasificación, papeletas y la cadena recalculada desde el export.
Sustituye a la prueba de la partida C (encargo único, ingreso y probabilidad de evento)."""

import asyncio
import json
import re

import pytest


from menger.almacen import export
from menger.dominio.reglamento import a_html as reglamento_a_html
from menger.servicios import sorteo
from menger.servicios.juego import ErrorJuego, Juego
from menger.telegram.ensayo import TEMAS, ensayar
from apoyo import Reloj, config
from conftest import RAIZ


@pytest.fixture(scope="module")
def partida(tmp_path_factory):
    return asyncio.run(ensayar(tmp_path_factory.mktemp("v2") / "p", n=5, semilla="c0ffee",
                               config_extra={"ofertas_abiertas_max": 3}))


def test_se_juega_entera(partida):
    j = partida["juego"]
    assert partida["coincide"] and partida["pendientes"] == 0          # cadena recalculada y cola vacía
    assert j.partida()["estado"] == "cerrada"
    tipos = dict(j.conn.execute("SELECT tipo, COUNT(*) FROM eventos GROUP BY tipo").fetchall())
    assert tipos["INTERCAMBIO"] > 0 and "INGRESO" not in tipos
    assert j.conn.execute("SELECT COUNT(DISTINCT dia) FROM eventos WHERE tipo = 'EVENTO'").fetchone()[0] == 2


def test_encargos_de_12_cada_dia_y_tope_del_dia_1(partida):
    j = partida["juego"]
    for (tg,) in j.conn.execute("SELECT tg_id FROM jugadores"):
        for dia in range(1, 6):
            assert sum(j.encargo_de(tg, dia).values()) == 1200
        dot = dict(j.conn.execute("SELECT bien, SUM(cantidad_c) FROM eventos WHERE tipo = 'DOTACION' AND a = ?"
                                  " GROUP BY bien", (tg,)).fetchall())
        assert all(dot.get(b, 0) <= q // 4 for b, q in j.encargo_de(tg, 1).items())


def test_cada_noche_se_vuelve_a_la_cantidad_inicial(partida):
    """D29: tras la reposición, cada bien queda en [inicial - 1, inicial] salvo tras una cosecha."""
    j = partida["juego"]
    inicial = dict(j._filas_cantidades())
    for n in range(1, 5):
        cosecha = {r[0] for r in j.conn.execute(
            "SELECT DISTINCT bien FROM eventos WHERE tipo = 'EVENTO' AND dia <= ? AND motivo != 'plaga'", (n,))}
        plaga = {r[0] for r in j.conn.execute(
            "SELECT DISTINCT bien FROM eventos WHERE tipo = 'EVENTO' AND dia = ? AND motivo = 'plaga'", (n,))}
        for b, q in inicial.items():
            tot = j.conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN de IS NULL THEN cantidad_c WHEN a IS NULL THEN -cantidad_c ELSE 0 END), 0)"
                " FROM eventos"
                " WHERE bien = ? AND (dia < ? OR (dia = ? AND tipo != 'EVENTO'))", (b, n, n)).fetchone()[0]
            if b not in cosecha | plaga:
                assert q - 100 < tot <= q, (n, b, tot, q)


def test_nadie_recibe_el_encargo_de_manana(partida):
    j = partida["juego"]
    for r in j.conn.execute("SELECT a, dia, bien FROM eventos WHERE tipo = 'REPOSICION'"):
        assert r["bien"] not in j.encargo_de(r["a"], r["dia"] + 1)


def test_clasificacion_papeletas_y_sorteo(partida):
    j = partida["juego"]
    registro = [m.texto for m in partida["tg"].en(partida["grupo"], TEMAS["registro"])]
    clas = [t for t in registro if "Clasificación" in t]
    assert len(clas) == 5 and clas[-1].startswith("Partida cerrada. Clasificación final")
    out = j.cfg.dir_datos / "export"
    pap = (out / "papeletas.csv").read_bytes()
    dias = {num: len(d) for num, d in ((j._jugador(t)["num"], d) for t, d in j.dias_cumplidos().items())}
    assert export.leer_csv(pap) == sorted((n, d) for n, d in dias.items() if d)
    ultimo = registro[-1]
    if any(dias.values()):
        assert ultimo.startswith("Papeletas del sorteo")
        # La lista publicada va en el orden del sorteo: el de papeletas.csv, por número de jugador.
        publicadas = [(int(n), int(k)) for n, k in re.findall(r"^- n\.º (\d+) @\S+: (\d+) papeletas?$", ultimo, re.M)]
        assert publicadas == export.leer_csv(pap)
        for t, d in j.dias_cumplidos().items():
            assert any(m.endswith(f"Tu número de jugador es {j._jugador(t)['num']}.")
                       for m in (x.texto for x in partida["tg"].en(t))), t
        g = sorteo.ganador(j.partida()["sal"], "ab" * 32, pap)
        assert g == sorteo.ganador(j.partida()["sal"], "AB" * 32, pap) and dias[g["num"]] > 0
    else:
        assert ultimo == "Nadie ha cumplido ningún día: no hay sorteo."


def test_mensajes_de_la_manana(partida):
    """D39: uno por jugador y día, a partir del día 2, con lo de la noche y el encargo narrado."""
    tg = partida["tg"]
    for t in range(1, 6):
        textos = [m.texto for m in tg.en(t) if m.texto.startswith("Noche ")]
        assert [x.split(":")[0] for x in textos] == ["Noche 1", "Noche 2", "Noche 3", "Noche 4"]
        assert all(f"Día {n + 1} de 5." in x for n, x in enumerate(textos, start=1))


def test_reglamento_v2(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, esc="aldea", url_miniapp="https://x.ejemplo/",
                                                    ofertas_abiertas_max=3), Reloj())
    t = j.texto_reglamento()
    assert "puedes tener hasta 3 abiertas a la vez." in t and "varias abiertas" not in t
    assert "solo ella la ve y puede aceptarla" in t
    assert "**Por la noche.** Después de las entregas, la aldea repone" in t
    assert "Y algunas noches hay una plaga o una buena cosecha de un bien" in t
    assert "de las 4 noches" not in t   # D40 c: sin el número de eventos


def test_publicar_reglamento_sin_grupo_avisa(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), Reloj())
    with pytest.raises(ErrorJuego, match="Primero liga el grupo"):
        j.publicar_reglamento(999)
    assert j.conn.execute("SELECT COUNT(*) FROM salida").fetchone()[0] == 0


def test_reglamento_v2_cubre_la_partida_diaria(tmp_path):
    """Fase 3: encargo diario, entrega todo o nada, noche, clasificación, premio y mensaje de las 08:00
    (D28-D40), sin hipótesis ni «Menger» (D16, D21). Con y sin app."""
    for url in (None, "https://x.ejemplo/"):
        j = Juego.abrir(tmp_path / f"r{bool(url)}.sqlite",
                        config(tmp_path, esc="aldea", url_miniapp=url, bounty="30.000"), Reloj())
        t = j.texto_reglamento()
        for trozo in ("**Un encargo cada día**", "de 12 unidades de 2 o 3 bienes",
                      "a las 08:00 el bot te lo cuenta", "**Entrega, todo o nada**", "El último día se entrega al "
                      "cierre, a las 22:00.", "Tu inventario dura toda la partida", "## Clasificación y premio",
                      "las rachas de dos o más días seguidos", "solo quien lleva alguno",
                      "**Premio: 30.000 sats para una sola persona, por sorteo**",
                      "una papeleta por cada día cumplido", "bloque de Bitcoin", "no hace falta ir para ganar",
                      "Y algunas noches hay una plaga o una buena cosecha", "**En la aldea no hay dinero:**",
                      "los encargos de todos los días"):
            assert trozo in t, (url, trozo)
        for fuera in ("Menger", "{", "}", "medio de intercambio", "de las 4 noches", "objetivo", "ingreso",
                      "cobra"):
            assert fuera not in t, (url, fuera)
        partes = j.partes_reglamento()
        assert len(partes) == 2 and "\n\n".join(partes) == t
        assert all(len(reglamento_a_html(p)) < 4096 for p in partes)


def test_reglamento_sin_premio(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path, esc="aldea", bounty="0"), Reloj())
    t = j.texto_reglamento()
    assert "Esta partida no tiene premio: se juega por la clasificación." in t and "sorteo" not in t


@pytest.mark.parametrize("esc", ["aldea", "marte"])
@pytest.mark.parametrize("app", [False, True])
def test_reglamento_cabe_en_dos_mensajes_con_fechas_largas(tmp_path, esc, app):
    """Telegram corta a 4096 caracteres. Sin recortar texto aprobado (D10), el reglamento va en dos mensajes
    fijados (decisión de diseño, 2026-10-10), partidos por secciones y cada uno con margen."""
    from menger.dominio import escenario, reglamento
    e = escenario.cargar(RAIZ / "escenarios" / f"{esc}.toml")
    plantilla = (reglamento.PLANTILLA_APP if app else reglamento.PLANTILLA).read_text(encoding="utf-8")
    partes = reglamento.partes(e, plantilla, bounty="30.000", dias_comercio="5",
                               fecha_inscripcion="miércoles 28 de octubre a las 23:59 CET",
                               fecha_arranque="lunes 2 de noviembre a las 10:00 CET",
                               fecha_cierre="viernes 6 de noviembre a las 22:00 CET",
                               fecha_charla="sábado 14 de noviembre",
                               texto_abiertas="puedes tener hasta 3 abiertas a la vez.")
    assert len(partes) == 2
    assert all(len(reglamento.a_html(p)) < 4060 for p in partes)
    uno, dos = partes
    assert "## Cómo se juega" in uno and ("## La app" if app else "## Comandos") in uno
    assert dos.startswith("**Por la noche.**")
    for seccion in ("## Clasificación y premio", "## El grupo", "## Transparencia"):
        assert seccion in dos and seccion not in uno
    assert reglamento.CORTE not in uno + dos


@pytest.mark.parametrize("app", [False, True])
def test_reglamento_conserva_el_texto_aprobado(tmp_path, app):
    """Lo que se recortó para caber en un mensaje vuelve (D10), y en Marte el suceso cae sobre un suministro."""
    from menger.dominio import escenario, reglamento
    marte = escenario.cargar(RAIZ / "escenarios" / "marte.toml")
    aldea = escenario.cargar(RAIZ / "escenarios" / "aldea.toml")
    plantilla = (reglamento.PLANTILLA_APP if app else reglamento.PLANTILLA).read_text(encoding="utf-8")
    t = reglamento.renderizar(marte, plantilla, bounty="30.000")
    assert "En la charla se revela la clave para comprobarlo." in t
    assert "Todas las operaciones y los días cumplidos se publican en el Registro" in t
    assert "una plaga o una buena cosecha de un suministro:" in t and "de un bien:" not in t
    assert "una plaga o una buena cosecha de un bien:" in reglamento.renderizar(aldea, plantilla)
    if not app:
        assert "Si respondes al mensaje de una oferta, la tuya va dirigida a su autor." in t
        assert "Ej.: /dar @ana 1 " in t

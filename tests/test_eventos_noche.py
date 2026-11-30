"""La noche del juego v2 en el libro (D28-D31, D38 b): entrega, deterioro, reposición y
eventos entran como eventos del día, en su orden, cuadran con las funciones puras de
noche_diaria y con el hash; la sal no sale por ningún sitio; lo de cada uno, solo por privado.

Sustituye a las pruebas del ingreso diario y de la probabilidad de evento del piloto C: las
propiedades puras (plan, guarda, cosecha de reserva, equidad) están en test_noche_diaria."""

import json
from datetime import timedelta

from menger.almacen import export
from menger.miniapp import rutas as api
from menger.servicios import noche_diaria as nd
from menger.servicios.juego import Juego
from apoyo import ADMIN, DOTACIONES, OBJETIVOS, Reloj, config, fijar_reparto, inscribir

SAL = "00" * 16    # la de fijar_reparto


def _jugar(tmp_path, eventos, encargos=OBJETIVOS, dotaciones=DOTACIONES, inicial=None, hasta_cierre=True):
    reloj = Reloj()
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), reloj)
    inscribir(j, 3)
    fijar_reparto(j, encargos, dotaciones, inicial, eventos)
    j.arrancar(ADMIN)
    reloj.a(5, 12) if not hasta_cierre else None
    if hasta_cierre:
        reloj.a(5, 23)
    j.tick()
    return j, reloj


def _evs(j, tipo):
    return j.conn.execute("SELECT * FROM eventos WHERE tipo = ? ORDER BY id", (tipo,)).fetchall()


def test_eventos_del_plan_entran_en_el_libro_y_el_hash(tmp_path):
    plan = {1: nd.PlanEvento("cosecha", (2, 1, 3, 4, 5)), 3: nd.PlanEvento("cosecha", (4, 1, 2, 3, 5))}
    j, _ = _jugar(tmp_path, plan)
    ev = _evs(j, "EVENTO")
    assert sorted({(e["dia"], e["bien"], e["motivo"]) for e in ev}) == [(1, "F", "cosecha"), (3, "E", "cosecha")]
    assert all(e["cantidad_c"] == 100 and e["a"] is not None for e in ev) and len(ev) == 2 * 3
    out = j.exportar()
    cadena = export.recalcular_cadena(*((out / f).read_bytes() for f in ("eventos.csv", "encargos.csv")), SAL, 5,
                                      cantidades_csv=(out / "cantidades.csv").read_bytes(),
                                      genesis_csv=(out / "genesis.csv").read_bytes())
    assert cadena[0] == j.partida()["hash_genesis"]
    assert all(cadena[d] == h for d, h in j.conn.execute("SELECT dia, hash FROM hashes"))


def test_plaga_imposible_va_al_libro_como_cosecha_por_guarda(tmp_path):
    # Todos piden todo lo que hay de cada bien (inicial = demanda): ninguna plaga pasa la guarda.
    dot = [[4, 4, 4, 4, 4, 4]] * 3
    enc = [{1: 4, 2: 4, 3: 4, 4: 4, 5: 4}] * 3
    j, _ = _jugar(tmp_path, {2: nd.PlanEvento("plaga", (1, 2, 3, 4, 5))}, enc, dot)
    ev = _evs(j, "EVENTO")
    assert {e["motivo"] for e in ev} == {"cosecha-por-guarda"} and {e["dia"] for e in ev} == {2}
    registro = [json.loads(p)["texto"] for (p,) in j.conn.execute(
        "SELECT payload_json FROM salida WHERE destino = 'registro'")]
    assert "Noche 2: buena cosecha de Musgo. Cada uno recibe 1 Musgo." in registro


def test_el_libro_cuadra_con_la_noche_pura(tmp_path):
    """Lo que escribe la medianoche es exactamente lo que calcula noche_diaria."""
    plan = {2: nd.PlanEvento("plaga", (3, 1, 2, 4, 5))}
    # Día 1: el jugador 1 lo tiene todo (entrega); los demás no.
    enc = [{1: 2, 2: 2}, {0: 3, 2: 3}, {2: 4, 4: 2}]
    dot = [[5, 2, 3, 0, 3, 1], [0, 3, 0, 6, 0, 2], [2, 2, 1, 3, 0, 0]]
    j, _ = _jugar(tmp_path, plan, enc, dot, hasta_cierre=False)
    t = [[q * 100 for q in fila] for fila in dot]
    recibido = [[0] * 6 for _ in range(3)]
    encargos = [enc] * 5
    for n in range(1, 5):
        r = nd.noche(SAL, n, t, encargos, [sum(x[b] for x in dot) for b in range(6)], 0, plan, recibido)
        libro = {tipo: sorted((e["de"] or e["a"], e["bien"], e["cantidad_c"]) for e in j.conn.execute(
            "SELECT * FROM eventos WHERE dia = ? AND tipo = ?", (n, tipo)))
            for tipo in ("ENTREGA", "DERRETIDO", "REPOSICION", "EVENTO")}
        bienes = "HMFREP"
        assert libro["ENTREGA"] == sorted((i + 1, bienes[b], q * 100) for i, si in enumerate(r.entregaron) if si
                                          for b, q in enc[i].items())
        assert libro["DERRETIDO"] == sorted((i + 1, "H", p) for i, p in enumerate(r.deterioro_c) if p)
        assert libro["REPOSICION"] == sorted((i + 1, bienes[b], x * 100) for i, f in enumerate(r.reposicion)
                                             for b, x in enumerate(f) if x)
        assert libro["EVENTO"] == (sorted((i + 1, bienes[r.evento.bien], abs(c)) for i, c in
                                          enumerate(r.evento.deltas_c) if c) if r.evento else [])
    assert [[j.saldo(tg, b) for b in "HMFREP"] for tg in (1, 2, 3)] == t


def test_entrega_y_orden_de_la_noche(tmp_path):
    # Ningún bien en el encargo de todos: si no, nadie podría recibir su reposición (el generador
    # lo garantiza con la holgura; aquí el reparto es a mano).
    enc = [{1: 2, 2: 2}, {0: 3, 2: 3}, {3: 4, 4: 2}]
    dot = [[5, 2, 3, 0, 3, 1], [0, 3, 0, 6, 0, 2], [2, 2, 1, 3, 0, 0]]
    j, _ = _jugar(tmp_path, {}, enc, dot, hasta_cierre=False)
    noche1 = [(e["tipo"], e["de"], e["a"]) for e in j.conn.execute("SELECT * FROM eventos WHERE dia = 1 ORDER BY id")]
    tipos = [t for t, _, _ in noche1]
    assert tipos == sorted(tipos, key=["ENTREGA", "DERRETIDO", "REPOSICION", "EVENTO"].index)
    assert {(de, a) for t, de, a in noche1 if t == "ENTREGA"} == {(1, None)}   # solo el 1 lo tenía todo
    assert j.dias_cumplidos(1) == {1: {1}, 2: set(), 3: set()}
    # Lo entregado vuelve: la reposición deja las existencias en la cantidad inicial (D29).
    inicial = [sum(x[b] for x in dot) * 100 for b in range(6)]
    for b, q in zip("HMFREP", inicial):
        tot = j.conn.execute("SELECT COALESCE(SUM(cantidad_c), 0) FROM saldos WHERE bien = ?", (b,)).fetchone()[0]
        assert q - 100 < tot <= q


def test_la_sal_no_sale_y_lo_de_cada_uno_va_por_privado(tmp_path):
    plan = {1: nd.PlanEvento("cosecha", (2, 1, 3, 4, 5)), 4: nd.PlanEvento("plaga", (3, 1, 2, 4, 5))}
    j, reloj = _jugar(tmp_path, plan, hasta_cierre=False)
    reloj.a(5, 9)
    j.tick()                                                     # mensajes de la mañana del día 5
    sal = j.partida()["sal"]
    assert not any(sal in p for (p,) in j.conn.execute("SELECT payload_json FROM salida"))
    estado = api.atender(j, j._jugador(1), "GET", "/api/estado")[1]
    assert sal not in json.dumps(estado)
    out = j.exportar()
    assert all(sal not in f.read_text() for f in out.iterdir())
    registro = [json.loads(p)["texto"] for (p,) in j.conn.execute(
        "SELECT payload_json FROM salida WHERE destino = 'registro'")]
    assert not any("te toca" in t or "pierdes" in t for t in registro)     # nada de inventarios en público
    assert any(t.startswith("Noche 1: buena cosecha") for t in registro)
    manana = [json.loads(p)["texto"] for (d, p) in j.conn.execute("SELECT destino, payload_json FROM salida")
              if d == "privado:1" and "Noche 4:" in p]
    assert len(manana) == 1 and "Día 5 de 5." in manana[0]


def test_sin_plan_no_hay_eventos(tmp_path):
    j, _ = _jugar(tmp_path, {})
    assert _evs(j, "EVENTO") == []
    assert j.conn.execute("SELECT COUNT(*) FROM eventos WHERE tipo = 'EVENTO'").fetchone()[0] == 0

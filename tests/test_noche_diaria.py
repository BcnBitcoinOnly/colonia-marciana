"""La noche del juego real v2 en funciones puras (D29, D30, D31, D38 b; plan técnico §15.4).

Reposición hasta la cantidad inicial, reparto (nunca el encargo de mañana, total ±1 por noche,
equitativo), eventos con su guarda y la cosecha de reserva, y la entrega todo o nada.
"""

import random

import pytest

from menger.dominio.cantidades import CENT
from menger.generador import diario
from menger.generador.modelo import cargar_parametros
from menger.servicios import noche_diaria as nd
from conftest import RAIZ

PD = cargar_parametros(RAIZ / "config" / "generador-diario.toml").con(reinicios=2, pasos=4000)
PER = 0
SAL = "5a" * 16


@pytest.fixture(scope="module")
def r30():
    return diario.generar(30, PER, PD, "0030", SAL)


def _jugar_al_azar(r, sal, semilla):
    """Una partida con movimientos arbitrarios (cualquiera da cualquier cosa que tenga) entre
    noches: las propiedades de la noche no pueden depender de cómo se juegue."""
    rng = random.Random(semilla)
    t = [[q * CENT for q in fila] for fila in r.dotaciones]
    recibido = [[0] * 6 for _ in t]
    historia = []
    for n_noche in range(1, r.dias):
        for _ in range(40 * r.n):
            i, j, b = rng.randrange(r.n), rng.randrange(r.n), rng.randrange(6)
            c = min(t[i][b], CENT * rng.randint(1, 3))
            if i != j and c > 0:
                t[i][b] -= c
                t[j][b] += c
        antes = [list(x) for x in t]
        res = nd.noche(sal, n_noche, t, r.encargos, r.cantidad_inicial, r.perecedero, r.eventos, recibido)
        historia.append((n_noche, antes, res, [list(x) for x in t]))
    return historia, recibido


@pytest.mark.parametrize("semilla", range(5))
def test_reposicion_hasta_la_cantidad_inicial(r30, semilla):
    """Tras la reposición (antes del evento), cada bien que estaba por debajo de su cantidad
    inicial queda a menos de 1 unidad de ella; el que estaba por encima no recibe nada."""
    for n_noche, _, res, despues in _jugar_al_azar(r30, SAL, semilla)[0]:
        exist = [sum(x[b] for x in despues) for b in range(6)]
        if res.evento:
            exist[res.evento.bien] -= sum(res.evento.deltas_c)
        for b in range(6):
            q = r30.cantidad_inicial[b] * CENT
            repuesto = sum(x[b] for x in res.reposicion) * CENT
            if exist[b] - repuesto >= q:
                assert repuesto == 0, (n_noche, b)
            else:
                assert q - CENT < exist[b] <= q, (n_noche, b)


@pytest.mark.parametrize("semilla", range(5))
def test_nunca_un_bien_del_encargo_de_manana(r30, semilla):
    for n_noche, _, res, _ in _jugar_al_azar(r30, SAL, semilla)[0]:
        manana = r30.encargos[n_noche]
        for i in range(r30.n):
            for b in range(6):
                if res.reposicion[i][b]:
                    assert b not in manana[i], (n_noche, i, b)


@pytest.mark.parametrize("semilla", range(5))
def test_total_por_jugador_y_noche_casi_igualado(r30, semilla):
    """El cupo de ±1 es un objetivo, no una garantía: si los elegibles de un bien ya están
    llenos, alguno se pasa (variante de la fase 0). Medido aquí: en ~60 % de las noches ±1, el
    resto ±2 y rara vez ±3."""
    for _, _, res, _ in _jugar_al_azar(r30, SAL, semilla)[0]:
        tot = [sum(x) for x in res.reposicion]
        assert max(tot) - min(tot) <= 3, tot


def test_equidad_del_bien_de_alta_demanda(r30):
    """Fase 0: con N = 30 la diferencia máx-mín de lo recibido del bien de alta demanda en la
    partida es ~4 de media (óptimo ~2,75). Aquí, una cota holgada para detectar regresiones."""
    difs = []
    for semilla in range(8):
        _, recibido = _jugar_al_azar(r30, SAL, semilla)
        rec = [x[r30.alta] for x in recibido]
        difs.append(max(rec) - min(rec))
    assert sum(difs) / len(difs) <= 8, difs


def test_entrega_todo_o_nada():
    t = [[0, 200, 100, 0, 0, 0], [0, 200, 200, 0, 0, 0]]
    enc = [{1: 2, 2: 2}, {1: 2, 2: 2}]
    assert nd.entregas(t, enc) == [False, True]
    # Sin reposición (cantidad inicial 0) para ver solo la entrega.
    res = nd.noche(SAL, 1, t, [enc, [{3: 1, 4: 1}] * 2], [0] * 6, PER, {}, [[0] * 6, [0] * 6])
    assert res.entregaron == [False, True]
    assert t == [[0, 200, 100, 0, 0, 0], [0, 0, 0, 0, 0, 0]]


def test_perecedero_repuesto_sin_desfase():
    """Con floor, tras varias noches el perecedero sigue a menos de 1 unidad de la cantidad inicial."""
    inicial = [10, 1, 1, 1, 1, 1]
    t = [[500, 0, 0, 0, 0, 0], [500, 0, 0, 0, 0, 0]]
    enc = [[{1: 1, 2: 1}, {1: 1, 2: 1}]] * 6
    recibido = [[0] * 6, [0] * 6]
    for k in range(1, 5):
        nd.noche(SAL, k, t, enc, inicial, PER, {}, recibido)
        assert 9 * CENT < sum(x[PER] for x in t) <= 10 * CENT


def test_bien_por_encima_de_la_inicial_no_se_repone():
    assert nd.reposicion_por_bien([5, 5], [700, 450]) == [0, 0]
    assert nd.reposicion_por_bien([5, 5], [300, 399]) == [2, 1]


def test_plan_eventos_determinista_y_en_noches_distintas():
    for k in range(50):
        sal = f"{k:032x}"
        p = nd.plan_eventos(sal, 4, 2, PER, 1)
        assert p == nd.plan_eventos(sal, 4, 2, PER, 1)
        assert len(p) == 2 and set(p) <= {1, 2, 3, 4}
        assert all(sorted(e.orden) == [2, 3, 4, 5] for e in p.values())
    tipos = {e.tipo for k in range(50) for e in nd.plan_eventos(f"{k:032x}", 4, 2, PER, 1).values()}
    assert tipos == {"plaga", "cosecha"}


@pytest.mark.parametrize("alta", [1, 2, 3, 4, 5])
def test_plan_eventos_sin_el_bien_de_alta_demanda(alta):
    """D45: ni el perecedero ni el de alta demanda entran en el sorteo de eventos, sea cual sea."""
    for k in range(50):
        for e in nd.plan_eventos(f"{k:032x}", 4, 2, PER, alta).values():
            assert PER not in e.orden and alta not in e.orden and len(e.orden) == 4


def test_cosecha_por_guarda_cae_en_un_elegible():
    """D45 con D38 b: si ningún elegible admite la plaga, la cosecha va al primero del orden, que
    nunca es el de alta demanda."""
    plan = nd.plan_eventos("00" * 16, 4, 2, PER, 1)
    for e in plan.values():
        ev = nd.evento(nd.PlanEvento("plaga", e.orden), [[0] * 6, [0] * 6], demanda_manana=[0] * 6)
        assert ev.motivo == "cosecha-por-guarda" and ev.bien == e.orden[0] and ev.bien != 1


def test_plaga_con_guarda_pasa_al_siguiente_bien():
    """El primer bien sorteado dejaría las existencias por debajo de la demanda de mañana: la
    plaga cae sobre el siguiente."""
    plan = nd.PlanEvento("plaga", (1, 2, 3, 4, 5))
    t = [[0, 300, 600, 0, 0, 0], [0, 300, 600, 0, 0, 0]]
    ev = nd.evento(plan, t, demanda_manana=[0, 6, 0, 0, 0, 0])
    assert ev.motivo == "plaga" and ev.bien == 2 and ev.deltas_c == (-200, -200)


def test_plaga_imposible_se_convierte_en_cosecha():
    """D38 b: ningún bien admite la plaga (guarda o nadie pierde nada) -> cosecha del primero."""
    plan = nd.PlanEvento("plaga", (3, 1, 2, 4, 5))
    t = [[0, 300, 200, 100, 0, 0], [0, 300, 200, 100, 0, 0]]
    ev = nd.evento(plan, t, demanda_manana=[0, 6, 0, 0, 0, 0])
    assert ev.motivo == "cosecha-por-guarda" and ev.bien == 3 and ev.deltas_c == (CENT, CENT)


def test_cosecha():
    ev = nd.evento(nd.PlanEvento("cosecha", (4, 1, 2, 3, 5)), [[0] * 6] * 3, [0] * 6)
    assert ev.motivo == "cosecha" and ev.bien == 4 and ev.deltas_c == (CENT,) * 3


@pytest.mark.parametrize("semilla", range(5))
def test_la_guarda_deja_cubierta_la_demanda_de_manana(r30, semilla):
    for n_noche, _, res, despues in _jugar_al_azar(r30, SAL, semilla)[0]:
        if res.evento and res.evento.motivo == "plaga":
            b = res.evento.bien
            dem = sum(e.get(b, 0) for e in r30.encargos[n_noche])
            assert sum(x[b] for x in despues) >= dem * CENT


def test_azar_depende_de_la_sal():
    assert nd.azar("a" * 32, "x", 1) == nd.azar("a" * 32, "x", 1)
    assert nd.azar("a" * 32, "x", 1) != nd.azar("b" * 32, "x", 1)
    assert 0 <= nd.azar("a" * 32, "x") < 1

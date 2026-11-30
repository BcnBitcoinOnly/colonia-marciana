"""Pruebas por propiedad del generador diario (juego real v2, plan técnico §15.3 y §15.10).

Comprueban las propiedades, no que el código corre: holgura de cada día, que todos los encargos
de cada día se pueden cumplir a la vez (con una reasignación construida a mano), coincidencia
fuerte 0 y tope de 1/4 el día 1, fracciones de D2 cada día, rotación del bien de alta demanda,
«esperar no basta» (la partida sin comercio, con sus eventos: nadie cumple ningún día),
determinismo y 2 noches con evento.
"""

import pytest

from menger.dominio.cantidades import CENT
from menger.generador import diario, informe, metricas, nucleo
from menger.generador.modelo import cargar_parametros
from menger.servicios import noche_diaria
from conftest import RAIZ

PD = cargar_parametros(RAIZ / "config" / "generador-diario.toml")
TAMANOS = [3, 4, 5, 6, 10, 15, 20, 30, 40]
SEMILLAS = ["0001", "0002"]
PER = 0


def _p(n, p=PD):
    # Con N = 4 el bien de alta demanda no cabe con tope 16: tres de cuatro lo piden el día 1 y
    # solo pueden tener 1/4; el cuarto se queda casi todo. Hace falta ~20 (medido: 24 siempre).
    return p.con(tope_alta=24) if n == 4 else p


@pytest.fixture(scope="module")
def rapido():
    return PD.con(reinicios=2, pasos=4000)


_cache = {}


def _gen(n, semilla, p):
    clave = (n, semilla, p)
    if clave not in _cache:
        _cache[clave] = diario.generar(n, PER, _p(n, p), semilla, _sal(semilla))
    return _cache[clave]


def _sal(semilla):
    return (semilla * 32)[:32]


CASOS = [(n, s) for n in TAMANOS for s in SEMILLAS]


def _existencias_por_dia(r, sal):
    """Existencias de cada bien al empezar cada día, en la partida sin comercio (con eventos)."""
    t = [[q * CENT for q in fila] for fila in r.dotaciones]
    recibido = [[0] * 6 for _ in t]
    out = [[sum(x[b] for x in t) for b in range(6)]]
    for n_noche in range(1, r.dias):
        noche_diaria.noche(sal, n_noche, t, r.encargos, r.cantidad_inicial, r.perecedero, r.eventos, recibido)
        out.append([sum(x[b] for x in t) for b in range(6)])
    return out


@pytest.mark.parametrize("n,semilla", CASOS)
def test_restricciones_duras(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    assert diario.validar(r, _p(n, rapido), _sal(semilla)) == []


@pytest.mark.parametrize("n,semilla", CASOS)
def test_holgura_de_cada_dia(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    for d in range(r.dias):
        dem = r.demanda(d)
        for b in range(6):
            assert r.cantidad_inicial[b] >= 1.3 * dem[b], (d, b)


@pytest.mark.parametrize("n,semilla", CASOS)
def test_cada_dia_todos_pueden_cumplir_a_la_vez(n, semilla, rapido):
    """Reasignación explícita: con lo que hay en la aldea al empezar cada día (tras reposición,
    deterioro y eventos), se reparte a cada uno su encargo exacto y se comprueba que sobra."""
    r = _gen(n, semilla, rapido)
    for d, exist in enumerate(_existencias_por_dia(r, _sal(semilla))):
        final = [[0] * 6 for _ in range(n)]
        for b in range(6):
            disponible = exist[b]
            for i, o in enumerate(r.encargos[d]):
                final[i][b] = o.get(b, 0) * CENT
                disponible -= final[i][b]
            assert disponible >= 0, (d, b)
            final[0][b] += disponible
        assert all(noche_diaria.cumple(final[i], r.encargos[d][i]) for i in range(n))


@pytest.mark.parametrize("n,semilla", CASOS)
def test_dia1_sin_coincidencia_fuerte_y_tope_de_un_cuarto(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    assert metricas.pares(r.dia1())["fuertes"] == 0
    for i, o in enumerate(r.encargos[0]):
        for b, q in o.items():
            assert r.dotaciones[i][b] <= q // 4, (i, b)


@pytest.mark.parametrize("n,semilla", CASOS)
def test_fracciones_de_d2_cada_dia(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    for d in range(r.dias):
        for b, frac in diario.fracciones(PD, r.perecedero, r.alta).items():
            assert abs(sum(1 for o in r.encargos[d] if b in o) - frac * n) < 1, (d, b)


@pytest.mark.parametrize("n,semilla", CASOS)
def test_rotacion_nadie_pide_el_de_alta_demanda_los_dias_2_a_5(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    for i in range(n):
        assert any(r.alta not in r.encargos[d][i] for d in range(1, r.dias)), i


@pytest.mark.parametrize("n,semilla", CASOS)
def test_esperar_no_basta(n, semilla, rapido):
    """Condición 1 de D29: la partida exacta sin ningún intercambio, con los eventos y
    los desempates de la sal, no cumple ningún día de nadie."""
    r = _gen(n, semilla, rapido)
    sin = noche_diaria.partida_sin_comercio(_sal(semilla), r.dotaciones, r.encargos, r.cantidad_inicial,
                                            r.perecedero, r.eventos)
    assert not any(any(dia) for dia in sin)


@pytest.mark.parametrize("n,semilla", CASOS)
def test_dos_noches_con_evento(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    assert len(r.eventos) == 2 and set(r.eventos) <= {1, 2, 3, 4}
    # D45: ni el perecedero ni el bien de alta demanda entran en los eventos.
    assert all(PER not in e.orden and r.alta not in e.orden and len(e.orden) == 4 for e in r.eventos.values())


def test_determinista(rapido):
    a = diario.generar(6, PER, rapido, "0abc", "f" * 32)
    b = diario.generar(6, PER, rapido, "0abc", "f" * 32)
    assert (a.encargos, a.dotaciones, a.cantidad_inicial, a.eventos) == (b.encargos, b.dotaciones, b.cantidad_inicial, b.eventos)
    c = diario.generar(6, PER, rapido, "0abd", "f" * 32)
    assert (a.encargos, a.dotaciones) != (c.encargos, c.dotaciones)


def test_dotaciones_suman_la_cantidad_inicial(rapido):
    r = _gen(10, "0001", rapido)
    assert [sum(x[b] for x in r.dotaciones) for b in range(6)] == r.cantidad_inicial


def test_hacen_falta_tres(rapido):
    with pytest.raises(nucleo.ErrorGenerador):
        diario.generar(2, PER, rapido, "01", "a" * 32)


def test_n4_con_tope_por_defecto_falla_con_motivo():
    """Con N = 4 y tope 16, el bien de alta demanda no cabe: el error lo dice."""
    p = PD.con(reinicios=1, pasos=200)
    with pytest.raises(nucleo.ErrorGenerador, match="tope"):
        diario.generar(4, PER, p, "00000000", "0" * 32)


def test_informe(aldea, rapido):
    r = _gen(6, "0001", rapido)
    inf = informe.informe_diario(r, _p(6, rapido), _sal("0001"), informe.linea_base_diaria(6, PER, rapido, "0001", 5))
    assert inf["fallos"] == [] and inf["eventos"] == 2
    assert all(v >= PD.margen_espera for v in inf["deficit_espera"].values())
    t = informe.texto_diario(inf, aldea)
    assert "todas cumplidas" in t
    # Las noches con evento son secretas (van en el génesis): el informe no las dice.
    assert "noche" not in t.lower()


# --- Controles: las restricciones no son vacías -----------------------------------------------

def test_sin_la_restriccion_de_esperar_alguien_cumple_sin_comerciar(rapido):
    """Control positivo: con el generador sin la restricción, en alguna de pocas semillas alguien
    cumple algún día sin comerciar (fase 0: pasaba en 7 a 21 de cada 30). Así la prueba de arriba
    no pasa por casualidad."""
    for k in range(20):
        s = f"{k:04x}"
        r = diario.generar(10, PER, rapido, s, _sal(s), comprobar_espera=False)
        sin = noche_diaria.partida_sin_comercio(_sal(s), r.dotaciones, r.encargos, r.cantidad_inicial, PER, r.eventos)
        if any(any(dia) for dia in sin):
            assert diario.validar(r, rapido, _sal(s)), "validar no lo detecta"
            return
    pytest.fail("ninguna semilla cumple sin comerciar: el control no controla nada")


def test_la_cota_sola_no_basta_y_la_simulacion_exacta_lo_para(rapido):
    """Caso hallado (2026-10-11): con N = 10 y la semilla 002e, el reparto que solo pasa la
    cota dejaba que alguien cumpliera un día sin comerciar, por una plaga en el bien de alta
    demanda. Con D45 ese bien ya no entra en los eventos y el caso desaparece: en ~2.400 semillas
    (N = 3, 5, 6, 10, 15, 20 y 30) la cota sola ya no deja cumplir sin comerciar. Aquí se reproduce
    con la regla anterior a D45 y se comprueba que la de ahora lo evita."""
    s = "002e"
    solo_cota = diario.generar(10, PER, rapido, s, _sal(s), comprobar_exacta=False)
    antes = {k: noche_diaria.PlanEvento(v.tipo, tuple(sorted((b for b in range(6) if b != PER),
                                                              key=lambda b: noche_diaria.azar(_sal(s), "eventos", k, b))))
             for k, v in solo_cota.eventos.items()}
    sin = noche_diaria.partida_sin_comercio(_sal(s), solo_cota.dotaciones, solo_cota.encargos,
                                            solo_cota.cantidad_inicial, PER, antes)
    assert any(any(dia) for dia in sin), "el caso ya no muestra el problema: busca otra semilla"
    assert any(solo_cota.alta == e.orden[0] for e in antes.values() if e.tipo == "plaga")
    sin = noche_diaria.partida_sin_comercio(_sal(s), solo_cota.dotaciones, solo_cota.encargos,
                                            solo_cota.cantidad_inicial, PER, solo_cota.eventos)
    assert not any(any(dia) for dia in sin)
    r = diario.generar(10, PER, rapido, s, _sal(s))
    assert diario.validar(r, rapido, _sal(s)) == []


def test_el_generador_sigue_aplicando_la_simulacion_exacta(rapido, monkeypatch):
    """Sin un caso real que la necesite (D45), la simulación exacta sigue siendo la red: si dice
    que alguien cumple sin comerciar, el generador rechaza el reparto. Si se quita, esto da rojo."""
    real = noche_diaria.partida_sin_comercio
    llamadas = []

    def falsa(*a, **k):
        llamadas.append(1)
        out = real(*a, **k)
        if len(llamadas) == 1:
            out[1][0] = True            # la primera vez, «el jugador 0 cumple el día 2 sin comerciar»
        return out

    monkeypatch.setattr(noche_diaria, "partida_sin_comercio", falsa)
    r = diario.generar(10, PER, rapido, "002e", _sal("002e"))
    assert r.stats["rechazos_exactos"] >= 1 and len(llamadas) >= 2


@pytest.mark.lento
@pytest.mark.parametrize("n", [3, 4, 5, 6, 10, 30])
def test_muchas_semillas_con_los_parametros_reales(n):
    """Los parámetros de la partida (8 reinicios, 12.000 pasos), 10 semillas por N."""
    for k in range(10):
        s = f"{k:08x}"
        r = diario.generar(n, PER, _p(n), s, _sal(s))
        assert diario.validar(r, _p(n), _sal(s)) == []

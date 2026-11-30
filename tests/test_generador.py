"""Pruebas por propiedad del generador (plan técnico 5.1)."""

from collections import Counter
from math import floor

import pytest

from menger.dominio import derretido
from menger.dominio.cantidades import CENT
from menger.generador import informe, metricas, nucleo
from menger.generador.modelo import Reparto

M = 4  # D15: 5 días, 4 derretidos
TAMANOS = [5, 6, 10, 15, 20, 25, 30, 40]
SEMILLAS = [f"{k:08x}" for k in range(6)]


def _tope(n):
    # Con N = 4 el bien de alta demanda no cabe con tope 4 (ver informe del hito 1).
    return 6 if n == 4 else 4


@pytest.fixture(scope="module")
def rapido(params):
    return params.con(reinicios=2, pasos=4000)


_cache = {}


def _gen(n, semilla, p):
    clave = (n, semilla, p)
    if clave not in _cache:
        _cache[clave] = nucleo.generar(n, 0, M, p.con(tope_alta=_tope(n)), semilla)
    return _cache[clave]


CASOS = [(n, s) for n in [4] + TAMANOS for s in SEMILLAS]


@pytest.mark.parametrize("n,semilla", CASOS)
def test_restricciones_duras(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    assert metricas.validar(r, rapido.con(tope_alta=_tope(n))) == []


@pytest.mark.parametrize("n,semilla", CASOS)
def test_holgura_por_bien(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    for b in metricas.holguras(r):
        if b["bien"] == r.perecedero:
            assert b["holgura_cierre"] >= 0.3 - 1e-12
        else:
            assert b["holgura"] >= 0.3 - 1e-12


@pytest.mark.parametrize("n,semilla", CASOS)
def test_holgura_del_perecedero_simulando_derretidos_reales(n, semilla, rapido):
    """La cota de metricas se contrasta con el derretido real, tenencia a tenencia."""
    r = _gen(n, semilla, rapido)
    total = sum(derretido.tras_medianoches(d[r.perecedero] * CENT, M) for d in r.dotaciones)
    assert total >= 1.3 * r.demanda[r.perecedero] * CENT


@pytest.mark.parametrize("n,semilla", CASOS)
def test_factibilidad(n, semilla, rapido):
    assert metricas.factible(_gen(n, semilla, rapido))


def test_factibilidad_detecta_escasez():
    r = Reparto(2, 0, 1, M, [{0: 3, 1: 3}, {2: 3, 3: 3}], [[3, 0, 3, 3, 0, 0], [0, 2, 0, 0, 3, 3]], "x")
    assert not metricas.factible(r)  # Hielo: 3 no llega a 3 tras 4 derretidos


@pytest.mark.parametrize("n,semilla", CASOS)
def test_estructura(n, semilla, rapido):
    r = _gen(n, semilla, rapido)
    tam = [len(o) for o in r.objetivos]
    assert set(tam) <= {2, 3} and all(sum(o.values()) == 6 for o in r.objetivos)
    assert abs(sum(tam) / n - 2.5) <= 0.5 / n + 1e-9
    frac = {r.alta: 2 / 3, r.perecedero: 1 / 2}
    en_obj = Counter(g for o in r.objetivos for g in o)
    for g in range(6):
        assert abs(en_obj[g] - frac.get(g, 1 / 3) * n) <= 1 + 1e-9
    for d, o in zip(r.dotaciones, r.objetivos):
        assert 3 <= sum(1 for q in d if q) <= 4
        assert all(d[g] < q for g, q in o.items())
    poseedores = sum(1 for d in r.dotaciones if d[r.alta])
    assert poseedores >= n / 2


@pytest.mark.parametrize("n,semilla", CASOS)
def test_sin_coincidencia_fuerte(n, semilla, rapido):
    assert metricas.pares(_gen(n, semilla, rapido))["fuertes"] == 0


@pytest.mark.parametrize("n", [5, 30])
def test_minimiza_frente_a_linea_base(n, rapido):
    base = informe.linea_base(n, 0, M, rapido, "base", 200)
    mediana = sorted(base)[len(base) // 2]
    for s in SEMILLAS:
        assert metricas.pares(_gen(n, s, rapido))["fraccion_debiles"] < mediana


def test_determinista(rapido):
    a = nucleo.generar(10, 0, M, rapido, "abcd")
    b = nucleo.generar(10, 0, M, rapido, "abcd")
    assert (a.objetivos, a.dotaciones, a.alta) == (b.objetivos, b.dotaciones, b.alta)
    c = nucleo.generar(10, 0, M, rapido, "abce")
    assert (a.objetivos, a.dotaciones) != (c.objetivos, c.dotaciones)


def test_sorteo_del_bien_de_alta_demanda(params):
    """D11: nunca el perecedero; los 5 candidatos salen con frecuencia parecida."""
    cuenta = Counter(nucleo.construir(10, 0, M, params, f"{k:x}")[0].alta for k in range(1000))
    assert 0 not in cuenta and set(cuenta) == {1, 2, 3, 4, 5}
    esperado = 200
    chi2 = sum((c - esperado) ** 2 / esperado for c in cuenta.values())
    assert chi2 < 18.47  # p = 0,001 con 4 grados de libertad


def test_perecedero_en_otra_posicion(rapido):
    r = nucleo.generar(8, 3, M, rapido, "99")
    assert r.perecedero == 3 and r.alta != 3
    assert metricas.validar(r, rapido) == []


def test_n4_con_tope_por_defecto_falla_con_motivo(params):
    fallos = 0
    for k in range(10):
        try:
            nucleo.generar(4, 0, M, params.con(pasos=500, reinicios=1), f"{k:x}")
        except nucleo.ErrorGenerador as e:
            assert "tope_alta" in str(e)
            fallos += 1
    assert fallos > 0


def test_pares_casos_a_mano():
    # i necesita M y le sobra F; j necesita F y le sobra M: débil, y fuerte si cubre cantidades.
    fi, si = [0, 2, 0, 0, 0, 0], [0, 0, 3, 0, 0, 0]
    fj, sj = [0, 0, 3, 0, 0, 0], [0, 2, 0, 0, 0, 0]
    assert metricas.es_debil(fi, si, fj, sj) and metricas.es_fuerte(fi, si, fj, sj)
    sj2 = [0, 1, 0, 0, 0, 0]
    assert metricas.es_debil(fi, si, fj, sj2) and not metricas.es_fuerte(fi, si, fj, sj2)
    si3 = [0, 0, 0, 5, 0, 0]
    assert not metricas.es_debil(fi, si3, fj, sj)


@pytest.mark.lento
@pytest.mark.parametrize("n", [5, 30])
def test_muchas_semillas(n, params):
    for k in range(100):
        r = nucleo.generar(n, 0, M, params.con(reinicios=1, pasos=4000), f"1e70{k:04x}")
        assert metricas.validar(r, params) == []

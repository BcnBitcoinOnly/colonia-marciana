"""Nadie empieza con mucho de su propio encargo (tras el primer día del piloto, 2026-10-05).

Con encargos de 6 unidades y solo «menos de lo pedido» (D14.1), a cada uno le faltaban
3-4 unidades al empezar y el piloto se resolvió en una mañana. config/generador-12.toml
sube los encargos a 12 unidades y limita a 1/4 lo que se tiene de cada bien del encargo.
"""

from fractions import Fraction

import pytest

from menger.generador import metricas, nucleo
from menger.generador.modelo import Parametros, cargar_parametros
from conftest import RAIZ

P12 = cargar_parametros(RAIZ / "config" / "generador-12.toml")


def excesos(r, p):
    """(jugador, bien) que empiezan con más de la fracción permitida de su encargo."""
    return [(i, g) for i, o in enumerate(r.objetivos) for g, q in o.items()
            if r.dotaciones[i][g] > q * p.tenencia_encargo_max]


def test_por_defecto_es_la_regla_de_siempre():
    """Sin el parámetro, la regla de siempre (como mucho q - 1). No depende del tope:
    es la única de este fichero que sigue en verde si se quita el tope (prueba de mutación)."""
    p = Parametros()
    assert p.tenencia_encargo_max is None
    assert [nucleo.tope_encargo(q, p) for q in range(1, 13)] == [q - 1 for q in range(1, 13)]


@pytest.mark.parametrize("n", [4, 5])
@pytest.mark.parametrize("semilla", ["0001", "0007"])
def test_nadie_empieza_con_mas_de_un_cuarto(aldea, n, semilla):
    assert P12.tenencia_encargo_max == Fraction(1, 4) and P12.unidades == 12
    r = nucleo.generar(n, aldea.perecedero, 4, P12, semilla)
    assert metricas.validar(r, P12) == []
    assert excesos(r, P12) == []
    for o, d in zip(r.objetivos, r.dotaciones):
        falta = sum(max(0, q - d[g]) for g, q in o.items())
        assert falta >= 9                                   # al menos 3/4 de 12
    assert metricas.pares(r)["fuertes"] == 0


def test_validar_detecta_el_exceso(aldea):
    r = nucleo.generar(4, aldea.perecedero, 4, P12, "0001")
    i, (g, q) = 0, next(iter(r.objetivos[0].items()))
    r.dotaciones[i][g] = q // 4 + 1
    assert any("más de 1/4" in f for f in metricas.validar(r, P12))

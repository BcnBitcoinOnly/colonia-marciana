from hypothesis import given, strategies as st
import pytest

from menger.dominio import cantidades, derretido
from menger.dominio.cantidades import ErrorCantidad


@pytest.mark.parametrize("txt,dec,esperado", [
    ("2", False, 200), ("2", True, 200), ("1,5", True, 150), ("1.5", True, 150),
    ("1,25", True, 125), ("0,01", True, 1), (" 3 ", False, 300),
])
def test_parsear(txt, dec, esperado):
    assert cantidades.parsear(txt, dec) == esperado


@pytest.mark.parametrize("txt,dec", [
    ("1,5", False), ("0", False), ("0,00", True), ("-1", True), ("1,234", True),
    ("1.000", True), ("abc", True), ("", True), ("²", True), ("1e3", True),
])
def test_parsear_rechaza(txt, dec):
    with pytest.raises(ErrorCantidad):
        cantidades.parsear(txt, dec)


@given(st.integers(min_value=1, max_value=10**7))
def test_formatear_y_parsear_son_inversos(c):
    assert cantidades.parsear(cantidades.formatear(c), True) == c


def test_formatear_con_coma():
    assert cantidades.formatear(150) == "1,50"
    assert cantidades.formatear(200) == "2"
    assert cantidades.formatear(199) == "1,99"


def test_199_no_cumple_2():
    assert cantidades.parsear("1,99", True) < cantidades.parsear("2", False)


@given(st.integers(min_value=0, max_value=10**8))
def test_derretido_conserva_y_redondea_a_la_centesima(t):
    p = derretido.perdida(t)
    assert derretido.derretir(t) + p == t
    assert abs(p * 100 - t * derretido.TASA_PCT) <= 50  # |p - t/10| <= 0,5 centésimas


def test_tasa_es_10():
    assert derretido.TASA_PCT == 10
    assert derretido.derretir(1000) == 900
    assert derretido.derretir(15) == 13   # 1,5 centésimas se redondea a 2
    assert derretido.derretir(4) == 4     # por debajo de 0,05 no se derrite


@given(st.integers(min_value=0, max_value=10**6))
def test_derretir_es_monotono(t):
    assert derretido.derretir(t + 1) >= derretido.derretir(t)


@given(st.integers(min_value=1, max_value=5000), st.integers(min_value=0, max_value=8))
def test_minimo_para_cubrir(objetivo, m):
    x = derretido.minimo_para_cubrir(objetivo, m)
    assert derretido.tras_medianoches(x, m) >= objetivo
    assert x == objetivo or derretido.tras_medianoches(x - 1, m) < objetivo

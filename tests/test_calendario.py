from datetime import datetime, timezone

import pytest

from menger.dominio.calendario import ZONA, medianoches


def test_d15_cinco_dias_cuatro_derretidos():
    assert medianoches(datetime(2026, 11, 2, 10, tzinfo=ZONA), datetime(2026, 11, 6, 22, tzinfo=ZONA)) == 4


def test_cierre_justo_a_medianoche_cuenta():
    assert medianoches(datetime(2026, 11, 2, 10, tzinfo=ZONA), datetime(2026, 11, 3, 0, tzinfo=ZONA)) == 1


def test_cruza_cambio_de_hora():
    # 25 de octubre de 2026: fin del horario de verano en Europe/Madrid.
    assert medianoches(datetime(2026, 10, 23, 10, tzinfo=ZONA), datetime(2026, 10, 27, 22, tzinfo=ZONA)) == 4


def test_fechas_en_utc_se_interpretan_en_madrid():
    # 23:30 UTC del 2 de noviembre ya es 00:30 del 3 en Madrid.
    a = datetime(2026, 11, 2, 9, tzinfo=timezone.utc)
    c = datetime(2026, 11, 2, 23, 30, tzinfo=timezone.utc)
    assert medianoches(a, c) == 1


def test_sin_zona_falla():
    with pytest.raises(ValueError):
        medianoches(datetime(2026, 11, 2, 10), datetime(2026, 11, 6, 22))

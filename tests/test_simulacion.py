"""Partida completa simulada: generador real, 5 jugadores, 5 días, Telegram falso (plan 5.6)."""

import pytest

from menger.simulacion import simular


@pytest.fixture(scope="module")
def sim(tmp_path_factory):
    return simular(tmp_path_factory.mktemp("sim") / "partida", n=5, esc_id="aldea", semilla="5eed")


def test_cadena_publicada_coincide_con_la_recalculada(sim):
    assert sim["coincide"]
    assert sorted(sim["hashes"]) == [1, 2, 3, 4, 5]


def test_registro_solo_operaciones_hashes_y_resumenes(sim):
    permitidos = ("Arranca la partida", "Operación", "Hash del día", "Resumen del día", "Partida cerrada",
                  "Clasificación tras el día", "Noche ", "Papeletas del sorteo", "Nadie ha cumplido")
    assert all(t.startswith(permitidos) for t in sim["registro"])
    assert sum(t.startswith("Resumen del día") for t in sim["registro"]) == 5
    assert sum(t.startswith("Noche ") for t in sim["registro"]) == 2          # D31: 2 eventos


def test_saldo_es_suma_de_eventos_y_no_negativo(sim):
    j = sim["juego"]
    for r in j.conn.execute("SELECT tg_id, bien, cantidad_c FROM saldos"):
        assert r["cantidad_c"] >= 0
    # Conservación: entra lo que llega de fuera (dotación, reposición, cosecha) y sale lo que se va
    # (deterioro, entrega, plaga). Intercambios y transferencias solo mueven.
    neto = j.conn.execute("SELECT SUM(CASE WHEN de IS NULL THEN cantidad_c WHEN a IS NULL THEN -cantidad_c ELSE 0 END)"
                          " FROM eventos").fetchone()[0]
    assert j.conn.execute("SELECT SUM(cantidad_c) FROM saldos").fetchone()[0] == neto


def test_metrica_tiene_forma(sim):
    assert sim["metrica"]
    for f in sim["metrica"]:
        assert f["serie"] in ("intercambio", "transferencia", "reposicion")
        if f["serie"] == "reposicion":
            assert f["uso"] == 0                      # D29: nunca un bien del encargo de mañana
        assert abs(f["uso"] + f["recolocar"] - f["unidades_recibidas"]) < 1e-9
        assert 0 <= f["fraccion_recolocar"] <= 1


def test_determinista(tmp_path):
    a = simular(tmp_path / "a", semilla="5eed")
    b = simular(tmp_path / "b", semilla="5eed")
    assert a["cadena_recalculada"] != {} and a["metrica"] == b["metrica"]
    assert a["clasificacion"] == b["clasificacion"] and a["genesis"] == b["genesis"]

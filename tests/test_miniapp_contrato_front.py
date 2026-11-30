"""El volcado del API que usan los tests del front (miniapp-web/tests/estado-api-v2.json) sigue al día
con la vista. Si cambia la forma de GET /api/estado, esta prueba falla: hay que regenerar el fichero
(python tests/volcar_estado_api.py) y, con él, los tests de node dirán si el mock del front se ha
quedado atrás."""

import json

from volcar_estado_api import DESTINO, volcados


def caminos(o, pre=""):
    """Las claves, no los valores: «.partida.dia», «.encargo.bienes[].bien»…"""
    if isinstance(o, list):
        return [c for x in o for c in caminos(x, pre + "[]")] if o else [pre + "[]"]
    if isinstance(o, dict):
        return [c for k, v in o.items() for c in [pre + "." + k, *caminos(v, pre + "." + k)]] if o else [pre]
    return []


def test_el_volcado_del_front_sigue_al_dia_con_la_vista(tmp_path):
    guardado = json.loads(DESTINO.read_text(encoding="utf-8"))
    actual = volcados(tmp_path)
    for estado in ("en_juego", "cerrada"):
        assert sorted(set(caminos(actual[estado]))) == sorted(set(caminos(guardado[estado]))), (
            f"{estado}: GET /api/estado ha cambiado de forma; regenera {DESTINO.name} con "
            "python tests/volcar_estado_api.py y ajusta el mock del front")


def test_el_volcado_cubre_lo_nuevo_de_v2():
    guardado = json.loads(DESTINO.read_text(encoding="utf-8"))
    e, c = guardado["en_juego"], guardado["cerrada"]
    assert e["version"] == 2 and "ingreso_diario" not in e["partida"]
    assert set(e["encargo"]) == {"dia", "entrega", "bienes"} and c["encargo"] is None
    assert e["mis_dias"]["dias"] and e["clasificacion"]["grupos"] and e["eventos"] and e["sorteo"]
    assert e["ofertas"] and e["mis_ofertas_cerradas"] and e["registro"]
    assert set(c["cierre"]) == {"dias_cumplidos", "papeletas"}

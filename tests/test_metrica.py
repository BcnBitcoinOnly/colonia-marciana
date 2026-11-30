"""Métrica D7 sobre casos construidos a mano (plan técnico 5.5)."""

from menger.almacen import export
from menger.metrica import autopsia


def ev(i, dia, tipo, de, a, bien, c, op=None):
    return (i, "2026-11-02T10:00:00Z", dia, tipo, op or i, de, a, bien, c, None, None)


def fila(filas, serie, dia, bien):
    return next(f for f in filas if (f["serie"], f["dia"], f["bien"]) == (serie, dia, bien))


def test_ejemplo_d7():
    """Necesita 2 Fibras, tiene 1 y recibe 4: 1 para uso y 3 para recolocar."""
    eventos = [ev(1, 0, "DOTACION", None, 1, "F", 100), ev(2, 0, "DOTACION", None, 2, "F", 400),
               ev(3, 0, "DOTACION", None, 1, "M", 100),
               ev(4, 1, "INTERCAMBIO", 2, 1, "F", 400, op=9), ev(5, 1, "INTERCAMBIO", 1, 2, "M", 100, op=9)]
    f = fila(autopsia.calcular(eventos, [(1, "F", 200)]), "intercambio", 1, "F")
    assert (f["unidades_recibidas"], f["uso"], f["recolocar"]) == (4, 1, 3)
    assert f["fraccion_recolocar"] == 0.75


def test_bien_fuera_del_objetivo_y_objetivo_ya_cubierto():
    eventos = [ev(1, 0, "DOTACION", None, 2, "M", 300), ev(2, 0, "DOTACION", None, 2, "R", 300),
               ev(3, 1, "TRANSFERENCIA", 2, 1, "M", 100),
               ev(4, 1, "INTERCAMBIO", 2, 1, "R", 200, op=7), ev(5, 1, "INTERCAMBIO", 2, 1, "R", 100, op=8)]
    filas = autopsia.calcular(eventos, [(1, "R", 200)])
    r = fila(filas, "intercambio", 1, "R")
    assert (r["uso"], r["recolocar"]) == (2, 1)          # la tercera unidad ya sobra
    m = fila(filas, "transferencia", 1, "M")
    assert (m["uso"], m["recolocar"]) == (0, 1)          # M no está en su objetivo
    assert not any(f["serie"] == "intercambio" and f["bien"] == "M" for f in filas)


def test_perecedero_con_decimales_y_derretido():
    eventos = [ev(1, 0, "DOTACION", None, 1, "H", 200), ev(2, 0, "DOTACION", None, 2, "H", 500),
               ev(3, 1, "DERRETIDO", 1, None, "H", 20),              # 1 pasa a 1,80
               ev(4, 2, "TRANSFERENCIA", 2, 1, "H", 50)]             # recibe 0,50 y le faltaban 0,20
    f = fila(autopsia.calcular(eventos, [(1, "H", 200)]), "transferencia", 2, "H")
    assert (f["unidades_recibidas"], f["uso"], f["recolocar"]) == (0.5, 0.2, 0.3)


def test_series_separadas_y_por_dia():
    eventos = [ev(1, 0, "DOTACION", None, 2, "E", 500),
               ev(2, 1, "TRANSFERENCIA", 2, 1, "E", 100), ev(3, 2, "TRANSFERENCIA", 2, 1, "E", 100)]
    filas = autopsia.calcular(eventos, [(1, "E", 100)])
    assert {(f["serie"], f["dia"]) for f in filas} == {("transferencia", 1), ("transferencia", 2)}
    assert fila(filas, "transferencia", 1, "E")["fraccion_recolocar"] == 0
    assert fila(filas, "transferencia", 2, "E")["fraccion_recolocar"] == 1


def test_csv():
    t = autopsia.a_csv([{"serie": "intercambio", "dia": 1, "bien": "F", "unidades_recibidas": 4.0,
                         "uso": 1.0, "recolocar": 3.0, "fraccion_recolocar": 0.75}])
    assert t == ("serie,dia,bien,unidades_recibidas,uso,recolocar,fraccion_recolocar\n"
                 "intercambio,1,F,4.0,1.0,3.0,0.7500\n")


# --- movidas de test_juego_v2 (la copia limpia publica sin la métrica) ------------------------------

def test_autopsia_lee_un_export_v1():
    """La autopsia también lee el v1: el encargo único vale para todos los días."""
    eventos = (b"id,ts,dia,tipo,operacion_id,de,a,bien,cantidad_c,oferta_id,motivo\n"
               b"1,2026-10-05T08:00:00Z,0,DOTACION,0,,1,H,500,,\n"
               b"2,2026-10-05T08:00:00Z,0,DOTACION,0,,2,M,300,,\n"
               b"3,2026-10-05T10:00:00Z,1,TRANSFERENCIA,1,1,2,H,100,,\n"
               b"4,2026-10-05T22:00:00Z,1,INGRESO,2,,1,M,100,,ingreso\n")
    objetivos = b"num,bien,cantidad_c\n1,M,200\n2,H,200\n"
    filas = autopsia.calcular(export.leer_csv(eventos), export.leer_csv(objetivos))
    assert filas == [{"serie": "transferencia", "dia": 1, "bien": "H", "unidades_recibidas": 1.0, "uso": 1.0,
                      "recolocar": 0.0, "fraccion_recolocar": 0.0}]


def test_autopsia_mide_contra_el_encargo_del_dia():
    ev = [(1, "t", 1, "INTERCAMBIO", 1, 2, 1, "M", 200), (2, "t", 1, "INTERCAMBIO", 1, 1, 2, "H", 100),
          (3, "t", 1, "ENTREGA", 2, 1, None, "M", 200),
          (4, "t", 2, "INTERCAMBIO", 3, 2, 1, "M", 200), (5, "t", 2, "INTERCAMBIO", 3, 1, 2, "E", 100),
          (6, "t", 2, "REPOSICION", 4, None, 1, "P", 100)]
    enc = [(1, 1, "M", 200), (1, 2, "R", 200), (1, 3, "P", 100)]
    f = {(x["serie"], x["dia"], x["bien"]): (x["uso"], x["recolocar"]) for x in autopsia.calcular(ev, enc)}
    assert f[("intercambio", 1, "M")] == (2.0, 0.0)        # el día 1 pedía M
    assert f[("intercambio", 2, "M")] == (0.0, 2.0)        # el día 2 ya no: recolocar
    assert f[("reposicion", 2, "P")] == (1.0, 0.0)         # frente al encargo del día siguiente

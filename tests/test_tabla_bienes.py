"""Tabla por bien (herramientas/tabla_bienes.py): cuenta lo que circula y la reentrega sin necesitarlo."""

import runpy
import sqlite3

from menger.almacen import db
from conftest import RAIZ

T = runpy.run_path(str(RAIZ / "herramientas" / "tabla_bienes.py"))


def _partida(ruta):
    db.conectar(ruta).close()
    c = sqlite3.connect(ruta)
    c.executescript("PRAGMA foreign_keys = OFF;"
                    "INSERT INTO encargos(tg_id, dia, bien, cantidad_c) VALUES (1, 1, 'F', 300), (2, 1, 'R', 300),"
                    " (3, 1, 'P', 300), (1, 2, 'R', 300);")
    for t in (1, 2, 3):   # dotaciones: el saldo no puede quedar negativo
        for b in "FHPR":
            c.execute("INSERT INTO eventos(ts, dia, tipo, operacion_id, de, a, bien, cantidad_c) "
                      "VALUES ('2026-11-02T09:00:00Z', 1, 'DOTACION', 0, NULL, ?, ?, 500)", (t, b))
    ev = [  # dia, op, de, a, bien
        (1, 1, 1, 2, "P"), (1, 1, 2, 1, "F"),    # 1 da P y recibe F, que necesita; 2 recibe P sin necesitarlo
        (1, 2, 2, 3, "P"), (1, 2, 3, 2, "R"),    # 2 reentrega el P a 3, que sí lo necesita
        (2, 3, 3, 1, "H"), (2, 3, 1, 3, "R"),
    ]
    for i, (dia, op, de, a, b) in enumerate(ev, start=1):
        c.execute("INSERT INTO eventos(ts, dia, tipo, operacion_id, de, a, bien, cantidad_c) "
                  "VALUES (?, ?, 'INTERCAMBIO', ?, ?, ?, ?, 100)", (f"2026-11-0{dia + 1}T10:00:0{i}Z", dia, op, de, a, b))
    c.commit()
    return c


def test_cuenta_sin_necesitarlo_y_reentregas(tmp_path):
    c = _partida(str(tmp_path / "p.sqlite"))
    d1 = T["tabla"](c, [1])
    assert d1["P"][:5] == [2, 1.0 * 2, 2, 1, 1]   # 2 veces, 2 u, 2 receptores, 1 sin necesitarlo, 1 reentrega
    assert d1["F"][3] == 0 and d1["R"][3] == 0
    d2 = T["tabla"](c, [2])
    assert d2["H"][3] == 1                          # el día 2 el 1 recibe H y su encargo pide R
    assert d2["R"][3] == 1                          # y el 3, sin encargo ese día, recibe R
    assert T["tabla"](c, [1, 2])["P"][0] == 2


def test_markdown_y_fichero(tmp_path):
    ruta = str(tmp_path / "p.sqlite")
    _partida(ruta).close()
    salida = tmp_path / "t" / "dia-2.md"
    assert T["main"]([ruta, "-o", str(salida)]) == 0
    texto = salida.read_text()
    assert "### Día 1" in texto and "### Día 2" in texto and "Acumulado días 1-2" in texto
    assert "| P | 2 |" in texto

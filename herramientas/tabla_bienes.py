"""Tabla por bien de una partida: cuánto circula cada uno y cuánto se acepta para recolocarlo.

    .venv/bin/python herramientas/tabla_bienes.py data/real/partida.sqlite [--hasta-dia N] \
        -o data/real/tablas/dia-1.md

Solo lectura. Por día y acumulado:
- intercambios y unidades que reciben los jugadores de cada bien;
- receptores distintos;
- «sin necesitarlo»: lo recibe alguien cuyo encargo de ese día no lo pide;
- «reentregado»: alguien lo da después de haberlo recibido sin necesitarlo (cambio indirecto);
- veces que se pide y que se ofrece en las ofertas creadas ese día.
No lleva nombres de jugadores. Es material del organizador: no se publica durante la partida.
"""

import argparse
import collections
import sqlite3
import sys
from pathlib import Path

COLUMNAS = ("Intercambios", "Unidades", "Receptores", "Sin necesitarlo", "Reentregado", "Pedido", "Ofrecido")


def tabla(conn: sqlite3.Connection, dias: list[int]) -> dict[str, list[int]]:
    bienes = [b for (b,) in conn.execute(
        "SELECT DISTINCT bien FROM eventos UNION SELECT DISTINCT da_bien FROM ofertas "
        "UNION SELECT DISTINCT pide_bien FROM ofertas ORDER BY 1")]
    marcas = ",".join("?" * len(dias))
    encargos = {(d, t, b) for d, t, b in conn.execute(
        f"SELECT dia, tg_id, bien FROM encargos WHERE dia IN ({marcas})", dias)}
    eventos = conn.execute(
        f"SELECT dia, de, a, bien, cantidad_c FROM eventos WHERE tipo = 'INTERCAMBIO' AND dia IN ({marcas}) "
        "ORDER BY id", dias).fetchall()
    veces, unidades, sin, reent = (collections.Counter() for _ in range(4))
    receptores = collections.defaultdict(set)
    sobrantes = set()   # (jugador, bien) recibido sin necesitarlo
    for dia, de, a, b, q in eventos:
        if (de, b) in sobrantes:
            reent[b] += 1
        veces[b] += 1
        unidades[b] += q / 100
        receptores[b].add(a)
        if (dia, a, b) not in encargos:
            sin[b] += 1
            sobrantes.add((a, b))
    ofertas = conn.execute(f"SELECT da_bien, pide_bien, ts_creada FROM ofertas").fetchall()
    dia_de = _dia_de_ts(conn)
    pide = collections.Counter(p for d, p, ts in ofertas if dia_de(ts) in dias)
    da = collections.Counter(d for d, p, ts in ofertas if dia_de(ts) in dias)
    return {b: [veces[b], round(unidades[b], 2), len(receptores[b]), sin[b], reent[b], pide[b], da[b]]
            for b in bienes}


def _dia_de_ts(conn):
    """El día de un instante, por los eventos: el de la operación más cercana anterior."""
    marcas = conn.execute("SELECT ts, dia FROM eventos WHERE dia IS NOT NULL ORDER BY ts").fetchall()

    def dia(ts):
        d = 1
        for t, n in marcas:
            if t > ts:
                break
            d = n
        return d
    return dia


def markdown(titulo: str, filas: dict[str, list[int]]) -> str:
    out = [f"### {titulo}", "", "| Bien | " + " | ".join(COLUMNAS) + " |", "|---" * (len(COLUMNAS) + 1) + "|"]
    for b, v in sorted(filas.items(), key=lambda kv: -kv[1][0]):
        out.append(f"| {b} | " + " | ".join(str(x) for x in v) + " |")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tabla_bienes")
    ap.add_argument("sqlite")
    ap.add_argument("--hasta-dia", type=int, help="último día incluido (por defecto, el último con eventos)")
    ap.add_argument("-o", "--salida", help="fichero Markdown; sin él, a la salida estándar")
    a = ap.parse_args(argv)
    conn = sqlite3.connect(f"file:{a.sqlite}?mode=ro", uri=True)
    ultimo = a.hasta_dia or conn.execute("SELECT MAX(dia) FROM eventos").fetchone()[0] or 1
    ts = conn.execute("SELECT MAX(ts) FROM eventos").fetchone()[0]
    partes = [f"# Tabla por bien (hasta el día {ultimo}; último evento {ts})", ""]
    partes += [markdown(f"Día {d}", tabla(conn, [d])) for d in range(1, ultimo + 1)]
    if ultimo > 1:
        partes.append(markdown(f"Acumulado días 1-{ultimo}", tabla(conn, list(range(1, ultimo + 1)))))
    texto = "\n".join(partes)
    if a.salida:
        Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
        Path(a.salida).write_text(texto, encoding="utf-8")
        print(f"tabla en {a.salida}")
    else:
        sys.stdout.write(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())

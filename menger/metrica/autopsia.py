"""Métrica de la autopsia (D7), fuera de línea, sobre el export de eventos.

Para cada unidad recibida en un INTERCAMBIO:
    falta = max(0, encargo(bien) - tenencia_antes_de_recibir(bien))
    uso = min(cantidad, falta); recolocar = cantidad - uso
La misma cuenta, en una serie aparte, para TRANSFERENCIA. Todo en centésimas.

Juego v2 (D28, plan técnico 15.8): el encargo es el del día en que se recibe. La tenencia baja
con ENTREGA y sube con REPOSICION y EVENTO, como cualquier otro evento del libro. Lo que se
recibe para un día futuro cuenta como «recolocar»: el jugador aún no conoce ese encargo, así
que es demanda por previsión. Serie aparte, «reposicion»: lo repuesto cada noche frente al
encargo del día siguiente (la regla de D29 lo deja siempre en uso = 0), para enseñar la
equidad en la charla. Los exports v1 (objetivos.csv, encargo único) se siguen leyendo.

Salida en formato largo, lista para graficar:
    serie,dia,bien,unidades_recibidas,uso,recolocar,fraccion_recolocar
"""

import csv
import io
import sys
from collections import defaultdict
from pathlib import Path

from ..almacen.export import leer_csv

SERIES = {"INTERCAMBIO": "intercambio", "TRANSFERENCIA": "transferencia", "REPOSICION": "reposicion"}
COLUMNAS = ("serie", "dia", "bien", "unidades_recibidas", "uso", "recolocar", "fraccion_recolocar")


def calcular(eventos: list[tuple], encargos: list[tuple]) -> list[dict]:
    """eventos: filas del export (id, ts, dia, tipo, op, de, a, bien, cantidad_c, ...), por id.
    encargos: filas (num, dia, bien, cantidad_c) del v2, o (num, bien, cantidad_c) del v1."""
    if encargos and len(encargos[0]) == 3:      # v1: el mismo encargo todos los días
        unico = {(num, bien): c for num, bien, c in encargos}
        encargo = lambda num, dia, bien: unico.get((num, bien), 0)
    else:
        por_dia = {(num, dia, bien): c for num, dia, bien, c in encargos}
        encargo = lambda num, dia, bien: por_dia.get((num, dia, bien), 0)
    tenencia: dict[tuple[int, str], int] = defaultdict(int)
    agregado: dict[tuple[str, int, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    for ev in sorted(eventos, key=lambda e: e[0]):
        _, _, dia, tipo, _, de, a, bien, c = ev[:9]
        if a is not None and tipo in SERIES:
            # La reposición de la noche d se mide frente al encargo del día d + 1.
            dia_enc = dia + 1 if tipo == "REPOSICION" else dia
            falta = max(0, encargo(a, dia_enc, bien) - tenencia[(a, bien)])
            uso = min(c, falta)
            fila = agregado[(SERIES[tipo], dia, bien)]
            fila[0] += c
            fila[1] += uso
            fila[2] += c - uso
        if de is not None:
            tenencia[(de, bien)] -= c
        if a is not None:
            tenencia[(a, bien)] += c
    return [
        {"serie": s, "dia": d, "bien": b, "unidades_recibidas": v[0] / 100, "uso": v[1] / 100,
         "recolocar": v[2] / 100, "fraccion_recolocar": v[2] / v[0] if v[0] else 0.0}
        for (s, d, b), v in sorted(agregado.items())]


def a_csv(filas: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS, lineterminator="\n")
    w.writeheader()
    for f in filas:
        w.writerow({**f, "fraccion_recolocar": f"{f['fraccion_recolocar']:.4f}"})
    return buf.getvalue()


def desde_export(directorio: str | Path) -> list[dict]:
    d = Path(directorio)
    encargos = d / "encargos.csv" if (d / "encargos.csv").exists() else d / "objetivos.csv"
    return calcular(leer_csv((d / "eventos.csv").read_bytes()), leer_csv(encargos.read_bytes()))


if __name__ == "__main__":
    sys.stdout.write(a_csv(desde_export(sys.argv[1])))

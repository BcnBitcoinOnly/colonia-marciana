"""Sorteo del premio (D34), para la charla. Cualquiera puede repetirlo con los mismos datos.

    .venv/bin/python herramientas/sorteo.py --export data/real/export --sal <sal> --bloque <hash>

--sal es la sal de la partida (se revela en la charla) y --bloque, el hash del bloque de
Bitcoin de la altura publicada en el Registro con el génesis (genesis.csv, bloque_sorteo).
Lee papeletas.csv y, si está, jugadores.csv para poner nombre al ganador.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from menger.almacen.export import leer_csv  # noqa: E402
from menger.servicios.sorteo import ErrorSorteo, ganador  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sorteo")
    ap.add_argument("--export", required=True, help="directorio del export de la partida")
    ap.add_argument("--sal", required=True)
    ap.add_argument("--bloque", required=True, help="hash del bloque de la altura comprometida")
    a = ap.parse_args(argv)
    d = Path(a.export)
    try:
        g = ganador(a.sal, a.bloque, (d / "papeletas.csv").read_bytes())
    except (ErrorSorteo, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if g is None:
        print("Nadie ha cumplido ningún día: no hay sorteo.")
        return 0
    nombres = {}
    if (d / "jugadores.csv").exists():
        nombres = {r[0]: r[1] for r in leer_csv((d / "jugadores.csv").read_bytes())}
    print(f"SHA-256(sal || bloque || papeletas.csv) = {g['sha256']}")
    print(f"índice {g['indice']} de {g['total']} papeletas")
    print(f"Gana el jugador {g['num']}" + (f": @{nombres[g['num']]}" if g["num"] in nombres else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

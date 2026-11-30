"""python -m menger.generador --n 30 --escenario escenarios/marte.toml --arranque ... --cierre ...

Sin --salida solo imprime el informe (métricas agregadas). Con --salida escribe
el reparto completo, que es secreto: el directorio tiene que estar en data/.
"""

import argparse
import csv
import json
import secrets
import sys
from datetime import datetime
from pathlib import Path

from ..dominio import calendario, escenario
from . import informe, nucleo
from .modelo import CONFIG_DEFECTO, cargar_parametros

RAIZ = Path(__file__).resolve().parents[2]


def _fecha(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=calendario.ZONA)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="menger.generador")
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--escenario", default=str(RAIZ / "escenarios" / "marte.toml"))
    ap.add_argument("--config", default=str(CONFIG_DEFECTO))
    ap.add_argument("--arranque", help="ISO 8601; sin zona se entiende Europe/Madrid")
    ap.add_argument("--cierre")
    ap.add_argument("--medianoches", type=int, help="en lugar de --arranque/--cierre")
    ap.add_argument("--semilla", help="hex; por defecto, aleatoria")
    ap.add_argument("--linea-base", type=int, default=200)
    ap.add_argument("--tope-alta", type=int, help="sustituye a tope_alta de la configuración")
    ap.add_argument("--salida", help="directorio bajo data/ para el reparto (secreto)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    esc = escenario.cargar(a.escenario)
    p = cargar_parametros(a.config)
    if a.tope_alta:
        p = p.con(tope_alta=a.tope_alta)
    if a.medianoches is not None:
        m = a.medianoches
    elif a.arranque and a.cierre:
        m = calendario.medianoches(_fecha(a.arranque), _fecha(a.cierre))
    else:
        ap.error("hace falta --medianoches o --arranque y --cierre")
    semilla = a.semilla or secrets.token_hex(16)

    try:
        r = nucleo.generar(a.n, esc.perecedero, m, p, semilla)
    except nucleo.ErrorGenerador as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    base = informe.linea_base(a.n, esc.perecedero, m, p, semilla, a.linea_base)
    inf = informe.informe(r, p, base)
    print(json.dumps(inf, ensure_ascii=False, indent=2) if a.json else informe.texto(inf, esc))

    if a.salida:
        out = Path(a.salida).resolve()
        if (RAIZ / "data") not in out.parents and out != RAIZ / "data":
            print("error: --salida tiene que estar dentro de data/ (ignorado por git)", file=sys.stderr)
            return 1
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "reparto.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["jugador", "tipo", "bien", "unidades"])
            for i in range(r.n):
                for g, q in enumerate(r.dotaciones[i]):
                    if q:
                        w.writerow([i + 1, "dotacion", esc.bienes[g].inicial, q])
                for g, q in sorted(r.objetivos[i].items()):
                    w.writerow([i + 1, "objetivo", esc.bienes[g].inicial, q])
        (out / "informe.json").write_text(json.dumps(inf | {"semilla": semilla}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

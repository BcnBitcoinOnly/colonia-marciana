"""Vuelca GET /api/estado (contrato v2.0) de una partida de prueba, en juego y cerrada.

Sirve para que el mock del front (miniapp-web/demo/mock.js) no se separe del API real: el
volcado va a miniapp-web/tests/estado-api-v2.json, y los tests de node comparan su forma (las
claves, no los valores) con la del mock. test_miniapp_contrato_front comprueba que el fichero
sigue al día con la vista.

    python tests/volcar_estado_api.py      # desde la raíz del repo: regenera el JSON
"""

import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "tests")]

from apoyo import ADMIN, DOTACIONES, Reloj, config, fijar_reparto, inscribir  # noqa: E402
from menger.miniapp import vista  # noqa: E402
from menger.servicios.juego import Juego  # noqa: E402
from menger.servicios.noche_diaria import PlanEvento  # noqa: E402

DESTINO = RAIZ / "miniapp-web" / "tests" / "estado-api-v2.json"

# Un encargo distinto cada día para el jugador 1 (marte: 0 H, 1 M, 2 F, 3 R, 4 E, 5 P).
POR_DIA = [[{1: 2, 2: 2}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{3: 2, 5: 2}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{4: 1, 5: 1}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{1: 1, 3: 1}, {0: 3, 2: 3}, {3: 4, 4: 2}],
           [{2: 1, 4: 1}, {0: 3, 2: 3}, {3: 4, 4: 2}]]


def _completar(j, tg):
    for b, c in j.encargo_de(tg).items():
        falta = c - j.saldo(tg, b)
        if falta > 0:
            j._evento("AJUSTE", j._nueva_operacion(), None, tg, b, falta, j.dia_de_encargo(), motivo="prueba")


def _medianoche(j, reloj, dia, completan=()):
    for tg in completan:
        _completar(j, tg)
    reloj.a(dia + 1, 0, 1)
    j.tick()


def volcados(tmp: Path) -> dict:
    reloj = Reloj()
    j = Juego.abrir(tmp / "p.sqlite", config(tmp, altura_bloque_arranque=870_000, bounty="30.000",
                                             ofertas_abiertas_max=3), reloj)
    inscribir(j, 3)
    fijar_reparto(j, POR_DIA, DOTACIONES, eventos={1: PlanEvento("cosecha", (2, 3, 4))})
    j.arrancar(ADMIN)
    jug = lambda t: j.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (t,)).fetchone()
    _medianoche(j, reloj, 1, (1, 2))
    _medianoche(j, reloj, 2, (1,))
    reloj.a(3, 11)
    nombre = {b.inicial: b.nombre.lower() for b in j.esc.bienes}
    tiene = lambda t: [b for b, c in j.saldos(t).items() if c >= 100]
    t1, t2 = tiene(1), tiene(2)
    da2 = next(b for b in t2 if b not in t1) if any(b not in t1 for b in t2) else t2[0]
    pide2 = next(b for b in t1 if b != da2)
    j.ofrecer(2, f"1 {nombre[da2]} por 1 {nombre[pide2]}")                  # la acepta el jugador 1
    otro = next(b for b in t1 if b != pide2)
    j.ofrecer(1, f"1 {nombre[otro]} por 1 {nombre[da2]} @jug3")            # dirigida, sigue abierta
    j.ofrecer(1, f"1 {nombre[otro]} por 1 {nombre[pide2]}")                # la retira
    abiertas = [r["id"] for r in j.conn.execute("SELECT id FROM ofertas WHERE estado = 'abierta' ORDER BY id")]
    j.aceptar(1, abiertas[0])
    j.retirar_oferta(1, abiertas[2])
    j.dar(1, f"@jug2 1 {nombre[otro]}")
    en_juego = vista.estado(j, jug(1))
    for dia in (3, 4):
        _medianoche(j, reloj, dia, (1,))
    reloj.a(5, 23)
    j.tick()
    cerrada = vista.estado(j, jug(1))
    return {"en_juego": en_juego, "cerrada": cerrada}


def main():
    with tempfile.TemporaryDirectory() as d:
        v = volcados(Path(d))
    DESTINO.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(DESTINO)


if __name__ == "__main__":
    main()

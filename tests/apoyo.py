"""Apoyo para las pruebas de partida: reloj falso y reparto fijado a mano."""

import json
from datetime import datetime, timedelta

from menger.dominio import escenario
from menger.dominio.calendario import ZONA
from menger.servicios.juego import ConfigPartida, Juego
from conftest import RAIZ

ADMIN = 999
ARRANQUE = datetime(2026, 11, 2, 10, 0, tzinfo=ZONA)
CIERRE = datetime(2026, 11, 6, 22, 0, tzinfo=ZONA)


class Reloj:
    def __init__(self, t=ARRANQUE):
        self.t = t

    def __call__(self):
        return self.t

    def a(self, dia: int, hora: int = 12, minuto: int = 0):
        """Día de juego (1..5) a una hora local de Madrid."""
        self.t = (ARRANQUE + timedelta(days=dia - 1)).replace(hour=hora, minute=minuto)
        return self.t


def config(tmp_path, modo="piloto", esc="marte", **kw):
    return ConfigPartida(escenario=escenario.cargar(RAIZ / "escenarios" / f"{esc}.toml"), modo=modo,
                         arranque=ARRANQUE, cierre=CIERRE, admins=(ADMIN,), dir_datos=tmp_path / "data", **kw)


def inscribir(juego, n):
    codigos = juego.crear_codigos(n)
    for i, c in enumerate(codigos, start=1):
        juego.inscribir(i, f"jug{i}", f"Jugador {i}", c)


def fijar_reparto(juego, encargos, dotaciones, cantidad_inicial=None, eventos=None):
    """Salta el generador. encargos: uno por jugador (el mismo los 5 días) o una lista por día;
    en unidades, por índice de bien del escenario. Sin cantidad_inicial, la suma de las
    dotaciones (nada que reponer hasta que algo se consuma). Sin eventos, ninguno."""
    por_dia = encargos if isinstance(encargos[0], list) else [encargos] * 5
    inicial = cantidad_inicial or [sum(x[b] for x in dotaciones) for b in range(6)]
    reparto = {"encargos": [[{str(g): q for g, q in o.items()} for o in dia] for dia in por_dia],
               "dotaciones": dotaciones, "cantidad_inicial": inicial,
               "eventos": {str(k): {"tipo": v.tipo, "orden": list(v.orden)} for k, v in (eventos or {}).items()}}
    juego.conn.execute("UPDATE partida SET estado = 'generada', reparto_json = ?, sal = ?",
                       (json.dumps(reparto), "00" * 16))


# Marte: 0 Hielo, 1 Musgo, 2 Fibra, 3 Regolito, 4 Esporas, 5 Poliuretano
OBJETIVOS = [{1: 2, 2: 2, 3: 2}, {0: 3, 2: 3}, {2: 4, 4: 2}]
DOTACIONES = [[5, 0, 1, 0, 3, 1], [0, 3, 0, 4, 0, 2], [2, 2, 1, 3, 0, 0]]


def partida(tmp_path, reloj=None, **kw):
    reloj = reloj or Reloj()
    j = Juego.abrir(tmp_path / "partida.sqlite", config(tmp_path, **kw), reloj)
    inscribir(j, 3)
    fijar_reparto(j, OBJETIVOS, DOTACIONES)
    j.arrancar(ADMIN)
    return j, reloj

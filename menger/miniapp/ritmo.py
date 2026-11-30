"""Límite de peticiones por jugador (contrato v1.1: 60 por minuto, si no 429)."""

import time
from collections import defaultdict, deque


class Ritmo:
    def __init__(self, maximo: int = 60, ventana: float = 60.0, reloj=time.monotonic):
        self.maximo, self.ventana, self.reloj = maximo, ventana, reloj
        self._marcas: dict[int, deque] = defaultdict(deque)

    def permitir(self, tg_id: int) -> bool:
        ahora = self.reloj()
        q = self._marcas[tg_id]
        while q and ahora - q[0] >= self.ventana:
            q.popleft()
        if len(q) >= self.maximo:
            return False
        q.append(ahora)
        return True

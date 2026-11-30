"""Prueba con estado (hypothesis): secuencias aleatorias de operaciones contra un
modelo independiente en memoria. Saldo = suma de eventos; nunca negativo."""

import tempfile
from pathlib import Path

from hypothesis import settings, strategies as st, HealthCheck
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from menger.dominio.cantidades import formatear
from menger.servicios import noche_diaria as nd
from menger.servicios.juego import ErrorJuego
from apoyo import DOTACIONES, OBJETIVOS, partida

BIENES = "HMFREP"
JUG = (1, 2, 3)


class Libro(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self._tmp = tempfile.TemporaryDirectory()
        self.j, self.reloj = partida(Path(self._tmp.name))
        self.modelo = {(t, BIENES[g]): DOTACIONES[t - 1][g] * 100 for t in JUG for g in range(6)}
        self.recibido = [[0] * 6 for _ in JUG]
        self.ofertas = {}
        self.dia = 1
        self.hora = 11

    def teardown(self):
        self.j.conn.close()
        self._tmp.cleanup()

    @rule(autor=st.sampled_from(JUG), da=st.integers(0, 5), pide=st.integers(0, 5),
          cd=st.integers(1, 400), cp=st.integers(1, 4))
    def ofrecer(self, autor, da, pide, cd, cp):
        if da == pide:
            return
        cd = cd if da == 0 else max(1, cd // 100) * 100
        r = self.j.ofrecer(autor, f"{formatear(cd)} {BIENES[da]} por {cp} {BIENES[pide]}")
        self.ofertas[r.datos["oferta_id"]] = (autor, BIENES[da], cd, BIENES[pide], cp * 100)

    @rule(acept=st.sampled_from(JUG), k=st.integers(0, 50))
    def aceptar(self, acept, k):
        if not self.ofertas:
            return
        oid = sorted(self.ofertas)[k % len(self.ofertas)]
        autor, da, cd, pide, cp = self.ofertas[oid]
        try:
            r = self.j.aceptar(acept, oid)
        except ErrorJuego:
            return
        if r.ok:
            assert self.modelo[(autor, da)] >= cd and self.modelo[(acept, pide)] >= cp
            self.modelo[(autor, da)] -= cd
            self.modelo[(acept, da)] += cd
            self.modelo[(acept, pide)] -= cp
            self.modelo[(autor, pide)] += cp
        del self.ofertas[oid]

    @rule(de=st.sampled_from(JUG), a=st.sampled_from(JUG), g=st.integers(0, 5), c=st.integers(1, 300))
    def dar(self, de, a, g, c):
        if de == a:
            return
        c = c if g == 0 else max(1, c // 100) * 100
        try:
            self.j.dar(de, f"@jug{a} {formatear(c)} {BIENES[g]}")
        except ErrorJuego:
            assert self.modelo[(de, BIENES[g])] < c
            return
        self.modelo[(de, BIENES[g])] -= c
        self.modelo[(a, BIENES[g])] += c

    @rule()
    def medianoche(self):
        if self.dia >= 5:
            return
        # El modelo de la noche es la función pura (entrega, deterioro, reposición; sin eventos).
        t = [[self.modelo[(tg, b)] for b in BIENES] for tg in JUG]
        inicial = [sum(x[g] for x in DOTACIONES) for g in range(6)]
        nd.noche("00" * 16, self.dia, t, [OBJETIVOS] * 5, inicial, 0, {}, self.recibido)
        self.modelo = {(tg, b): t[i][g] for i, tg in enumerate(JUG) for g, b in enumerate(BIENES)}
        self.dia += 1
        self.reloj.a(self.dia, 0, 30)
        self.j.tick()
        self.ofertas.clear()

    @invariant()
    def saldos_cuadran(self):
        for (t, b), c in self.modelo.items():
            assert c >= 0
            assert self.j.saldo(t, b) == c
        # Conservación: solo entra y sale lo de la noche (y la dotación); el comercio solo mueve.
        tot = dict(self.j.conn.execute("SELECT tipo, SUM(cantidad_c) FROM eventos GROUP BY tipo").fetchall())
        assert sum(self.modelo.values()) == (tot["DOTACION"] + tot.get("REPOSICION", 0)
                                             - tot.get("DERRETIDO", 0) - tot.get("ENTREGA", 0))


TestLibro = Libro.TestCase
TestLibro.settings = settings(max_examples=40, stateful_step_count=30, deadline=None,
                              suppress_health_check=[HealthCheck.too_slow])

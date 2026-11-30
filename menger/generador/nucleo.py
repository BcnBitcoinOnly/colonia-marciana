"""Generador de dotaciones y objetivos (plan técnico 3.2).

Pasos 1-6: construcción que respeta totales y topes. Paso 7: recocido simulado,
determinista por semilla, que minimiza las coincidencias dobles débiles y
empuja a cumplir las restricciones duras. El resultado se valida con
metricas.validar, que es independiente de este módulo.
"""

import math
import random
import secrets
from fractions import Fraction
from math import ceil, floor

from . import metricas
from .modelo import Parametros, Reparto

NUM_BIENES = 6
SIN_TOPE = 10**9
INTENTOS_CANTIDADES = 200


class ErrorGenerador(RuntimeError):
    pass


# --- 2. Huecos por bien ---------------------------------------------------------

def huecos(n: int, p: Parametros, perecedero: int, alta: int, rng: random.Random):
    k3 = n // 2
    tamanos = [3] * k3 + [2] * (n - k3)
    rng.shuffle(tamanos)
    total = sum(tamanos)
    frac = [p.fraccion_resto] * NUM_BIENES
    frac[alta] = p.fraccion_alta
    frac[perecedero] = p.fraccion_perecedero
    exacto = [f * n for f in frac]
    c = [min(n, floor(e)) for e in exacto]
    # Mayor resto, con desempate aleatorio, hasta cuadrar con el total de huecos.
    orden = sorted(range(NUM_BIENES), key=lambda g: (-(exacto[g] - floor(exacto[g])), rng.random()))
    k = 0
    while sum(c) < total:
        g = orden[k % NUM_BIENES]
        if c[g] < n:
            c[g] += 1
        k += 1
        if k > 10 * NUM_BIENES * n:
            raise ErrorGenerador("no cuadran los huecos por bien")
    for g in reversed(orden):
        while sum(c) > total and c[g] > 0:
            c[g] -= 1
    return tamanos, c


# --- 3. Conjuntos objetivo ------------------------------------------------------

def conjuntos_objetivo(tamanos: list[int], c: list[int], rng: random.Random) -> list[list[int]]:
    """Grafo bipartito jugador-bien con grados fijos (construcción de Ryser)."""
    restante = list(c)
    conjuntos: list[list[int]] = [[] for _ in tamanos]
    orden = sorted(range(len(tamanos)), key=lambda i: (-tamanos[i], rng.random()))
    for i in orden:
        bienes = sorted(range(NUM_BIENES), key=lambda g: (-restante[g], rng.random()))[: tamanos[i]]
        if any(restante[g] <= 0 for g in bienes):
            raise ErrorGenerador("no se pueden repartir los huecos")
        for g in bienes:
            restante[g] -= 1
        conjuntos[i] = sorted(bienes)
    return conjuntos


# --- 4. Cantidades --------------------------------------------------------------

def cantidades(conjunto: list[int], p: Parametros, rng: random.Random) -> dict[int, int]:
    repartos = p.repartos_2 if len(conjunto) == 2 else p.repartos_3
    q = list(rng.choice(repartos))
    rng.shuffle(q)
    return dict(zip(conjunto, q))


# --- 5. Oferta ------------------------------------------------------------------

def oferta_necesaria(objetivos, p: Parametros, perecedero: int, m: int, n: int) -> list[int]:
    d = [sum(o.get(g, 0) for o in objetivos) for g in range(NUM_BIENES)]
    s = []
    for g in range(NUM_BIENES):
        if g != perecedero:
            s.append(ceil((1 + p.holgura) * d[g]))
            continue
        necesario = (1 + p.holgura_perecedero) * d[g] * 100
        x = ceil(Fraction(d[g]) * (1 + p.holgura_perecedero))
        while metricas.perecedero_en_cierre_c(x, n, m) < necesario:
            x += 1
        s.append(x)
    return s


# --- 6. Dotaciones iniciales ----------------------------------------------------

def tope_encargo(q: int, p: Parametros) -> int:
    """Lo máximo de un bien de su encargo (q unidades) que alguien puede tener al empezar."""
    c = q - 1
    if p.tenencia_encargo_max is not None:
        c = min(c, int(q * p.tenencia_encargo_max))
    return c


def _cap(objetivo: dict[int, int], g: int, alta: int, p: Parametros) -> int:
    c = tope_encargo(objetivo[g], p) if g in objetivo else SIN_TOPE
    if g == alta:
        c = min(c, p.tope_alta)
    return c


def dotaciones_iniciales(objetivos, s: list[int], p: Parametros, alta: int,
                         rng: random.Random) -> list[list[int]]:
    n = len(objetivos)
    capacidad_alta = sum(_cap(o, alta, alta, p) for o in objetivos)
    if capacidad_alta < s[alta]:
        raise ErrorGenerador(
            f"el bien de alta demanda no cabe: oferta {s[alta]}, capacidad {capacidad_alta} "
            f"con tope {p.tope_alta}; hay que subir tope_alta")
    total = sum(s)
    base, extra = divmod(total, n)
    tam = [base + 1] * extra + [base] * (n - extra)
    rng.shuffle(tam)
    dot = [[0] * NUM_BIENES for _ in range(n)]
    # Alta demanda: una unidad por turno, para repartirla entre el máximo de manos.
    orden = list(range(n))
    rng.shuffle(orden)
    restante = s[alta]
    while restante:
        for i in orden:
            if restante and dot[i][alta] < _cap(objetivos[i], alta, alta, p):
                dot[i][alta] += 1
                restante -= 1
    unidades = [g for g in range(NUM_BIENES) if g != alta for _ in range(s[g])]
    rng.shuffle(unidades)
    for g in unidades:
        mejor, clave_mejor = None, None
        for i in range(n):
            if dot[i][g] >= _cap(objetivos[i], g, alta, p):
                continue
            distintos = sum(1 for q in dot[i] if q > 0)
            clave = (tam[i] - sum(dot[i])) * 10 - (5 if dot[i][g] == 0 and distintos >= p.bienes_max else 0) + rng.random()
            if clave_mejor is None or clave > clave_mejor:
                mejor, clave_mejor = i, clave
        if mejor is None:
            raise ErrorGenerador(f"no cabe una unidad del bien {g}")
        dot[mejor][g] += 1
    return dot


# --- 7. Búsqueda local ----------------------------------------------------------

class Busqueda:
    """Estado mutable con coste incremental. El coste solo cambia en los pares
    que tocan a los jugadores afectados por un movimiento."""

    def __init__(self, objetivos, dot, p: Parametros, alta: int, rng: random.Random):
        self.n = len(objetivos)
        self.obj = [dict(o) for o in objetivos]
        self.dot = [list(x) for x in dot]
        self.p, self.alta, self.rng = p, alta, rng
        self.min_poseedores = metricas.poseedores_alta_min(self.n, p)
        # Banda de tamaños [lo, lo + desviacion_max] que contiene la media: si
        # todos caen dentro, max - min <= desviacion_max. Penalizar por jugador
        # da a la búsqueda un gradiente que max - min no tiene.
        total = sum(sum(x) for x in self.dot)
        self.banda_lo = total // self.n - p.desviacion_max // 2
        self.banda_hi = self.banda_lo + p.desviacion_max
        self.f = [None] * self.n
        self.s = [None] * self.n
        for i in range(self.n):
            self._fs(i)

    def _fs(self, i):
        o, d = self.obj[i], self.dot[i]
        self.f[i] = [max(0, o.get(g, 0) - d[g]) for g in range(NUM_BIENES)]
        self.s[i] = [max(0, d[g] - o.get(g, 0)) for g in range(NUM_BIENES)]

    def cap(self, i, g):
        return _cap(self.obj[i], g, self.alta, self.p)

    def par(self, i, j):
        fi, si, fj, sj = self.f[i], self.s[i], self.f[j], self.s[j]
        cij = sum(min(a, b) for a, b in zip(fi, sj))
        cji = sum(min(a, b) for a, b in zip(fj, si))
        c = 0.0
        if cij > 0 and cji > 0:
            c += self.p.peso_debil + self.p.peso_ponderada * min(cij, cji)
        if all(a <= b for a, b in zip(fi, sj)) and all(a <= b for a, b in zip(fj, si)):
            c += self.p.penalizacion
        return c

    def jugador(self, i):
        k = sum(1 for q in self.dot[i] if q > 0)
        t = sum(self.dot[i])
        return self.p.penalizacion * (max(0, self.p.bienes_min - k) + max(0, k - self.p.bienes_max)
                                      + max(0, self.banda_lo - t) + max(0, t - self.banda_hi))

    def global_(self):
        poseedores = sum(1 for x in self.dot if x[self.alta] > 0)
        return self.p.penalizacion * max(0, self.min_poseedores - poseedores)

    def local(self, afectados):
        c = 0.0
        for i in afectados:
            c += self.jugador(i)
            for j in range(self.n):
                if j != i and (j not in afectados or j > i):
                    c += self.par(i, j)
        return c + self.global_()

    def total(self):
        c = sum(self.par(i, j) for i in range(self.n) for j in range(i + 1, self.n))
        return c + sum(self.jugador(i) for i in range(self.n)) + self.global_()

    # Movimientos: cada uno devuelve (afectados, aplicar, deshacer) o None si no es válido.

    def _mover(self):
        i, j = self.rng.sample(range(self.n), 2)
        g = self.rng.randrange(NUM_BIENES)
        if self.dot[i][g] <= 0 or self.dot[j][g] + 1 > self.cap(j, g):
            return None

        def aplicar(a=i, b=j):
            self.dot[a][g] -= 1
            self.dot[b][g] += 1
        return (i, j), aplicar, lambda: aplicar(j, i)

    def _equilibrar(self):
        """Mover dirigido: una unidad del jugador más cargado al menos cargado."""
        tam = [sum(x) for x in self.dot]
        hi, lo = max(tam), min(tam)
        if hi - lo <= 1:
            return None
        i = self.rng.choice([k for k in range(self.n) if tam[k] == hi])
        j = self.rng.choice([k for k in range(self.n) if tam[k] == lo])
        g = self.rng.randrange(NUM_BIENES)
        if self.dot[i][g] <= 0 or self.dot[j][g] + 1 > self.cap(j, g):
            return None

        def aplicar(a=i, b=j):
            self.dot[a][g] -= 1
            self.dot[b][g] += 1
        return (i, j), aplicar, lambda: aplicar(j, i)

    def _cambiar(self):
        i, j = self.rng.sample(range(self.n), 2)
        g, h = self.rng.sample(range(NUM_BIENES), 2)
        if (self.dot[i][g] <= 0 or self.dot[j][h] <= 0
                or self.dot[j][g] + 1 > self.cap(j, g) or self.dot[i][h] + 1 > self.cap(i, h)):
            return None

        def aplicar(s=1):
            self.dot[i][g] -= s
            self.dot[j][g] += s
            self.dot[j][h] -= s
            self.dot[i][h] += s
        return (i, j), aplicar, lambda: aplicar(-1)

    def _objetivos(self):
        i, j = self.rng.sample(range(self.n), 2)
        oi, oj = self.obj[i], self.obj[j]
        tope = lambda q: tope_encargo(q, self.p)
        if any(self.dot[i][g] > tope(q) for g, q in oj.items()) or any(self.dot[j][g] > tope(q) for g, q in oi.items()):
            return None

        def aplicar():
            self.obj[i], self.obj[j] = self.obj[j], self.obj[i]
        return (i, j), aplicar, aplicar

    def _bien_objetivo(self):
        i, j = self.rng.sample(range(self.n), 2)
        g = self.rng.choice(sorted(self.obj[i]))
        h = self.rng.choice(sorted(self.obj[j]))
        q = self.obj[i][g]
        if (g == h or self.obj[j][h] != q or g in self.obj[j] or h in self.obj[i]
                or self.dot[i][h] > tope_encargo(q, self.p) or self.dot[j][g] > tope_encargo(q, self.p)):
            return None

        def aplicar(a=g, b=h):
            del self.obj[i][a]
            self.obj[i][b] = q
            del self.obj[j][b]
            self.obj[j][a] = q
        return (i, j), aplicar, lambda: aplicar(h, g)

    def optimizar(self, pasos: int):
        movimientos = [self._mover] * 30 + [self._equilibrar] * 5 + [self._cambiar] * 35 + [self._objetivos] * 10 + [self._bien_objetivo] * 20
        coste = self.total()
        mejor = (coste, [dict(o) for o in self.obj], [list(x) for x in self.dot])
        t0, t1 = self.p.temperatura_inicial, 0.02
        for k in range(pasos):
            mov = self.rng.choice(movimientos)()
            if mov is None:
                continue
            afectados, aplicar, deshacer = mov
            antes = self.local(afectados)
            aplicar()
            for a in afectados:
                self._fs(a)
            delta = self.local(afectados) - antes
            t = t0 * (t1 / t0) ** (k / max(1, pasos - 1))
            if delta <= 0 or self.rng.random() < math.exp(-delta / t):
                coste += delta
                if coste < mejor[0] - 1e-9:
                    mejor = (coste, [dict(o) for o in self.obj], [list(x) for x in self.dot])
            else:
                deshacer()
                for a in afectados:
                    self._fs(a)
        self.obj, self.dot = mejor[1], mejor[2]
        for i in range(self.n):
            self._fs(i)
        return self.total()


# --- Orquestación ----------------------------------------------------------------

def construir(n: int, perecedero: int, medianoches: int, p: Parametros, semilla: str):
    """Pasos 1-6. Devuelve el reparto sin optimizar y el rng para seguir."""
    if n < 2:
        raise ErrorGenerador("hacen falta al menos 2 jugadores")
    rng = random.Random(int(semilla, 16))
    alta = rng.choice([g for g in range(NUM_BIENES) if g != perecedero])
    tamanos, c = huecos(n, p, perecedero, alta, rng)
    conjuntos = conjuntos_objetivo(tamanos, c, rng)
    # Las cantidades de los objetivos deciden si el bien de alta demanda cabe con
    # el tope (quien lo pide solo puede tener objetivo - 1). Se redibujan hasta
    # que cabe; la semilla sigue fijando el resultado.
    for _ in range(INTENTOS_CANTIDADES):
        objetivos = [cantidades(cj, p, rng) for cj in conjuntos]
        s = oferta_necesaria(objetivos, p, perecedero, medianoches, n)
        if sum(_cap(o, alta, alta, p) for o in objetivos) >= s[alta]:
            break
    dot = dotaciones_iniciales(objetivos, s, p, alta, rng)
    r = Reparto(n, perecedero, alta, medianoches, objetivos, dot, semilla)
    r.oferta, r.demanda = metricas.oferta(r), metricas.demanda(r)
    return r, rng


def generar(n: int, perecedero: int, medianoches: int, p: Parametros,
            semilla: str | None = None) -> Reparto:
    """Reparto completo. Falla con ErrorGenerador si no cumple las restricciones duras."""
    if semilla is None:
        semilla = secrets.token_hex(16)
    base, rng = construir(n, perecedero, medianoches, p, semilla)
    mejor, mejor_coste = None, None
    for _ in range(p.reinicios):
        dot = dotaciones_iniciales(base.objetivos, base.oferta, p, base.alta, rng)
        b = Busqueda(base.objetivos, dot, p, base.alta, rng)
        coste = b.optimizar(p.pasos)
        r = Reparto(n, perecedero, base.alta, medianoches, b.obj, b.dot, semilla,
                    list(base.oferta), list(base.demanda))
        if metricas.validar(r, p):
            continue
        if mejor_coste is None or coste < mejor_coste:
            mejor, mejor_coste = r, coste
    if mejor is None:
        r_fallos = metricas.validar(r, p)
        raise ErrorGenerador("ningún reinicio cumple las restricciones duras: " + "; ".join(r_fallos[:5]))
    return mejor

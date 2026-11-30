"""Generador diario del juego real v2 (D28, D29, D31, D36, D37; plan técnico §15.3).

Un encargo por jugador y día durante `dias` días. Pasos:
1. Papeles: el perecedero lo marca el escenario; el de alta demanda se sortea (D11).
2. Encargos de cada día con las fracciones de D2. El bien de alta demanda rota en los días
   2..5 («dobles», fase 0): nadie lo pide los cuatro días (nunca podría recibirlo, D29) y
   quien no lo pide el día 2 tampoco lo pide otro día más (la noche 1 reparte poco).
3. Cantidad inicial de cada bien = ceil((1 + holgura) x máx. demanda diaria).
4. Dotación (la cantidad inicial repartida) con el tope de 1/4 del encargo del día 1 (D23).
5. Búsqueda local del día 1: el recocido de siempre (nucleo.Busqueda) sobre dotación y
   encargos del día 1, con sus restricciones duras (metricas.validar).
6. «Esperar no basta» (condición 1 de D29): cada día d >= 2 a cada jugador le queda
   corto al menos un bien del encargo en `margen_espera` unidades frente a una cota de lo que
   puede tener sin comerciar. Si no, se reparten de otra forma los encargos de ese día
   (emparejamiento perfecto) o se redibujan cantidades. Después, la comprobación exacta: se
   juega la partida sin comercio, con la sal (eventos y desempates), y nadie cumple ningún día.
7. Noches con evento: 2 de 4, sorteadas con la sal (servicios/noche_diaria.plan_eventos), sin el
   perecedero ni el bien de alta demanda (D45).

Determinista dados N, semilla, sal y parámetros. Falla con ErrorGenerador si no encuentra un
reparto que cumpla todo: nunca entrega uno que no lo cumpla.
"""

import math
import random
import secrets
from dataclasses import dataclass, field

from ..dominio.cantidades import CENT
from ..dominio.derretido import TASA_PCT
from ..servicios import noche_diaria
from . import metricas, nucleo
from .modelo import Parametros, Reparto

NUM_BIENES = nucleo.NUM_BIENES
INTENTOS = 60            # repartos completos (día 1 + búsqueda) antes de rendirse
INTENTOS_DIAS = 40       # por cada uno, intentos de los días 2..5 con la misma dotación
INTENTOS_REPARACION = 20


@dataclass
class RepartoDiario:
    n: int
    perecedero: int
    alta: int
    encargos: list[list[dict[int, int]]]   # [día 0..dias-1][jugador] -> bien -> unidades
    dotaciones: list[list[int]]            # por jugador, unidades de cada bien
    cantidad_inicial: list[int]            # por bien (D29: la referencia de la reposición)
    eventos: dict                          # noche -> noche_diaria.PlanEvento (secreto)
    semilla: str
    stats: dict = field(default_factory=dict)

    @property
    def dias(self) -> int:
        return len(self.encargos)

    def demanda(self, d: int) -> list[int]:
        return demanda(self.encargos[d])

    def dia1(self) -> Reparto:
        """El día 1 como un Reparto de los de siempre, para metricas (pares, validar)."""
        return Reparto(self.n, self.perecedero, self.alta, 0, self.encargos[0], self.dotaciones, self.semilla,
                       list(self.cantidad_inicial), self.demanda(0))


def demanda(encargos_dia: list[dict[int, int]]) -> list[int]:
    return [sum(e.get(b, 0) for e in encargos_dia) for b in range(NUM_BIENES)]


# --- 2. Encargos de cada día ---------------------------------------------------------------

def encargos_del_dia(n: int, p: Parametros, perecedero: int, alta: int, rng: random.Random,
                     prioridad: list[float]) -> list[dict[int, int]]:
    """Encargos de un día con las fracciones de D2. Piden el bien de alta demanda los de menor
    `prioridad` (la rotación); los demás bienes, como en nucleo.conjuntos_objetivo."""
    for _ in range(200):
        tam, c = nucleo.huecos(n, p, perecedero, alta, rng)
        con_alta = set(sorted(range(n), key=lambda i: (prioridad[i], rng.random()))[:c[alta]])
        resto = list(c)
        resto[alta] = 0
        conj = [[alta] if i in con_alta else [] for i in range(n)]
        try:
            for i in sorted(range(n), key=lambda i: (-(tam[i] - len(conj[i])), rng.random())):
                libres = sorted((g for g in range(NUM_BIENES) if g not in conj[i]),
                                key=lambda g: (-resto[g], rng.random()))[: tam[i] - len(conj[i])]
                if any(resto[g] <= 0 for g in libres):
                    raise nucleo.ErrorGenerador("no cuadran los huecos del día")
                for g in libres:
                    resto[g] -= 1
                conj[i] = sorted(conj[i] + libres)
        except nucleo.ErrorGenerador:
            continue
        return [nucleo.cantidades(cj, p, rng) for cj in conj]
    raise nucleo.ErrorGenerador("no se pueden repartir los encargos del día")


def encargos_2_a_5(n: int, p: Parametros, perecedero: int, alta: int, rng: random.Random) -> list[list[dict[int, int]]]:
    """Rotación «dobles» (fase 0) en los días 2..dias. Quienes no piden el bien de alta demanda
    el día 2 (la noche 1 es la que menos repone) tienen que no pedirlo dos días; los demás, uno.
    Así todos pueden recibirlo alguna noche, y los de la noche pobre, otra más."""
    dias = p.dias
    ausentes_dia2 = n - round(n * p.fraccion_alta)
    dobles = set(sorted(range(n), key=lambda i: rng.random())[:ausentes_dia2])
    objetivo = [2 if i in dobles else 1 for i in range(n)]
    ausencias = [0] * n
    out = []
    for d in range(1, dias):
        if d == 1:
            prioridad = [1.0 if i in dobles else 0.0 for i in range(n)]
        else:
            prioridad = [(objetivo[i] - ausencias[i]) / (dias - d) for i in range(n)]
        e = encargos_del_dia(n, p, perecedero, alta, rng, prioridad)
        for i in range(n):
            ausencias[i] += alta not in e[i]
        out.append(e)
    return out


# --- 3. Cantidad inicial --------------------------------------------------------------------

def cantidad_inicial(encargos: list[list[dict[int, int]]], p: Parametros) -> list[int]:
    return [max(1, math.ceil((1 + p.holgura) * max(demanda(e)[b] for e in encargos))) for b in range(NUM_BIENES)]


def cabe(encargos_dia: list[dict[int, int]], inicial: list[int], p: Parametros) -> bool:
    """Holgura del día: la cantidad inicial cubre la demanda del día con un 30 % de margen."""
    dem = demanda(encargos_dia)
    return all(math.ceil((1 + p.holgura) * dem[b]) <= inicial[b] for b in range(NUM_BIENES))


# --- 6. Esperar no basta ---------------------------------------------------------------------

def cota_sin_comercio(dot_i: list[int], b: int, d: int, inicial: list[int], perecedero: int,
                      n: int, p: Parametros) -> int:
    """Cota superior (unidades) de lo que un jugador puede tener del bien b el día d (0..dias-1)
    sin comerciar: su dotación más, en el perecedero, toda la reposición de su deterioro (como
    mucho el 10 % de la cantidad inicial más el redondeo de cada tenencia) cada noche, y en los
    demás, +1 por cada cosecha posible. No cuenta la reposición tras una plaga: eso lo cubre la
    comprobación exacta (fase 0)."""
    if b == perecedero:
        por_noche = math.ceil((inicial[b] * CENT * TASA_PCT / 100 + 50 * n) / CENT)
        return dot_i[b] + d * por_noche
    return dot_i[b] + min(p.eventos, d)


def corto(dot_i, encargo, d, inicial, perecedero, n, p) -> bool:
    return any(q - cota_sin_comercio(dot_i, b, d, inicial, perecedero, n, p) >= p.margen_espera
               for b, q in encargo.items())


def deficit_minimo(r: RepartoDiario, p: Parametros, d: int) -> int:
    """Para el informe: el menor, entre jugadores, de su mayor déficit frente a la cota."""
    return min(max(q - cota_sin_comercio(r.dotaciones[i], b, d, r.cantidad_inicial, r.perecedero, r.n, p)
                   for b, q in r.encargos[d][i].items()) for i in range(r.n))


def _emparejar(compatible: dict[int, list[int]], n: int) -> dict[int, int] | None:
    """Emparejamiento perfecto jugador -> encargo por caminos de aumento. None si no hay."""
    de_encargo: list[int | None] = [None] * n

    def aumentar(i, visto):
        for e in compatible[i]:
            if e in visto:
                continue
            visto.add(e)
            if de_encargo[e] is None or aumentar(de_encargo[e], visto):
                de_encargo[e] = i
                return True
        return False

    for i in range(n):
        if not aumentar(i, set()):
            return None
    return {i: e for e, i in enumerate(de_encargo)}


def reasignar_dia(encargos_dia, dot, alta, inicial, perecedero, d, p, rng):
    """Reparte de nuevo los encargos de un día entre los jugadores para que a todos les quede
    corto. Conserva la demanda del día. Primero dentro de cada grupo (con y sin el bien de alta
    demanda), para no romper la rotación; si no se puede, entre todos. None si no hay manera."""
    n = len(dot)
    enc = list(encargos_dia)
    ok = lambda i, e: corto(dot[i], e, d, inicial, perecedero, n, p)
    asignacion: dict[int, dict] | None = {}
    for grupo in ([i for i in range(n) if alta in enc[i]], [i for i in range(n) if alta not in enc[i]]):
        comp = {}
        for k, i in enumerate(grupo):
            orden = list(range(len(grupo)))
            rng.shuffle(orden)
            comp[k] = [m for m in orden if ok(i, enc[grupo[m]])]
        r = _emparejar(comp, len(grupo))
        if r is None:
            asignacion = None
            break
        for k, m in r.items():
            asignacion[grupo[k]] = enc[grupo[m]]
    if asignacion is None:
        comp = {}
        for i in range(n):
            orden = list(range(n))
            rng.shuffle(orden)
            comp[i] = [m for m in orden if ok(i, enc[m])]
        r = _emparejar(comp, n)
        if r is None:
            return None
        asignacion = {i: enc[m] for i, m in r.items()}
    return [asignacion[i] for i in range(n)]


def _dias_cortos(encargos, dot, alta, inicial, perecedero, p, rng, stats) -> bool:
    """Paso 6 con la cota, día a día (2..dias). Modifica `encargos`. False si algún día no tiene arreglo."""
    n = len(dot)
    for d in range(1, len(encargos)):
        if all(corto(dot[i], encargos[d][i], d, inicial, perecedero, n, p) for i in range(n)):
            continue
        for _ in range(INTENTOS_REPARACION):
            nuevo = reasignar_dia(encargos[d], dot, alta, inicial, perecedero, d, p, rng)
            if nuevo is not None:
                encargos[d] = nuevo
                stats["dias_reasignados"] += 1
                break
            # Sin emparejamiento: se redibujan las cantidades de un encargo que no cabe en nadie.
            malos = [i for i in range(n) if not corto(dot[i], encargos[d][i], d, inicial, perecedero, n, p)]
            i = rng.choice(malos)
            original = encargos[d][i]
            encargos[d][i] = nucleo.cantidades(sorted(original), p, rng)
            if cabe(encargos[d], inicial, p):
                stats["redibujos"] += 1
            else:
                encargos[d][i] = original
        else:
            return False
    return True


def rotacion_valida(encargos, alta: int) -> bool:
    """Nadie pide el bien de alta demanda todos los días 2..dias: si no, nunca podría recibirlo."""
    n = len(encargos[0])
    return not any(all(alta in encargos[d][i] for d in range(1, len(encargos))) for i in range(n))


# --- 4 y 5. Dotación y búsqueda local del día 1 ------------------------------------------------

def _dia1(n, perecedero, alta, enc1, inicial, p, semilla, rng, stats):
    """Dotación y encargos del día 1 tras el recocido. None si ningún reinicio cumple las
    restricciones duras del día 1 (el motivo queda en stats["ultimo_fallo"])."""
    mejor, mejor_coste = None, None
    for _ in range(p.reinicios):
        try:
            dot = nucleo.dotaciones_iniciales(enc1, inicial, p, alta, rng)
        except nucleo.ErrorGenerador as e:
            # Con N pequeño el bien de alta demanda puede no caber con el tope (D14.1): quien lo
            # pide el día 1 solo puede tener 1/4 y el resto se lo quedan los pocos que no lo piden.
            stats["ultimo_fallo"] = str(e)
            return None
        b = nucleo.Busqueda(enc1, dot, p, alta, rng)
        coste = b.optimizar(p.pasos)
        r = Reparto(n, perecedero, alta, 0, b.obj, b.dot, semilla, list(inicial), demanda(b.obj))
        fallos = metricas.validar(r, p)
        if fallos:
            stats["ultimo_fallo"] = fallos[0]
            continue
        if mejor_coste is None or coste < mejor_coste:
            mejor, mejor_coste = (b.obj, b.dot), coste
    return mejor


# --- Orquestación ------------------------------------------------------------------------------

def generar(n: int, perecedero: int, p: Parametros, semilla: str | None = None, sal: str | None = None,
            comprobar_espera: bool = True, comprobar_exacta: bool = True) -> RepartoDiario:
    """Reparto diario completo. `sal` es la de la partida: fija los eventos y los desempates de
    la reposición, que la comprobación exacta necesita. `comprobar_espera=False` solo existe
    para las pruebas de mutación (demostrar que la restricción hace falta); `comprobar_exacta=False`,
    lo mismo solo para la simulación exacta sin comercio (la cota sola no basta, fase 0)."""
    if n < 3:
        raise nucleo.ErrorGenerador("hacen falta al menos 3 jugadores")
    semilla = semilla or secrets.token_hex(16)
    sal = sal or secrets.token_hex(16)
    rng = random.Random(int(semilla, 16))
    alta = rng.choice([g for g in range(NUM_BIENES) if g != perecedero])
    plan = noche_diaria.plan_eventos(sal, p.dias - 1, p.eventos, perecedero, alta, NUM_BIENES)
    stats = {"intentos": 0, "intentos_dias": 0, "dias_reasignados": 0, "redibujos": 0,
             "rechazos_rotacion": 0, "rechazos_exactos": 0, "sin_dia1": 0}
    for _ in range(INTENTOS):
        stats["intentos"] += 1
        enc1 = encargos_del_dia(n, p, perecedero, alta, rng, [0.0] * n)
        resto = encargos_2_a_5(n, p, perecedero, alta, rng)
        inicial = cantidad_inicial([enc1] + resto, p)
        dia1 = _dia1(n, perecedero, alta, enc1, inicial, p, semilla, rng, stats)
        if dia1 is None:
            stats["sin_dia1"] += 1
            continue
        enc1, dot = dia1
        for _ in range(INTENTOS_DIAS):
            stats["intentos_dias"] += 1
            encargos = [enc1] + [list(e) for e in resto]
            if not all(cabe(e, inicial, p) for e in encargos):
                resto = encargos_2_a_5(n, p, perecedero, alta, rng)
                continue
            if comprobar_espera and not _dias_cortos(encargos, dot, alta, inicial, perecedero, p, rng, stats):
                resto = encargos_2_a_5(n, p, perecedero, alta, rng)
                continue
            if not rotacion_valida(encargos, alta):
                stats["rechazos_rotacion"] += 1
                resto = encargos_2_a_5(n, p, perecedero, alta, rng)
                continue
            if comprobar_espera and comprobar_exacta and any(any(dia) for dia in noche_diaria.partida_sin_comercio(
                    sal, dot, encargos, inicial, perecedero, plan)):
                stats["rechazos_exactos"] += 1
                resto = encargos_2_a_5(n, p, perecedero, alta, rng)
                continue
            return RepartoDiario(n, perecedero, alta, encargos, [list(x) for x in dot], inicial, plan, semilla, stats)
    raise nucleo.ErrorGenerador(f"ningún reparto cumple las restricciones del juego diario tras {INTENTOS} intentos: {stats}")


# --- Validación (independiente de la construcción: la usan las pruebas y el informe) -------------

def validar(r: RepartoDiario, p: Parametros, sal: str) -> list[str]:
    """Restricciones duras del juego diario. Lista vacía = el reparto vale."""
    fallos = [f"día 1: {f}" for f in metricas.validar(r.dia1(), p)]
    if r.dias != p.dias:
        fallos.append(f"{r.dias} días en lugar de {p.dias}")
    for d, enc in enumerate(r.encargos):
        if len(enc) != r.n:
            fallos.append(f"día {d + 1}: {len(enc)} encargos para {r.n} jugadores")
        for i, o in enumerate(enc):
            if len(o) not in (2, 3) or sum(o.values()) != p.unidades or min(o.values()) < 1:
                fallos.append(f"día {d + 1}, jugador {i}: encargo mal formado {o}")
        if not cabe(enc, r.cantidad_inicial, p):
            fallos.append(f"día {d + 1}: la cantidad inicial no cubre la demanda con holgura {p.holgura}")
        for b, frac in fracciones(p, r.perecedero, r.alta).items():
            if abs(sum(1 for o in enc if b in o) - frac * r.n) >= 1:
                fallos.append(f"día {d + 1}: el bien {b} está en {sum(1 for o in enc if b in o)} encargos (D2: {frac} x {r.n})")
    if [sum(x[b] for x in r.dotaciones) for b in range(NUM_BIENES)] != r.cantidad_inicial:
        fallos.append("las dotaciones no suman la cantidad inicial")
    if not rotacion_valida(r.encargos, r.alta):
        fallos.append("alguien pide el bien de alta demanda todos los días 2..5")
    for d in range(1, r.dias):
        for i in range(r.n):
            if not corto(r.dotaciones[i], r.encargos[d][i], d, r.cantidad_inicial, r.perecedero, r.n, p):
                fallos.append(f"día {d + 1}, jugador {i}: no le queda corto ningún bien frente a la cota")
    plan = noche_diaria.plan_eventos(sal, p.dias - 1, p.eventos, r.perecedero, r.alta, NUM_BIENES)
    if plan != r.eventos or len(r.eventos) != p.eventos:
        fallos.append("las noches con evento no son las de la sal")
    sin = noche_diaria.partida_sin_comercio(sal, r.dotaciones, r.encargos, r.cantidad_inicial, r.perecedero, plan)
    if any(any(dia) for dia in sin):
        fallos.append(f"sin comerciar se cumplen {sum(map(sum, sin))} días-jugador")
    return fallos


def fracciones(p: Parametros, perecedero: int, alta: int) -> dict[int, float]:
    return {b: float(p.fraccion_alta if b == alta else p.fraccion_perecedero if b == perecedero else p.fraccion_resto)
            for b in range(NUM_BIENES)}

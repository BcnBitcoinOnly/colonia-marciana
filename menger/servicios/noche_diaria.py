"""La noche del juego real v2 (D28-D31, D38; plan técnico §15.4), en funciones puras.

Orden de una noche n (entre el día n y el n+1, n = 1..4):
    entrega -> deterioro -> reposición hasta la cantidad inicial -> evento.

Las usan el generador diario (para simular la partida sin comercio, «esperar no basta») y,
en la fase 2, la medianoche, que escribe en el libro los movimientos que salen de aquí.
Nada de aquí lee ni escribe la base de datos.

Convenciones: jugadores por índice 0..N-1 (el orden de `num`), bienes por índice 0..5 (el del
escenario). Tenencias en centésimas; encargos, cantidades iniciales y reposición en unidades.

Todo el azar sale de HMAC(sal, clave): la sal es secreta y está comprometida en el génesis, así
que nadie puede anticipar eventos ni desempates, y al revelarla cualquiera los comprueba.
"""

import hashlib
import hmac
from dataclasses import dataclass

from ..dominio import derretido
from ..dominio.cantidades import CENT


def azar(sal: str, *clave) -> float:
    """Número en [0, 1) determinista dado la sal y la clave: HMAC-SHA256(sal, "a|b|c")."""
    d = hmac.new(sal.encode("ascii"), "|".join(map(str, clave)).encode("ascii"), hashlib.sha256).digest()
    return int.from_bytes(d, "big") / 2 ** 256


# --- Eventos (D30, D31, D38 b) --------------------------------------------------------------

@dataclass(frozen=True)
class PlanEvento:
    tipo: str               # «plaga» o «cosecha», el sorteado
    orden: tuple[int, ...]  # bienes elegibles (ni perecedero ni de alta demanda, D45) en el orden sorteado


def plan_eventos(sal: str, noches: int, eventos: int, perecedero: int, alta: int,
                 num_bienes: int = 6) -> dict[int, PlanEvento]:
    """Noches con evento (D31: `eventos` noches distintas de 1..`noches`), su tipo y el orden de
    los bienes. Elegibles: ni el perecedero ni el de alta demanda (D45). Solo depende de la sal y
    del bien de alta demanda: se fija al generar y se compromete en el génesis."""
    if eventos > noches:
        raise ValueError(f"{eventos} eventos no caben en {noches} noches")
    elegidas = sorted(range(1, noches + 1), key=lambda k: azar(sal, "eventos-noches", k))[:eventos]
    plan = {}
    for k in sorted(elegidas):
        tipo = "plaga" if azar(sal, "eventos", k, "tipo") < 0.5 else "cosecha"
        orden = sorted((b for b in range(num_bienes) if b not in (perecedero, alta)),
                       key=lambda b: azar(sal, "eventos", k, b))
        plan[k] = PlanEvento(tipo, tuple(orden))
    return plan


@dataclass(frozen=True)
class Evento:
    motivo: str              # «plaga», «cosecha» o «cosecha-por-guarda»
    bien: int
    deltas_c: tuple[int, ...]  # por jugador, con signo, en centésimas


def evento(plan: PlanEvento, tenencias_c: list[list[int]], demanda_manana: list[int]) -> Evento:
    """El evento de una noche, tras la reposición (D30).

    - Plaga: cada uno pierde un tercio del bien, en unidades enteras hacia abajo (D25).
      Guarda: solo si después las existencias siguen cubriendo la demanda del día siguiente.
      Si la guarda la impide, se prueba el siguiente bien del orden sorteado (D31).
    - Si ningún bien admite la plaga, se convierte en cosecha (D38 b): así siempre hay
      `eventos` eventos. Va al libro con su propio motivo para poder auditarlo.
    - Cosecha: +1 unidad del bien para cada jugador.
    """
    n = len(tenencias_c)
    if plan.tipo == "plaga":
        for b in plan.orden:
            perdidas = [tenencias_c[i][b] // (3 * CENT) * CENT for i in range(n)]
            existencias = sum(tenencias_c[i][b] for i in range(n))
            if any(perdidas) and existencias - sum(perdidas) >= demanda_manana[b] * CENT:
                return Evento("plaga", b, tuple(-p for p in perdidas))
        motivo = "cosecha-por-guarda"
    else:
        motivo = "cosecha"
    return Evento(motivo, plan.orden[0], (CENT,) * n)


# --- Entrega y deterioro -------------------------------------------------------------------

def cumple(tenencia_c: list[int], encargo: dict[int, int]) -> bool:
    return all(tenencia_c[b] >= q * CENT for b, q in encargo.items())


def entregas(tenencias_c: list[list[int]], encargos_dia: list[dict[int, int]]) -> list[bool]:
    """Quién tiene completo su encargo del día (D28: todo o nada). La entrega consume
    exactamente el encargo; a quien no lo tiene no se le toca nada."""
    return [cumple(t, e) for t, e in zip(tenencias_c, encargos_dia)]


def perdidas_deterioro(tenencias_c: list[list[int]], perecedero: int) -> list[int]:
    """Centésimas de perecedero que pierde cada uno esta noche (D13, redondeo de derretido)."""
    return [derretido.perdida(t[perecedero]) for t in tenencias_c]


# --- Reposición (D29, §15.4) -------------------------------------------------------------------

def reposicion_por_bien(cantidad_inicial: list[int], existencias_c: list[int]) -> list[int]:
    """Unidades enteras a reponer de cada bien: hasta la cantidad inicial, hacia abajo.

    Con floor el perecedero queda siempre a menos de 1 unidad de su cantidad inicial sin
    acumular desfase (lo que falta una noche entra en la cuenta de la siguiente). Un bien por
    encima de su cantidad inicial (tras una cosecha) no se repone: no se retira nada."""
    return [max(0, (q * CENT - e) // CENT) for q, e in zip(cantidad_inicial, existencias_c)]


def repartir_reposicion(sal: str, noche: int, col: list[int], encargos_manana: list[dict[int, int]],
                        encargos_despues: list[list[dict[int, int]]],
                        recibido: list[list[int]]) -> list[list[int]]:
    """Reparto de la reposición de la noche entre los jugadores (variante elegida en la fase 0).

    - Nunca a nadie un bien de su encargo de mañana (D29): esperar no le resolvería el día.
    - El total por jugador y noche se iguala (±1) mientras se puede: nadie pasa de
      total // n + 1, y como mucho total % n jugadores llegan a ese +1. Si ninguno de los
      elegibles de un bien tiene hueco (porque el resto del cupo solo lo pueden llenar otros
      bienes), va a un elegible aunque se pase.
    - El +1 NO se sortea de antemano: se lo lleva quien elige la clave. Con un cupo sorteado,
      las noches pobres (total < n, sobre todo la 1) dejaban el bien de alta demanda solo para
      quien había salido en el sorteo, sin mirar lo recibido. Medido con el generador real
      (N = 30, 40 semillas): real − óptimo pasa de +2,02 a +1,50 y el total recibido máx-mín,
      de 4,53 a 4,15 (propuestas/encargos-diarios/medidas-fase1/).
    - Cada unidad va al elegible con menor (recibido de ese bien en la partida, noches futuras
      en que podrá recibirlo, total recibido, desempate HMAC). Con el mismo recibido, va antes
      quien tendrá menos ocasiones después: es lo que le faltaba al reparto voraz.
    - No mira entregas ni inventarios: no premia entregar ni acumular (anti-Cantillon). Medido
      en la fase 0: entregar el día d no da más esa noche (r = +0,015).

    col: unidades por bien. encargos_despues: los encargos de los días posteriores a mañana.
    recibido: lo recibido en noches anteriores, en unidades (no se modifica).
    Devuelve x[i][b], unidades de cada bien para cada jugador.
    """
    n, nb = len(encargos_manana), len(col)
    acum = [list(r) for r in recibido]
    base, resto = divmod(sum(col), n)
    x = [[0] * nb for _ in range(n)]
    tot = [0] * n            # lo que lleva cada uno esta noche
    en_techo = 0             # cuántos han llegado a base + 1 (como mucho `resto`)
    elegibles = {b: [i for i in range(n) if b not in encargos_manana[i]] for b in range(nb)}
    futuras = {(i, b): sum(1 for dia in encargos_despues if b not in dia[i]) for i in range(n) for b in range(nb)}
    for b in sorted(range(nb), key=lambda b: len(elegibles[b])):     # los más restringidos, primero
        for u in range(col[b]):
            cand = [i for i in elegibles[b]
                    if tot[i] < base or (tot[i] == base and en_techo < resto)] or elegibles[b]
            if not cand:
                break    # nadie puede recibirlo: con la holgura de D3 no pasa (lo comprueban las pruebas)
            i = min(cand, key=lambda i: (acum[i][b], futuras[(i, b)], sum(acum[i]), azar(sal, "reposicion", noche, b, u, i)))
            if tot[i] == base:
                en_techo += 1
            x[i][b] += 1
            acum[i][b] += 1
            tot[i] += 1
    return x


# --- La noche completa y la partida sin comercio ---------------------------------------------

@dataclass
class ResultadoNoche:
    entregaron: list[bool]
    deterioro_c: list[int]
    reposicion: list[list[int]]          # unidades, por jugador y bien
    evento: Evento | None


def noche(sal: str, n_noche: int, tenencias_c: list[list[int]], encargos: list[list[dict[int, int]]],
          cantidad_inicial: list[int], perecedero: int, plan: dict[int, PlanEvento],
          recibido: list[list[int]]) -> ResultadoNoche:
    """Aplica la noche n_noche (1..dias-1) sobre `tenencias_c` y `recibido`, que se modifican.

    encargos[d] son los encargos del día d+1 (lista indexada desde 0). Devuelve lo que ha pasado,
    para que quien llama lo escriba en el libro (fase 2) o lo mida (generador)."""
    n, nb = len(tenencias_c), len(cantidad_inicial)
    hoy, manana, despues = encargos[n_noche - 1], encargos[n_noche], encargos[n_noche + 1:]
    ok = entregas(tenencias_c, hoy)
    for i, si in enumerate(ok):
        if si:
            for b, q in hoy[i].items():
                tenencias_c[i][b] -= q * CENT
    det = perdidas_deterioro(tenencias_c, perecedero)
    for i, p in enumerate(det):
        tenencias_c[i][perecedero] -= p
    existencias = [sum(t[b] for t in tenencias_c) for b in range(nb)]
    col = reposicion_por_bien(cantidad_inicial, existencias)
    x = repartir_reposicion(sal, n_noche, col, manana, despues, recibido)
    for i in range(n):
        for b in range(nb):
            tenencias_c[i][b] += x[i][b] * CENT
            recibido[i][b] += x[i][b]
    ev = None
    if n_noche in plan:
        demanda_manana = [sum(e.get(b, 0) for e in manana) for b in range(nb)]
        ev = evento(plan[n_noche], tenencias_c, demanda_manana)
        for i, dlt in enumerate(ev.deltas_c):
            tenencias_c[i][ev.bien] += dlt
    return ResultadoNoche(ok, det, x, ev)


def partida_sin_comercio(sal: str, dotaciones: list[list[int]], encargos: list[list[dict[int, int]]],
                         cantidad_inicial: list[int], perecedero: int,
                         plan: dict[int, PlanEvento]) -> list[list[bool]]:
    """La partida exacta si nadie comercia ni da nada: quién cumpliría cada día.

    «Esperar no basta» (condición 1 de D29) exige que sea todo False."""
    t = [[q * CENT for q in fila] for fila in dotaciones]
    recibido = [[0] * len(cantidad_inicial) for _ in t]
    dias = len(encargos)
    cumplen = []
    for n_noche in range(1, dias):
        cumplen.append(noche(sal, n_noche, t, encargos, cantidad_inicial, perecedero, plan, recibido).entregaron)
    cumplen.append(entregas(t, encargos[-1]))    # el último día se entrega en el cierre (D36)
    return cumplen

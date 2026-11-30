"""Métricas y restricciones duras del reparto (plan técnico 3.3 y 3.4).

Implementación independiente de la búsqueda local: las pruebas la usan para
comprobar lo que la búsqueda dice haber conseguido.
"""

from fractions import Fraction
from math import ceil

from ..dominio.cantidades import CENT
from ..dominio.derretido import TASA_PCT, minimo_para_cubrir, tras_medianoches
from .modelo import Parametros, Reparto

NUM_BIENES = 6


def faltas(r: Reparto) -> list[list[int]]:
    return [[max(0, r.objetivos[i].get(g, 0) - r.dotaciones[i][g]) for g in range(NUM_BIENES)]
            for i in range(r.n)]


def sobras(r: Reparto) -> list[list[int]]:
    return [[max(0, r.dotaciones[i][g] - r.objetivos[i].get(g, 0)) for g in range(NUM_BIENES)]
            for i in range(r.n)]


def cobertura(falta: list[int], sobra: list[int]) -> int:
    return sum(min(a, b) for a, b in zip(falta, sobra))


def es_debil(fi, si, fj, sj) -> bool:
    """Coincidencia doble débil (Jevons): a j le sobra algo que i necesita y viceversa."""
    return cobertura(fi, sj) > 0 and cobertura(fj, si) > 0


def es_fuerte(fi, si, fj, sj) -> bool:
    """Coincidencia doble fuerte: un único intercambio entre i y j resuelve los dos objetivos."""
    return all(a <= b for a, b in zip(fi, sj)) and all(a <= b for a, b in zip(fj, si))


def pares(r: Reparto) -> dict:
    f, s = faltas(r), sobras(r)
    total = r.n * (r.n - 1) // 2
    fuertes = debiles = ponderada = 0
    for i in range(r.n):
        for j in range(i + 1, r.n):
            if es_fuerte(f[i], s[i], f[j], s[j]):
                fuertes += 1
            if es_debil(f[i], s[i], f[j], s[j]):
                debiles += 1
                ponderada += min(cobertura(f[i], s[j]), cobertura(f[j], s[i]))
    demanda = sum(sum(o.values()) for o in r.objetivos)
    return {
        "pares": total,
        "fuertes": fuertes,
        "debiles": debiles,
        "fraccion_debiles": debiles / total if total else 0.0,
        "ponderada": ponderada / demanda if demanda else 0.0,
    }


def demanda(r: Reparto) -> list[int]:
    return [sum(o.get(g, 0) for o in r.objetivos) for g in range(NUM_BIENES)]


def oferta(r: Reparto) -> list[int]:
    return [sum(d[g] for d in r.dotaciones) for g in range(NUM_BIENES)]


def perecedero_en_cierre_c(s_unidades: int, n: int, m: int) -> Fraction:
    """Cota inferior del perecedero total al cierre, en centésimas.

    Cada noche el total pasa a ser >= 0,9 * total - 0,5 * poseedores, porque la
    pérdida de cada tenencia se redondea como mucho media centésima hacia arriba.
    """
    tasa = Fraction(100 - TASA_PCT, 100)
    total = Fraction(s_unidades * CENT)
    for _ in range(m):
        total = total * tasa - Fraction(n, 2)
    return max(total, Fraction(0))


def holguras(r: Reparto) -> list[dict]:
    d, s = demanda(r), oferta(r)
    total = sum(s)
    filas = []
    for g in range(NUM_BIENES):
        fila = {
            "bien": g,
            "demanda": d[g],
            "oferta": s[g],
            "holgura": (s[g] / d[g] - 1) if d[g] else None,
            "fraccion_oferta": s[g] / total if total else 0.0,
            "poseedores": sum(1 for x in r.dotaciones if x[g] > 0),
            "en_objetivos": sum(1 for o in r.objetivos if g in o),
        }
        if g == r.perecedero:
            cierre = perecedero_en_cierre_c(s[g], r.n, r.medianoches)
            fila["oferta_cierre"] = float(cierre) / CENT
            fila["holgura_cierre"] = float(cierre / (d[g] * CENT)) - 1 if d[g] else None
        filas.append(fila)
    return filas


def factible(r: Reparto) -> bool:
    """Construye un reparto final en el que todos cumplen y lo verifica tras los derretidos.

    Cada jugador recibe exactamente lo que pide (en el perecedero, lo mínimo para
    seguir cumpliendo tras m noches) y el resto va al jugador 0. Luego se derrite.
    """
    s = oferta(r)
    final = [[0] * NUM_BIENES for _ in range(r.n)]  # centésimas
    for g in range(NUM_BIENES):
        disponible = s[g] * CENT
        for i, o in enumerate(r.objetivos):
            if g in o:
                q = o[g] * CENT
                if g == r.perecedero:
                    q = minimo_para_cubrir(q, r.medianoches)
                final[i][g] = q
                disponible -= q
        if disponible < 0:
            return False
        final[0][g] += disponible
    for i in range(r.n):
        final[i][r.perecedero] = tras_medianoches(final[i][r.perecedero], r.medianoches)
    return all(final[i][g] >= q * CENT for i, o in enumerate(r.objetivos) for g, q in o.items())


def poseedores_alta_min(n: int, p: Parametros) -> int:
    return ceil(p.poseedores_alta * n)


def validar(r: Reparto, p: Parametros) -> list[str]:
    """Restricciones duras (plan 3.3). Lista vacía = el reparto vale."""
    fallos = []
    if r.alta == r.perecedero:
        fallos.append("el bien de alta demanda es el perecedero")
    d, s = demanda(r), oferta(r)
    for i, o in enumerate(r.objetivos):
        if len(o) not in (2, 3) or sum(o.values()) != p.unidades or min(o.values()) < 1:
            fallos.append(f"objetivo {i} mal formado: {o}")
        for g, q in o.items():
            if r.dotaciones[i][g] >= q:
                fallos.append(f"jugador {i} empieza con el bien {g} de su objetivo cubierto")
            elif p.tenencia_encargo_max is not None and r.dotaciones[i][g] > q * p.tenencia_encargo_max:
                fallos.append(f"jugador {i} empieza con más de {p.tenencia_encargo_max} del bien {g} de su objetivo")
    for g in range(NUM_BIENES):
        if g == r.perecedero:
            if perecedero_en_cierre_c(s[g], r.n, r.medianoches) < (1 + p.holgura_perecedero) * d[g] * CENT:
                fallos.append(f"holgura del perecedero al cierre < {p.holgura_perecedero}")
        elif s[g] < (1 + p.holgura) * d[g]:
            fallos.append(f"holgura del bien {g} < {p.holgura}")
    if not factible(r):
        fallos.append("no factible")
    tamanos = [sum(x) for x in r.dotaciones]
    if max(tamanos) - min(tamanos) > p.desviacion_max:
        fallos.append(f"dotaciones desequilibradas: {min(tamanos)}-{max(tamanos)}")
    for i, x in enumerate(r.dotaciones):
        if min(x) < 0:
            fallos.append(f"jugador {i} con cantidad negativa")
        distintos = sum(1 for q in x if q > 0)
        if not p.bienes_min <= distintos <= p.bienes_max:
            fallos.append(f"jugador {i} con {distintos} bienes en la dotación")
        if x[r.alta] > p.tope_alta:
            fallos.append(f"jugador {i} supera el tope del bien de alta demanda")
    if sum(1 for x in r.dotaciones if x[r.alta] > 0) < poseedores_alta_min(r.n, p):
        fallos.append("pocos poseedores del bien de alta demanda")
    if pares(r)["fuertes"]:
        fallos.append("hay coincidencias dobles fuertes")
    return fallos

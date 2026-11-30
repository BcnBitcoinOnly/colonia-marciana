"""Informe del generador: holgura por bien, coincidencias frente a la línea base
y tamaño de las dotaciones (plan técnico 3.4 y 3.5)."""

import hashlib
import statistics
from collections import Counter

from ..dominio.escenario import Escenario
from . import diario, metricas, nucleo
from .modelo import Parametros, Reparto


def semilla_derivada(semilla: str, etiqueta: str) -> str:
    return hashlib.sha256(f"{semilla}:{etiqueta}".encode()).hexdigest()[:32]


def linea_base(n: int, perecedero: int, m: int, p: Parametros, semilla: str, k: int) -> list[float]:
    """Fracción de pares débiles del generador sin búsqueda local (pasos 1-6), en k semillas."""
    fr = []
    for x in range(k):
        r, _ = nucleo.construir(n, perecedero, m, p, semilla_derivada(semilla, f"base-{x}"))
        fr.append(metricas.pares(r)["fraccion_debiles"])
    return fr


def percentiles(xs: list[float]) -> dict:
    q = statistics.quantiles(xs, n=10, method="inclusive") if len(xs) > 1 else [xs[0]] * 9
    return {"p10": q[0], "p50": statistics.median(xs), "p90": q[8], "min": min(xs), "max": max(xs)}


def informe(r: Reparto, p: Parametros, base: list[float]) -> dict:
    tam = [sum(x) for x in r.dotaciones]
    distintos = [sum(1 for q in x if q > 0) for x in r.dotaciones]
    return {
        "n": r.n,
        "medianoches": r.medianoches,
        "alta": r.alta,
        "perecedero": r.perecedero,
        "bienes": metricas.holguras(r),
        "pares": metricas.pares(r),
        "linea_base": percentiles(base) | {"semillas": len(base)},
        "dotacion": {"min": min(tam), "max": max(tam), "media": sum(tam) / r.n,
                     "bienes_min": min(distintos), "bienes_max": max(distintos)},
        "objetivos": {"media_bienes": sum(len(o) for o in r.objetivos) / r.n},
        "fallos": metricas.validar(r, p),
    }


def texto(inf: dict, esc: Escenario) -> str:
    nombre = lambda g: esc.bienes[g].nombre
    lin = [f"N = {inf['n']}   medianoches m = {inf['medianoches']}   "
           f"alta demanda: {nombre(inf['alta'])}   perecedero: {nombre(inf['perecedero'])}",
           "",
           f"{'bien':<12}{'en obj.':>8}{'demanda':>9}{'oferta':>8}{'holgura':>9}{'% total':>9}{'poseed.':>9}"]
    for b in inf["bienes"]:
        h = f"{b['holgura'] * 100:.0f}%" if b["holgura"] is not None else "-"
        lin.append(f"{nombre(b['bien']):<12}{b['en_objetivos']:>8}{b['demanda']:>9}{b['oferta']:>8}"
                   f"{h:>9}{b['fraccion_oferta'] * 100:>8.1f}%{b['poseedores']:>9}")
        if "holgura_cierre" in b:
            lin.append(f"{'':<12}al cierre (cota inferior): {b['oferta_cierre']:.2f} unidades, "
                       f"holgura {b['holgura_cierre'] * 100:.1f}%")
    pr, lb, d = inf["pares"], inf["linea_base"], inf["dotacion"]
    lin += ["",
            f"pares: {pr['pares']}   fuertes: {pr['fuertes']}   débiles: {pr['debiles']} "
            f"({pr['fraccion_debiles'] * 100:.1f}%)   ponderada: {pr['ponderada']:.3f}",
            f"línea base sin búsqueda ({lb['semillas']} semillas), fracción de pares débiles: "
            f"p10 {lb['p10'] * 100:.1f}%  p50 {lb['p50'] * 100:.1f}%  p90 {lb['p90'] * 100:.1f}%  "
            f"min {lb['min'] * 100:.1f}%",
            f"dotación: {d['min']}-{d['max']} unidades (media {d['media']:.1f}), "
            f"{d['bienes_min']}-{d['bienes_max']} bienes por jugador",
            f"bienes por objetivo (media): {inf['objetivos']['media_bienes']:.2f}",
            "restricciones duras: " + ("todas cumplidas" if not inf["fallos"] else "; ".join(inf["fallos"]))]
    return "\n".join(lin)


# --- Juego real v2: generador diario (plan técnico §15.3, paso 8) ---------------------------------

def linea_base_diaria(n: int, perecedero: int, p: Parametros, semilla: str, k: int) -> list[float]:
    """Fracción de pares débiles del día 1 sin búsqueda local, en k semillas."""
    import random
    fr = []
    for x in range(k):
        rng = random.Random(int(semilla_derivada(semilla, f"base-diaria-{x}"), 16))
        alta = rng.choice([g for g in range(diario.NUM_BIENES) if g != perecedero])
        enc1 = diario.encargos_del_dia(n, p, perecedero, alta, rng, [0.0] * n)
        resto = diario.encargos_2_a_5(n, p, perecedero, alta, rng)
        inicial = diario.cantidad_inicial([enc1] + resto, p)
        try:
            dot = nucleo.dotaciones_iniciales(enc1, inicial, p, alta, rng)
        except nucleo.ErrorGenerador:
            continue
        fr.append(metricas.pares(Reparto(n, perecedero, alta, 0, enc1, dot, semilla))["fraccion_debiles"])
    return fr


def informe_diario(r: "diario.RepartoDiario", p: Parametros, sal: str, base: list[float]) -> dict:
    """Lo que ven los admins al cerrar la inscripción. NO incluye las noches con evento ni los
    encargos de nadie: son secretos y van comprometidos en el génesis."""
    tam = [sum(x) for x in r.dotaciones]
    distintos = [sum(1 for q in x if q > 0) for x in r.dotaciones]
    dias_alta = [sum(1 for d in range(1, r.dias) if r.alta in r.encargos[d][i]) for i in range(r.n)]
    bienes = []
    for b in range(diario.NUM_BIENES):
        dem = [r.demanda(d)[b] for d in range(r.dias)]
        bienes.append({"bien": b, "cantidad_inicial": r.cantidad_inicial[b], "demanda_por_dia": dem,
                       "holgura_min": r.cantidad_inicial[b] / max(dem) - 1 if max(dem) else None,
                       "poseedores": sum(1 for x in r.dotaciones if x[b] > 0)})
    return {
        "n": r.n, "dias": r.dias, "eventos": len(r.eventos), "alta": r.alta, "perecedero": r.perecedero,
        "bienes": bienes,
        "pares_dia1": metricas.pares(r.dia1()),
        "linea_base": (percentiles(base) | {"semillas": len(base)}) if base else None,
        "dotacion": {"min": min(tam), "max": max(tam), "media": sum(tam) / r.n,
                     "bienes_min": min(distintos), "bienes_max": max(distintos)},
        "rotacion_alta": dict(sorted(Counter(dias_alta).items())),
        "deficit_espera": {d + 1: diario.deficit_minimo(r, p, d) for d in range(1, r.dias)},
        "generacion": {k: v for k, v in r.stats.items() if k != "ultimo_fallo"},
        "fallos": diario.validar(r, p, sal),
    }


def texto_diario(inf: dict, esc: Escenario) -> str:
    nombre = lambda g: esc.bienes[g].nombre
    lin = [f"N = {inf['n']}   {inf['dias']} días, {inf['eventos']} eventos   "
           f"alta demanda: {nombre(inf['alta'])}   perecedero: {nombre(inf['perecedero'])}",
           "",
           f"{'bien':<12}{'inicial':>8}  {'demanda por día':<22}{'holgura mín.':>13}{'poseed.':>9}"]
    for b in inf["bienes"]:
        h = f"{b['holgura_min'] * 100:.0f}%" if b["holgura_min"] is not None else "-"
        dem = " ".join(f"{x:>3}" for x in b["demanda_por_dia"])
        lin.append(f"{nombre(b['bien']):<12}{b['cantidad_inicial']:>8}  {dem:<22}{h:>13}{b['poseedores']:>9}")
    pr, d = inf["pares_dia1"], inf["dotacion"]
    lin += ["",
            f"día 1, pares: {pr['pares']}   fuertes: {pr['fuertes']}   débiles: {pr['debiles']} "
            f"({pr['fraccion_debiles'] * 100:.1f}%)   ponderada: {pr['ponderada']:.3f}"]
    if inf["linea_base"]:
        lb = inf["linea_base"]
        lin.append(f"línea base sin búsqueda ({lb['semillas']} semillas), pares débiles del día 1: "
                   f"p10 {lb['p10'] * 100:.1f}%  p50 {lb['p50'] * 100:.1f}%  p90 {lb['p90'] * 100:.1f}%")
    rot = ", ".join(f"{k} días: {v}" for k, v in inf["rotacion_alta"].items())
    esp = ", ".join(f"día {k}: {v}" for k, v in inf["deficit_espera"].items())
    lin += [f"dotación: {d['min']}-{d['max']} unidades (media {d['media']:.1f}), "
            f"{d['bienes_min']}-{d['bienes_max']} bienes por jugador",
            f"jugadores que piden {nombre(inf['alta'])} los días 2-{inf['dias']}, por número de días: {rot}",
            f"esperar no basta, déficit mínimo frente a la cota (unidades): {esp}",
            f"generación: {inf['generacion']}",
            "restricciones duras: " + ("todas cumplidas" if not inf["fallos"] else "; ".join(inf["fallos"]))]
    return "\n".join(lin)

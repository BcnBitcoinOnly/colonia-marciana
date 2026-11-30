"""Parámetros y resultado del generador. Unidades enteras (no centésimas)."""

import tomllib
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path

CONFIG_DEFECTO = Path(__file__).resolve().parents[2] / "config" / "generador.toml"
# Juego v2 (D28, D37): la partida usa estos parámetros si partida.toml no dice otro generador.
CONFIG_DIARIO = Path(__file__).resolve().parents[2] / "config" / "generador-diario.toml"


@dataclass(frozen=True)
class Parametros:
    fraccion_alta: Fraction = Fraction(2, 3)
    fraccion_perecedero: Fraction = Fraction(1, 2)
    fraccion_resto: Fraction = Fraction(1, 3)
    unidades: int = 6
    repartos_2: tuple = ((3, 3), (2, 4))
    repartos_3: tuple = ((2, 2, 2), (1, 2, 3))
    holgura: Fraction = Fraction(3, 10)
    holgura_perecedero: Fraction = Fraction(3, 10)
    bienes_min: int = 3
    bienes_max: int = 4
    desviacion_max: int = 2
    poseedores_alta: Fraction = Fraction(1, 2)
    tope_alta: int = 4
    # Fracción máxima de cada bien del encargo que se puede tener al empezar (None: solo
    # «menos de lo que pide», D14.1). Con 1/4, a cada uno le falta al menos 3/4 de cada bien.
    tenencia_encargo_max: Fraction | None = None
    # Encargos diarios (juego real v2, D28 y plan §15.3). Solo los usa generador/diario.py.
    dias: int = 5                    # D36: 5 días, 4 noches
    eventos: int = 2                 # D31: eventos por partida, en noches distintas
    # «Esperar no basta» (§15.3, paso 6): cada día d >= 2, al menos un bien del encargo le
    # queda corto en este número de unidades frente a lo que puede tener sin comerciar.
    margen_espera: int = 1
    reinicios: int = 4
    pasos: int = 12000
    temperatura_inicial: float = 2.0
    peso_debil: float = 1.0
    peso_ponderada: float = 0.2
    penalizacion: float = 100.0

    def con(self, **cambios) -> "Parametros":
        return replace(self, **cambios)


def cargar_parametros(ruta: str | Path = CONFIG_DEFECTO) -> Parametros:
    with open(ruta, "rb") as f:
        d = tomllib.load(f)
    plano = {}
    for seccion in d.values():
        plano.update(seccion)
    fracciones = {"fraccion_alta", "fraccion_perecedero", "fraccion_resto",
                  "holgura", "holgura_perecedero", "poseedores_alta", "tenencia_encargo_max"}
    args = {}
    for k, v in plano.items():
        if k in fracciones:
            args[k] = Fraction(v)
        elif k in ("repartos_2", "repartos_3"):
            args[k] = tuple(tuple(r) for r in v)
        else:
            args[k] = v
    p = Parametros(**args)
    for r in p.repartos_2 + p.repartos_3:
        if sum(r) != p.unidades or min(r) < 1:
            raise ValueError(f"reparto {r} no suma {p.unidades} o tiene ceros")
    return p


@dataclass
class Reparto:
    n: int
    perecedero: int
    alta: int
    medianoches: int
    objetivos: list[dict[int, int]]  # por jugador: bien -> unidades
    dotaciones: list[list[int]]      # por jugador: 6 cantidades en unidades
    semilla: str
    oferta: list[int] = field(default_factory=list)   # total por bien
    demanda: list[int] = field(default_factory=list)

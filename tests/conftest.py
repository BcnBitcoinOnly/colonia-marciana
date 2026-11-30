from pathlib import Path

import pytest

from menger.dominio import escenario
from menger.generador.modelo import cargar_parametros

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def marte():
    return escenario.cargar(RAIZ / "escenarios" / "marte.toml")


@pytest.fixture(scope="session")
def aldea():
    return escenario.cargar(RAIZ / "escenarios" / "aldea.toml")


@pytest.fixture(scope="session")
def params():
    return cargar_parametros()

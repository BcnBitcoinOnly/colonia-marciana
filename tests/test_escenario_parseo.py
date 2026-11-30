import copy
import tomllib

import pytest

from menger.dominio import escenario, parseo, reglamento
from menger.dominio.escenario import ErrorEscenario
from menger.dominio.parseo import ErrorParseo
from conftest import RAIZ


def _crudo(nombre):
    with open(RAIZ / "escenarios" / f"{nombre}.toml", "rb") as f:
        return tomllib.load(f)


def test_escenarios_validos(marte, aldea):
    for e in (marte, aldea):
        assert len(e.bienes) == 6
        assert sum(b.perecedero for b in e.bienes) == 1
    assert marte.bienes[marte.perecedero].nombre == "Hielo"
    assert [b.inicial for b in marte.bienes] == list("HMFREP")


@pytest.mark.parametrize("romper,mensaje", [
    (lambda d: d["bienes"].pop(), "exactamente 6"),
    (lambda d: d["bienes"][1].update(perecedero=True), "exactamente un"),
    (lambda d: d["bienes"][0].update(perecedero=False), "exactamente un"),
    (lambda d: d["bienes"][2].update(nombre="Musgo", inicial="M"), "repetidos"),
    (lambda d: d["bienes"][2].update(nombre="Muérdago", inicial="M"), "iniciales repetidas"),
    (lambda d: d["bienes"][2].update(inicial="X"), "primera letra"),
    (lambda d: d["textos"].pop("deterioro"), "faltan textos"),
    (lambda d: d["textos"].update(perecedero_articulo="los"), "perecedero_articulo"),
])
def test_escenarios_invalidos(romper, mensaje):
    d = copy.deepcopy(_crudo("marte"))
    romper(d)
    with pytest.raises(ErrorEscenario, match=mensaje):
        escenario.desde_dict(d)


@pytest.mark.parametrize("texto,esperado", [
    ("hielo", 0), ("Hielo", 0), ("HIELO", 0), ("h", 0), ("H", 0),
    ("poliuretano", 5), ("p", 5), ("Regolito", 3), ("x", None), ("hiel", None),
])
def test_resolver_bien(marte, texto, esperado):
    assert marte.resolver(texto) == esperado


def test_resolver_ignora_tildes(marte):
    assert marte.resolver("Hiélo") == 0


def test_ofrecer_basico(marte):
    o = parseo.parsear_ofrecer("2 hielo por 1 musgo", marte)
    assert (o.da_bien, o.da_cant, o.pide_bien, o.pide_cant, o.destinatario) == (0, 200, 1, 100, None)


def test_ofrecer_iniciales_decimales_y_destinatario(marte):
    o = parseo.parsear_ofrecer("1,5 H POR 3 f @Ana_22", marte)
    assert (o.da_bien, o.da_cant, o.pide_bien, o.pide_cant, o.destinatario) == (0, 150, 2, 300, "ana_22")
    o = parseo.parsear_ofrecer("1 musgo por 0.25 hielo", marte)
    assert o.pide_cant == 25


@pytest.mark.parametrize("args", [
    "", "2 hielo 1 musgo", "2 hielo por 1", "2 hielo por 1 musgo @ana extra",
    "1,5 musgo por 1 hielo",      # decimales solo en el perecedero
    "2 hielo por 1 hielo",        # mismo bien
    "2 oro por 1 musgo",          # bien desconocido
    "2 hielo por 1 musgo ana",    # sin @
    "2 hielo y 1 musgo por 1 fibra",  # sin cestas
])
def test_ofrecer_rechaza(marte, args):
    with pytest.raises(ErrorParseo):
        parseo.parsear_ofrecer(args, marte)


def test_dar(marte):
    d = parseo.parsear_dar("@ana 1 fibra", marte)
    assert (d.destinatario, d.bien, d.cant) == ("ana", 2, 100)
    assert parseo.parsear_dar("@Ana 0,5 h", marte).cant == 50


@pytest.mark.parametrize("args", ["", "ana 1 fibra", "@ana fibra 1", "@ana 1,5 fibra", "@ana 1"])
def test_dar_rechaza(marte, args):
    with pytest.raises(ErrorParseo):
        parseo.parsear_dar(args, marte)


def test_cancelar():
    assert parseo.parsear_cancelar(" 17 ") == 17
    assert parseo.parsear_cancelar("#3") == 3
    for mal in ("", "0", "-1", "abc", "1,5", "²"):
        with pytest.raises(ErrorParseo):
            parseo.parsear_cancelar(mal)


def test_reglamento_marte_reproduce_el_borrador(marte):
    """La plantilla rellenada con Marte es exactamente el texto aprobado (D10)."""
    borrador = (RAIZ / "docs" / "reglamento-borrador.md").read_text(encoding="utf-8")
    cuerpo = borrador[borrador.index("**Bienvenido"):]
    assert reglamento.renderizar(marte, bounty="3.000", dias_comercio="5") == cuerpo   # D15: 2 a 6 nov.


def test_reglamento_aldea_sin_restos_de_marte(aldea):
    t = reglamento.renderizar(aldea)
    for palabra in ("Hielo", "hielo", "Marte", "colono", "suministro", "sublima", "{", "}"):
        assert palabra not in t
    assert "La Leche se agria." in t and "el 10% de la Leche" in t


def test_ajuste(marte):
    a = parseo.parsear_ajuste("@Ana +1 fibra error de reparto", marte)
    assert (a.destinatario, a.bien, a.cant, a.motivo) == ("ana", 2, 100, "error de reparto")
    assert parseo.parsear_ajuste("@ana -0,5 h derretido mal", marte).cant == -50
    for mal in ("@ana 1 fibra motivo", "@ana +1 fibra", "ana +1 fibra x", "@ana +1,5 fibra x"):
        with pytest.raises(ErrorParseo):
            parseo.parsear_ajuste(mal, marte)

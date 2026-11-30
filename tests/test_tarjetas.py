"""Tarjetas de inscripción (herramientas/tarjetas.py): QR al enlace directo y nada de «Menger» (D21)."""

import runpy

import segno

from menger.telegram import rutas
from conftest import RAIZ

T = runpy.run_path(str(RAIZ / "herramientas" / "tarjetas.py"))


def test_lee_la_respuesta_de_codigos_tal_cual():
    texto = "\n".join(r.texto for r in rutas._codigos(["A1B2C3D4", "0F0F0F0F"], "colono_bot"))
    assert T["codigos"](texto) == ["A1B2C3D4", "0F0F0F0F"]
    assert T["codigos"]("a1b2c3d4 A1B2C3D4 NOEXISTE") == ["A1B2C3D4"]


def test_qr_al_enlace_directo_y_hojas(tmp_path):
    lista = [f"{i:08X}" for i in range(9)]
    salida = tmp_path / "t.html"
    assert T["main"]([*lista, "--bot", "@colono_bot", "--hasta", "domingo 8", "-o", str(salida)]) == 0
    h = salida.read_text(encoding="utf-8")
    assert h.count('class="tarjeta"') == 9 and h.count('class="hoja"') == 2
    qr = segno.make("https://t.me/colono_bot?start=00000008", error="m").svg_inline(scale=4, border=2)
    assert qr in h and "/start 00000008" in h and "hasta el domingo 8" in h
    assert "menger" not in h.lower()


def test_sin_codigos_falla(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("nada"))
    assert T["main"](["--bot", "b", "-o", str(tmp_path / "t.html")]) == 2

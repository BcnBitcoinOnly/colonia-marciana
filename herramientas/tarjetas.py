"""Tarjetas de inscripción para imprimir: una por código, con QR al enlace directo del bot.

    .venv/bin/python herramientas/tarjetas.py --bot mi_bot --hasta "domingo 8 a las 23:59" \
        -o data/tarjetas.html < codigos.txt

Lee los códigos de la entrada (vale pegar tal cual la respuesta de /codigos) o de los
argumentos. Escanear el QR abre el bot con «/start CODIGO» listo: basta pulsar «Iniciar».
Sale un HTML en A4, ocho tarjetas por hoja; se imprime desde el navegador. Nada de «Menger»
(D21): el título es genérico y se puede cambiar con --titulo.
"""

import argparse
import html
import re
import sys
from pathlib import Path

import segno

CODIGO = re.compile(r"\b[0-9A-F]{8}\b")   # crear_codigos: token_hex(4) en mayúsculas
POR_HOJA = 8

CSS = """
@page { size: A4; margin: 10mm; }
body { margin: 0; font-family: system-ui, sans-serif; color: #000; background: #fff; }
.hoja { display: grid; grid-template-columns: 1fr 1fr; grid-auto-rows: 69mm; break-after: page; }
.tarjeta { border: 1px dashed #999; padding: 5mm; display: flex; gap: 5mm; align-items: center; }
.tarjeta svg { width: 38mm; height: 38mm; flex: none; }
h1 { font-size: 13pt; margin: 0 0 2mm; }
p { font-size: 9pt; margin: 0 0 1.5mm; line-height: 1.3; }
.codigo { font: bold 15pt ui-monospace, monospace; letter-spacing: 1px; margin: 2mm 0; }
"""


def codigos(texto: str) -> list[str]:
    """Los códigos en el orden en que aparecen, sin repetir (en /codigos salen dos veces por línea)."""
    return list(dict.fromkeys(CODIGO.findall(texto.upper())))


def tarjeta(c: str, bot: str, titulo: str, hasta: str | None) -> str:
    qr = segno.make(f"https://t.me/{bot}?start={c}", error="m").svg_inline(scale=4, border=2)
    plazo = f"<p>Inscripción hasta el {html.escape(hasta)}.</p>" if hasta else ""
    return (f'<div class="tarjeta">{qr}<div>'
            f"<h1>{html.escape(titulo)}</h1>"
            "<p>Escanea el código con la cámara y pulsa <b>Iniciar</b> en Telegram.</p>"
            f'<p>O escribe en privado a @{html.escape(bot)}:</p>'
            f'<div class="codigo">/start {c}</div>'
            "<p>Necesitas un @usuario de Telegram. El código sirve una sola vez.</p>"
            f"{plazo}</div></div>")


def pagina(lista: list[str], bot: str, titulo: str, hasta: str | None) -> str:
    hojas = []
    for i in range(0, len(lista), POR_HOJA):
        hojas.append('<div class="hoja">'
                     + "".join(tarjeta(c, bot, titulo, hasta) for c in lista[i:i + POR_HOJA]) + "</div>")
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8">'
            f"<title>{html.escape(titulo)}</title><style>{CSS}</style></head>"
            f"<body>{''.join(hojas)}</body></html>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tarjetas")
    ap.add_argument("codigos", nargs="*", help="códigos; si no hay, se leen de la entrada")
    ap.add_argument("--bot", required=True, help="@usuario del bot, sin la arroba")
    ap.add_argument("--hasta", help="fin de la inscripción, tal como se lee: «domingo 8 a las 23:59»")
    ap.add_argument("--titulo", default="Juego de trueque")
    ap.add_argument("-o", "--salida", required=True, help="fichero HTML")
    a = ap.parse_args(argv)
    lista = codigos(" ".join(a.codigos) if a.codigos else sys.stdin.read())
    if not lista:
        print("error: no hay ningún código", file=sys.stderr)
        return 2
    Path(a.salida).write_text(pagina(lista, a.bot.lstrip("@"), a.titulo, a.hasta), encoding="utf-8")
    print(f"{len(lista)} tarjetas en {a.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

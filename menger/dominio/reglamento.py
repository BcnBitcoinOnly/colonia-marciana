"""Reglamento como plantilla rellenada con el escenario (D12)."""

import html
import re
from pathlib import Path

from .derretido import TASA_PCT
from .escenario import Escenario

PLANTILLA = Path(__file__).resolve().parents[2] / "plantillas" / "reglamento.md"
PLANTILLA_APP = Path(__file__).resolve().parents[2] / "plantillas" / "reglamento-app.md"   # D20, D22
# El reglamento va en dos mensajes fijados (decisión de diseño, 2026-10-10): entero no cabe en los 4096
# caracteres de Telegram sin recortar texto aprobado (D10). La plantilla marca el corte con esta línea.
CORTE = "<!-- mensaje 2 -->"


def _lista(nombres: list[str]) -> str:
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def parrafo_noche(esc: Escenario, eventos: bool = True) -> str:
    """«Por la noche» (D29-D31): reposición y sucesos, sin decir cuántos (D40 c)."""
    lugar, bien = esc.textos["lugar"], esc.textos.get("bien", "bien")
    t = (f"\n\n**Por la noche.** Después de las entregas, {lugar} repone lo consumido o perdido y lo reparte "
         "de forma equitativa.")
    if eventos:
        # D40 c: sin el número de eventos, que va comprometido en la génesis y se comprueba con la sal.
        t += (f" Y algunas noches hay una plaga o una buena cosecha de un {bien}: es azar fijado desde el arranque, "
              "comprobable al final, y se anuncia en el Registro.")
    return t


def parrafo_premio(bounty: str) -> str:
    """D34 y D38 a: un bote, un ganador, una papeleta por día cumplido y el bloque fijado al arrancar."""
    if bounty.strip().replace(".", "") in ("", "0"):
        return "Esta partida no tiene premio: se juega por la clasificación."
    return (f"**Premio: {bounty} sats para una sola persona, por sorteo**, con una papeleta por cada día "
            "cumplido. Lo decide un bloque de Bitcoin fijado al arrancar, así que nadie, ni el organizador, sabe "
            "antes quién gana. Se sortea en la charla, y no hace falta ir para ganar.")


def valores(esc: Escenario, **fechas: str) -> dict:
    t = esc.textos
    per = esc.bienes[esc.perecedero].nombre
    art = t["perecedero_articulo"]
    otros = [esc.bienes[i].nombre.lower() for i in esc.no_perecederos]
    v = {
        "bienvenida": t["bienvenida"],
        "En_lugar": f"En {t['lugar']}",
        "bienes_colectivo": t["bienes_colectivo"],
        "jugador": t["jugador"],
        "deterioro": t["deterioro"],
        "lista_bienes": _lista([b.nombre for b in esc.bienes]),
        "lista_iniciales": ", ".join(b.inicial for b in esc.bienes),
        "El_perecedero": f"{art.capitalize()} {per}",
        "del_perecedero": f"del {per}" if art == "el" else f"de la {per}",
        "tasa": str(TASA_PCT),
        "ejemplo_perecedero": per.lower(),
        "ejemplo_bien1": otros[0],
        "ejemplo_bien2": otros[1],
        "fecha_inscripcion": "[fecha]",
        "fecha_arranque": "[fecha]",
        "fecha_cierre": "[fecha y hora]",
        "fecha_charla": "[fecha]",
        "bounty": "[importe]",
        "dias_comercio": "[n]",
        "unidades": "12",
        "hora_cierre": "22:00",
        "texto_noche": parrafo_noche(esc),
        "texto_abiertas": "puedes tener varias abiertas a la vez.",
    }
    v.update(fechas)
    v.setdefault("texto_premio", parrafo_premio(v["bounty"]))
    return v


def partes(esc: Escenario, plantilla: str | None = None, **fechas: str) -> list[str]:
    """Los dos mensajes del reglamento, en orden: se publican y se fijan los dos."""
    if plantilla is None:
        plantilla = PLANTILLA.read_text(encoding="utf-8")
    texto = plantilla.format_map(valores(esc, **fechas))
    return [p.strip("\n") for p in texto.split(CORTE)]


def renderizar(esc: Escenario, plantilla: str | None = None, **fechas: str) -> str:
    """El reglamento entero, sin la marca del corte (borrador, /reglamento y pruebas)."""
    return "\n\n".join(partes(esc, plantilla, **fechas))


def a_html(texto: str) -> str:
    """Markdown mínimo del reglamento a HTML de Telegram (parse_mode HTML).

    Telegram no entiende «**» ni «##»: negrita, código y títulos pasan a <b> y <code>.
    Todo lo demás se escapa («<cantidad>» se ve tal cual).
    """
    lineas = []
    for linea in texto.split("\n"):
        titulo = linea.startswith("## ")
        t = html.escape(linea[3:] if titulo else linea, quote=False)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
        lineas.append(f"<b>{t}</b>" if titulo else t)
    return "\n".join(lineas)

"""Textos que el bot envía. Sin emojis. Cantidades con coma (D14.5)."""

from ..dominio import reglamento
from ..dominio.cantidades import formatear
from ..dominio.escenario import Escenario


def _bien(esc: Escenario, inicial: str) -> str:
    return next(b.nombre for b in esc.bienes if b.inicial == inicial)


def cantidad(esc: Escenario, c: int, inicial: str) -> str:
    return f"{formatear(c)} {_bien(esc, inicial)}"


def oferta(esc, o, autor: str, dest: str | None) -> str:
    t = (f"Oferta #{o['id']}: @{autor} da {cantidad(esc, o['da_cant_c'], o['da_bien'])} "
         f"por {cantidad(esc, o['pide_cant_c'], o['pide_bien'])}")
    return t + (f" (solo para @{dest})" if dest else "")


ESTADOS_OFERTA = {
    "aceptada": "aceptada",
    "cancelada": "retirada por su autor",
    "caducada": "caducada a medianoche",
    "fallida": "cerrada: el autor ya no tenía saldo",
}


def oferta_cerrada(texto_oferta: str, estado: str, por: str | None = None) -> str:
    fin = ESTADOS_OFERTA[estado] + (f" por @{por}" if por else "")
    return f"{texto_oferta}. [{fin}]"


def registro_intercambio(esc, op, autor, aceptante, o) -> str:
    return (f"Operación {op}: @{autor} da {cantidad(esc, o['da_cant_c'], o['da_bien'])} a @{aceptante} "
            f"a cambio de {cantidad(esc, o['pide_cant_c'], o['pide_bien'])} (oferta #{o['id']}).")


def registro_transferencia(esc, op, de, a, c, bien) -> str:
    return f"Operación {op}: @{de} da {cantidad(esc, c, bien)} a @{a}, sin contrapartida."


def registro_ajuste(esc, op, usuario, c, bien, motivo) -> str:
    signo = "+" if c > 0 else "-"
    return f"Operación {op}: ajuste del organizador, {signo}{cantidad(esc, abs(c), bien)} a @{usuario}. Motivo: {motivo}"


def plural(n: int, singular: str, plural_: str) -> str:
    return f"{n} {singular if n == 1 else plural_}"


def inventario(esc, saldos: dict[str, int], encargo: dict[str, int] | None = None) -> str:
    """Con encargo, cada bien del encargo lleva su progreso (lista de mejoras de uso, 1)."""
    encargo = encargo or {}
    lineas = []
    for b in esc.bienes:
        tengo, pide = saldos.get(b.inicial, 0), encargo.get(b.inicial)
        if tengo <= 0 and pide is None:
            continue
        linea = f"- {cantidad(esc, tengo, b.inicial)}"
        if pide is not None:
            falta = pide - tengo
            linea += (f" de {formatear(pide)} del encargo de hoy: "
                      + (f"te falta {formatear(falta)}" if falta > 0 else "cumplido"))
        lineas.append(linea)
    return "Tu inventario:\n" + ("\n".join(lineas) if lineas else "(vacío)")


def _y(partes: list[str]) -> str:
    """«a, b y c»."""
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


def lista_encargo(esc, enc: dict[str, int]) -> str:
    """«4 Tinte, 4 Cuerda y 4 Semillas», en el orden del escenario."""
    return _y([cantidad(esc, enc[b.inicial], b.inicial) for b in esc.bienes if b.inicial in enc])


def cuando_se_entrega(dia: int, dias: int, hora_cierre: str) -> str:
    """D28 y D36: a medianoche; el último día, en el cierre."""
    return "a medianoche" if dia < dias else f"al cierre, a las {hora_cierre}"


def aviso_tarde(esc, dia: int, dias: int, falta: dict[str, int], hora_cierre: str) -> str:
    """D42: a las 20:00, solo a quien no tiene completo el encargo del día y solo con lo suyo."""
    verbo = "falta" if len(falta) == 1 and max(falta.values()) <= 100 else "faltan"   # «te falta 1», «te faltan 2»
    return (f"Son las 20:00 y todavía no tienes completo el encargo de hoy: te {verbo} {lista_encargo(esc, falta)}. "
            f"Se entrega {cuando_se_entrega(dia, dias, hora_cierre)}, todo o nada. Lo tienes en /encargo.")


def encargo_del_dia(dia: int, dias: int, narrado: str, hora_cierre: str) -> str:
    """El mensaje de la mañana (D32, D39): día, el pedido narrado y la regla de la entrega."""
    cuando = cuando_se_entrega(dia, dias, hora_cierre)
    return (f"Día {dia} de {dias}. {narrado}\n"
            f"Si lo tienes completo {cuando}, se entrega y cuenta como día cumplido; si no, "
            "no se toca nada. Lo tienes en /encargo.")


def encargo(esc, dia: int, dias: int, enc: dict[str, int], saldos: dict[str, int], hora_cierre: str,
            cerrada: bool = False) -> str:
    """/encargo: el encargo vigente con lo que falta de cada bien (D28)."""
    cab = (f"Tu último encargo (día {dia} de {dias}); la partida ha terminado:" if cerrada else
           f"Tu encargo de hoy (día {dia} de {dias}, secreto). Se entrega "
           f"{cuando_se_entrega(dia, dias, hora_cierre)}, todo o nada:")
    lineas = []
    for b in esc.bienes:
        if b.inicial not in enc:
            continue
        pide, tengo = enc[b.inicial], saldos.get(b.inicial, 0)
        falta = pide - tengo
        lineas.append(f"- {cantidad(esc, pide, b.inicial)}: tienes {formatear(max(tengo, 0))}, "
                      + (f"te falta {formatear(falta)}" if falta > 0 else "cubierto"))
    return cab + "\n" + "\n".join(lineas)


def anuncio_evento(esc, n: int, motivo: str, inicial: str) -> str:
    """D30: plaga o cosecha, anunciada en el Registro. La cosecha que sustituye a una plaga
    imposible (D38 b) se anuncia como cualquier cosecha; el libro guarda su motivo."""
    bien = _bien(esc, inicial)
    if motivo == "plaga":
        return f"Noche {n}: plaga en {bien}. Cada uno pierde un tercio de su {bien}."
    return f"Noche {n}: buena cosecha de {bien}. Cada uno recibe 1 {bien}."


def resumen_noche(esc, n: int, eventos, dias_cumplidos: int, falto: dict[str, tuple[int, int]] | None = None) -> str:
    """Lo de la noche n para un jugador (por privado): entrega, deterioro, reposición y evento.
    falto (D43): inicial -> (tenía, pedía) de lo que le faltó, si no entregó."""
    por_tipo: dict[str, list] = {}
    for e in eventos:
        por_tipo.setdefault(e["tipo"], []).append(e)
    if "ENTREGA" in por_tipo:
        primera = "has entregado tu encargo del día. Día cumplido."
    else:
        primera = "no tenías completo tu encargo del día: no se ha entregado nada."
        if falto:
            orden = [b.inicial for b in esc.bienes if b.inicial in falto]
            faltas = lista_encargo(esc, {b: falto[b][1] - falto[b][0] for b in orden})
            tenias = _y([f"{formatear(max(falto[b][0], 0))} de {cantidad(esc, falto[b][1], b)}" for b in orden])
            primera += f" Te faltaron {faltas} (tenías {tenias})."
    lineas = [f"Noche {n}: " + primera]
    for e in por_tipo.get("DERRETIDO", []):
        lineas.append(f"Tu {_bien(esc, e['bien'])} {esc.textos['deterioro']}: pierdes {cantidad(esc, e['cantidad_c'], e['bien'])}.")
    rep = {}
    for e in por_tipo.get("REPOSICION", []):
        rep[e["bien"]] = rep.get(e["bien"], 0) + e["cantidad_c"]
    if rep:
        lugar = esc.textos["lugar"]
        lineas.append(f"{lugar[0].upper() + lugar[1:]} repone lo consumido o perdido y te toca: "
                      + lista_encargo(esc, rep) + ".")
    for e in por_tipo.get("EVENTO", []):
        c = cantidad(esc, e["cantidad_c"], e["bien"])
        lineas.append(f"Plaga: pierdes {c}." if e["motivo"] == "plaga" else f"Buena cosecha: recibes {c}.")
    lineas.append(f"Llevas {plural(dias_cumplidos, 'día cumplido', 'días cumplidos')} de {n}.")
    return "\n".join(lineas)


def clasificacion(filas: list[dict], n: int, dias: int, final: bool = False) -> str:
    """D35 y D38 c: por días cumplidos, empates en el mismo puesto, la racha como distintivo
    (desde 2 días seguidos) y sin nombrar a quien no ha cumplido ninguno."""
    con = [f for f in filas if f["dias"] > 0]
    cab = (f"Partida cerrada. Clasificación final (días cumplidos de {dias}):" if final else
           f"Clasificación tras el día {n} (días cumplidos):")
    if not con:
        return cab + " nadie ha cumplido todavía ningún encargo."
    grupos: dict[int, list[str]] = {}
    for f in con:
        nombre = f"@{f['usuario']}" + (f" (racha de {f['racha']} días)" if f["racha"] >= 2 else "")
        grupos.setdefault(f["dias"], []).append(nombre)
    return cab + "\n" + "\n".join(f"- {plural(k, 'día', 'días')}: {', '.join(v)}"
                                   for k, v in sorted(grupos.items(), reverse=True))


def cierre_privado(dias_cumplidos: int, dias: int, entrego_ultimo: bool, num: int) -> str:
    """Con el número de jugador, que ordena las papeletas: cada uno se encuentra en la lista del sorteo."""
    return ("Cierre: " + ("has entregado tu último encargo. " if entrego_ultimo else
                          "no tenías completo tu último encargo. ")
            + f"Has cumplido {dias_cumplidos} de {dias} días: "
            + (f"tienes {plural(dias_cumplidos, 'papeleta', 'papeletas')} para el sorteo." if dias_cumplidos else
               "no tienes papeletas para el sorteo.")
            + f" Tu número de jugador es {num}.")


def papeletas(filas: list[dict], bloque: int | None) -> str:
    """D34: una papeleta por día cumplido. Lo publica el cierre en el Registro, por número de
    jugador: el mismo orden que papeletas.csv y que el sorteo."""
    con = sorted((f for f in filas if f["dias"] > 0), key=lambda f: f["num"])
    if not con:
        return "Nadie ha cumplido ningún día: no hay sorteo."
    total = sum(f["dias"] for f in con)
    t = ("Papeletas del sorteo, una por día cumplido, en el orden del sorteo (por número de jugador):\n"
         + "\n".join(f"- n.º {f['num']} @{f['usuario']}: {plural(f['dias'], 'papeleta', 'papeletas')}" for f in con)
         + f"\nTotal: {total}.")
    if bloque is not None:
        t += f" El ganador sale del bloque de Bitcoin de altura {bloque}, comprometida en el génesis."
    return t


def arranque(genesis: str, bloque: int | None) -> str:
    """El hash de génesis va el último: es lo que copian los testigos."""
    sorteo = f"El sorteo usará el bloque de Bitcoin de altura {bloque}. " if bloque is not None else ""
    return f"Arranca la partida. {sorteo}Hash de génesis: {genesis}"


def reglamento_noche(esc, eventos: int, noches: int) -> str:
    """Párrafo del reglamento sobre la noche (D29-D31, D40 c); el texto vive en dominio.reglamento."""
    return reglamento.parrafo_noche(esc, bool(eventos))


CONSEJO_FIJAR = ("Consejo: fija arriba el chat con el bot y el grupo (mantén pulsado el chat y elige Fijar) "
                 "para tenerlos a mano mientras juegas.")

# D17. {enlace} lo pone el despachador: el enlace se crea en Telegram la primera vez.
ENLACE_GRUPO = ("Este es el grupo de la partida: {enlace}\n"
                "Pulsa el enlace y pide entrar: el bot deja pasar solo a los inscritos.")


def resumen_dia(n: int, ops: int, activos: int) -> str:
    return f"Resumen del día {n}: {plural(ops, 'operación', 'operaciones')}, " \
           f"{plural(activos, 'jugador activo', 'jugadores activos')}."


# D44: el ejemplo de /ofrecer no es 1 a 1 (en el piloto D las 9 operaciones lo fueron).
EJEMPLO_OFRECER = "/ofrecer 2 {da} por 3 {pide}"


def ejemplo_oferta(da: str, pide: str) -> str:
    return ("Para empezar, escribe en el tema Mercado, por ejemplo: "
            + EJEMPLO_OFRECER.format(da=da.lower(), pide=pide.lower()) + "\n"
            "O escribe solo /ofrecer y te guío con botones.")


INSCRITO = ("Inscripción hecha. Recibirás tu inventario y tu primer encargo al arrancar la partida.\n\n"
            + CONSEJO_FIJAR)

# D48: /start sin código.
SOLICITUD_ENVIADA = ("Solicitud enviada. Te escribo aquí en cuanto el organizador la apruebe.\n"
                     "Si tienes un código, escribe /start TUCODIGO y entras al momento.")
SOLICITUD_PENDIENTE = "Tu solicitud ya está enviada. Te escribo aquí en cuanto el organizador la revise."
SOLICITUD_RECHAZADA = ("El organizador no ha aprobado tu solicitud. Si crees que es un error, "
                       "pídele un código al organizador.")
SOLICITUD_CADUCADA = "La inscripción se ha cerrado antes de que se revisara tu solicitud."
ORGANIZADOR_START = ("Eres el organizador. Tus comandos están en el menú al escribir /: /estado, /pendientes, "
                     "/codigos N, /cerrar_inscripcion…\n"
                     "Las solicitudes sin código te llegan aquí con Aprobar y Rechazar.")

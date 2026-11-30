"""GET /api/estado (contrato v2.0, sección 4): lo propio y lo público, nada más.

Solo lee del dominio: no contiene reglas de juego. Las reglas de diseño del contrato
(sección 0) se cumplen no ofreciendo los datos: ni inventarios ni encargos ajenos, ni
agregados, y las ofertas abiertas siempre por id, sin filtros. Del juego v2 (D28-D40): solo el
encargo de hoy (nunca los de días futuros), los días cumplidos de cada uno tal como los
publica el Registro y nada del plan de eventos (D40 c: ni cuántos hay).
"""

import re
from datetime import datetime, timedelta

from ..almacen.db import iso
from ..dominio import calendario, derretido

VERSION = 2
TEXTOS_ESCENARIO = ("lugar", "jugador", "jugadores", "bienes_colectivo", "deterioro")


def premio_sats(bounty: str) -> int | None:
    """«3.000» -> 3000, «0» -> 0; un marcador como «[importe]» -> None."""
    t = bounty.strip().replace(".", "")
    return int(t) if re.fullmatch(r"[0-9]+", t) else None


def _calendario(juego, ahora: datetime) -> dict:
    p = juego.partida()
    estado, m = p["estado"], p["medianoches"]
    pasadas = juego.conn.execute("SELECT COUNT(*) FROM tareas WHERE nombre = 'medianoche'").fetchone()[0]
    a = juego.cfg.arranque.astimezone(calendario.ZONA).date()
    proxima = None
    if estado in ("en_juego", "pausada") and pasadas < m:     # en pausa el deterioro sigue (D14)
        proxima = iso(calendario.medianoche(a + timedelta(days=pasadas + 1)))
    if estado in ("inscripcion", "generada", "plan_b"):
        dia = 0
    elif estado == "cerrada":
        dia = juego.dias_totales
    else:
        dia = min(max(juego._dia(ahora), 1), juego.dias_totales)
    ultima = (calendario.medianoche(a + timedelta(days=pasadas)) if pasadas else juego.cfg.arranque)
    return {"estado": estado, "dia": dia, "dias_totales": juego.dias_totales, "medianoches_pasadas": pasadas,
            "medianoches_totales": m, "proxima_medianoche": proxima, "ultima_medianoche": iso(ultima)}


def _cant(bien: str, c: int) -> dict:
    return {"bien": bien, "cantidad_c": c}


def dias_cerrados(juego) -> int:
    """Días cuya entrega ya se ha hecho: las medianoches hechas, más el día 5 tras el cierre."""
    if juego.partida()["estado"] == "cerrada":
        return juego.dias_totales
    return juego.conn.execute("SELECT COUNT(*) FROM tareas WHERE nombre = 'medianoche'").fetchone()[0]


def clasificacion(juego, hasta_dia: int) -> dict:
    """La misma que publica el Registro (D35, D38 c, D40 b): grupos por días cumplidos, de más a
    menos, sin puesto; solo quien ha cumplido alguno; la racha solo desde 2 días seguidos."""
    grupos: dict[int, list[dict]] = {}
    if hasta_dia:
        for f in juego.clasificacion(hasta_dia):
            if f["dias"] > 0:
                grupos.setdefault(f["dias"], []).append(
                    {"usuario": f["usuario"], "racha": f["racha"] if f["racha"] >= 2 else None})
    return {"tras_dia": hasta_dia,
            "grupos": [{"dias": k, "jugadores": v} for k, v in sorted(grupos.items(), reverse=True)]}


# El libro distingue la cosecha que sustituye a una plaga imposible (D38 b) para auditarla; para
# los jugadores es una cosecha, como la anuncia el Registro.
TIPO_PUBLICO = {"plaga": "plaga", "cosecha": "cosecha", "cosecha-por-guarda": "cosecha"}


def _registro(juego, desde: int | None) -> list[dict]:
    filas = juego.conn.execute(
        "SELECT p.numero, e.* FROM publicadas p JOIN eventos e ON e.operacion_id = p.operacion_id"
        " WHERE p.numero > ? ORDER BY p.numero, e.id", (desde or 0,)).fetchall()
    por_numero: dict[int, list] = {}
    for f in filas:
        por_numero.setdefault(f["numero"], []).append(f)
    out = []
    for numero, evs in por_numero.items():
        e0 = evs[0]
        r = {"numero": numero, "ts": e0["ts"], "tipo": e0["tipo"], "oferta_id": None}
        if e0["tipo"] == "INTERCAMBIO":
            autor = juego.conn.execute("SELECT autor FROM ofertas WHERE id = ?", (e0["oferta_id"],)).fetchone()[0]
            da = next(e for e in evs if e["de"] == autor)        # lo que entrega el autor
            recibe = next(e for e in evs if e["a"] == autor)     # lo que recibe a cambio
            r.update(de=da["username_de"], a=da["username_a"], da=_cant(da["bien"], da["cantidad_c"]),
                     recibe=_cant(recibe["bien"], recibe["cantidad_c"]), oferta_id=e0["oferta_id"])
        elif e0["tipo"] == "TRANSFERENCIA":
            r.update(de=e0["username_de"], a=e0["username_a"], da=_cant(e0["bien"], e0["cantidad_c"]), recibe=None)
        else:   # AJUSTE: de null, a quien se ajusta, cantidad con signo
            negativo = e0["a"] is None
            r.update(de=None, a=e0["username_de"] if negativo else e0["username_a"],
                     da=_cant(e0["bien"], -e0["cantidad_c"] if negativo else e0["cantidad_c"]), recibe=None,
                     motivo=e0["motivo"])
        out.append(r)
    return out


def estado(juego, jugador, registro_desde: int | None = None) -> dict:
    """La respuesta de GET /api/estado para `jugador` (fila de jugadores ya verificada)."""
    ahora = juego.reloj()
    cal = _calendario(juego, ahora)
    esc, cfg, yo = juego.esc, juego.cfg, jugador["tg_id"]
    p = juego.partida()
    orden = {b.inicial: i for i, b in enumerate(esc.bienes)}
    per = esc.bienes[esc.perecedero].inicial
    reparto = cal["estado"] not in ("inscripcion", "generada", "plan_b")

    inventario = []
    if reparto:
        for b, c in sorted(juego.saldos(yo).items(), key=lambda x: orden[x[0]]):
            if c <= 0:
                continue
            fila = _cant(b, c)
            if b == per and cal["proxima_medianoche"] is not None:
                fila["tras_medianoche_c"] = c - derretido.perdida(c)
            inventario.append(fila)
    # D28 y D39: solo el encargo vigente (el del día cuya entrega viene), nunca uno futuro.
    # D40-bis (2026-10-10): con la partida cerrada no hay encargo; el resultado va en «cierre».
    encargo = None
    if reparto and cal["estado"] != "cerrada":
        d = juego.dia_de_encargo()
        encargo = {"dia": d, "entrega": "cierre" if d == juego.dias_totales else "medianoche",
                   "bienes": [_cant(b, c) for b, c in sorted(juego.encargo_de(yo).items(), key=lambda x: orden[x[0]])]}
    cerrados = dias_cerrados(juego) if reparto else 0
    mios = juego.dias_cumplidos(cerrados)[yo] if cerrados else set()
    racha, d = 0, cerrados
    while d in mios:
        racha, d = racha + 1, d - 1

    usuario = {r["tg_id"]: r["username"] for r in juego.conn.execute("SELECT tg_id, username FROM jugadores")}
    ofertas = [{
        "id": o["id"], "autor": usuario[o["autor"]],
        "da": _cant(o["da_bien"], o["da_cant_c"]), "pide": _cant(o["pide_bien"], o["pide_cant_c"]),
        "destinatario": usuario.get(o["destinatario"]), "mia": o["autor"] == yo, "para_mi": o["destinatario"] == yo,
        "creada": o["ts_creada"],
    } for o in juego.conn.execute("SELECT * FROM ofertas WHERE estado = 'abierta' ORDER BY id")
        if juego.visible(o, yo)]

    cerradas = [{"id": o["id"], "estado": o["estado"], "motivo": o["motivo_cierre"], "cerrada": o["ts_cerrada"]}
                for o in juego.conn.execute(
                    "SELECT * FROM ofertas WHERE autor = ? AND estado != 'abierta' AND ts_cerrada >= ?"
                    " ORDER BY ts_cerrada DESC, id DESC", (yo, cal["ultima_medianoche"]))]

    out = {
        "version": VERSION,
        "ahora": iso(ahora),
        "partida": {
            "escenario": esc.id,
            "estado": cal["estado"],
            "dia": cal["dia"],
            "dias_totales": cal["dias_totales"],
            "medianoches_pasadas": cal["medianoches_pasadas"],
            "medianoches_totales": cal["medianoches_totales"],
            "proxima_medianoche": cal["proxima_medianoche"],
            "arranque": iso(cfg.arranque),
            "cierre": iso(cfg.cierre),
            "tasa_perecedero_pct": derretido.TASA_PCT,
            "premio_sats": premio_sats(cfg.bounty),
            # Reglas públicas de la partida (v1.3): para que la app las muestre.
            "ofertas_abiertas_max": cfg.ofertas_abiertas_max,
        },
        "escenario_textos": {k: esc.textos[k] for k in TEXTOS_ESCENARIO},
        "bienes": [{"inicial": b.inicial, "nombre": b.nombre, "perecedero": b.perecedero} for b in esc.bienes],
        "yo": {"usuario": jugador["username"]},
        "inventario": inventario,
        "encargo": encargo,
        "ofertas": ofertas,
        "mis_ofertas_cerradas": cerradas,
        # Eventos de la noche (plaga o cosecha): públicos. Lo que recibe o pierde cada uno no sale aquí.
        "mis_dias": {"dias": [{"dia": k, "cumplido": k in mios} for k in range(1, cerrados + 1)],
                     "cumplidos": len(mios), "racha": racha},
        "clasificacion": clasificacion(juego, cerrados),
        # Eventos ya ocurridos (plaga o cosecha): públicos, como en el Registro. Ni lo que recibe o
        # pierde cada uno ni cuántos quedan (D40 c).
        "eventos": [{"noche": r["dia"], "tipo": TIPO_PUBLICO[r["motivo"]], "bien": r["bien"]}
                    for r in juego.conn.execute(
                        "SELECT DISTINCT dia, motivo, bien FROM eventos WHERE tipo = 'EVENTO' ORDER BY dia")],
        # D34 y D38 a: la altura del bloque del sorteo, comprometida en el génesis y pública desde el arranque.
        "sorteo": {"bloque": p["bloque_sorteo"] if reparto else None},
        "registro": _registro(juego, registro_desde),
        "hashes": {"genesis": p["hash_genesis"],
                   "dias": [{"dia": r["dia"], "hash": r["hash"]}
                            for r in juego.conn.execute("SELECT dia, hash FROM hashes ORDER BY dia")]},
    }
    if cal["estado"] == "cerrada":
        out["cierre"] = {"dias_cumplidos": len(mios), "papeletas": len(mios)}   # D34: una por día cumplido
    return out

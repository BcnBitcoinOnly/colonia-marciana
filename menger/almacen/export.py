"""Export canónico y hash encadenado (D9, plan técnico 2.4 y 4.4).

- CSV UTF-8, separador «,», fin de línea «\\n», sin BOM, cabecera fija.
- Jugadores como num (1..N), nunca handles ni tg_id.
- Filas por id ascendente; ts en UTC con Z, a segundos; cantidades en centésimas.

Génesis v2 (juego real, D28-D38; plan técnico 15.2):
    SHA-256("menger-genesis-v2\\n" || export(DOTACION, día 0) || export(encargos de todos los días)
            || export(cantidades iniciales) || "eventos=<n>\\n" || "bloque_sorteo=<altura>\\n" || sal)
Génesis v1 (pilotos con encargo único; solo para verificar sus exports):
    SHA-256("menger-genesis\\n" || export(DOTACION, día 0) || export(objetivos) || sal)
Día N = SHA-256(hash_(N-1) en hex ASCII || export(eventos con dia = N)), igual en las dos.

El prefijo distinto impide confundir un génesis v1 con uno v2.
"""

import csv
import hashlib
import io
import sqlite3

COLUMNAS_EVENTOS = ("id", "ts", "dia", "tipo", "operacion_id", "de", "a", "bien",
                    "cantidad_c", "oferta_id", "motivo")
COLUMNAS_OBJETIVOS = ("num", "bien", "cantidad_c")          # v1
COLUMNAS_ENCARGOS = ("num", "dia", "bien", "cantidad_c")
COLUMNAS_CANTIDADES = ("bien", "cantidad_c")
COLUMNAS_GENESIS = ("clave", "valor")
PREFIJO_GENESIS = b"menger-genesis\n"                      # v1
PREFIJO_GENESIS_V2 = b"menger-genesis-v2\n"


def _csv(cabecera, filas) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cabecera)
    for f in filas:
        w.writerow(["" if v is None else v for v in f])
    return buf.getvalue().encode("utf-8")


def filas_eventos(conn: sqlite3.Connection, dia: int | None = None) -> list[tuple]:
    sql = """
      SELECT e.id, e.ts, e.dia, e.tipo, e.operacion_id, jd.num, ja.num, e.bien,
             e.cantidad_c, e.oferta_id, e.motivo
      FROM eventos e
      LEFT JOIN jugadores jd ON jd.tg_id = e.de
      LEFT JOIN jugadores ja ON ja.tg_id = e.a
    """
    if dia is None:
        return [tuple(r) for r in conn.execute(sql + " ORDER BY e.id")]
    return [tuple(r) for r in conn.execute(sql + " WHERE e.dia = ? ORDER BY e.id", (dia,))]


def filas_encargos(conn: sqlite3.Connection) -> list[tuple]:
    return [tuple(r) for r in conn.execute(
        "SELECT j.num, e.dia, e.bien, e.cantidad_c FROM encargos e JOIN jugadores j USING (tg_id) "
        "ORDER BY j.num, e.dia, e.bien")]


def export_eventos(filas) -> bytes:
    return _csv(COLUMNAS_EVENTOS, filas)


def export_objetivos(filas) -> bytes:
    return _csv(COLUMNAS_OBJETIVOS, filas)


def export_encargos(filas) -> bytes:
    return _csv(COLUMNAS_ENCARGOS, filas)


def export_cantidades(filas) -> bytes:
    """filas: (inicial del bien, cantidad inicial en centésimas), en el orden del escenario."""
    return _csv(COLUMNAS_CANTIDADES, filas)


def filas_genesis(eventos: int, bloque_sorteo: int | None) -> list[tuple]:
    return [("eventos", eventos), ("bloque_sorteo", bloque_sorteo)]


COLUMNAS_PAPELETAS = ("num", "papeletas")


def export_papeletas(filas) -> bytes:
    """D34: (num, papeletas) por num, solo quien tiene alguna. Es la lista canónica del sorteo."""
    return _csv(COLUMNAS_PAPELETAS, filas)


def export_genesis(eventos: int, bloque_sorteo: int | None) -> bytes:
    """Los dos números que el génesis v2 compromete además de los ficheros (D31 y D38 a)."""
    return _csv(COLUMNAS_GENESIS, filas_genesis(eventos, bloque_sorteo))


def hash_genesis(filas_dotacion, filas_obj, sal: str) -> str:
    h = hashlib.sha256()
    h.update(PREFIJO_GENESIS)
    h.update(export_eventos(filas_dotacion))
    h.update(export_objetivos(filas_obj))
    h.update(sal.encode("ascii"))
    return h.hexdigest()


def hash_genesis_v2(filas_dotacion, filas_enc, filas_cant, eventos: int, bloque_sorteo: int | None,
                    sal: str) -> str:
    h = hashlib.sha256()
    h.update(PREFIJO_GENESIS_V2)
    h.update(export_eventos(filas_dotacion))
    h.update(export_encargos(filas_enc))
    h.update(export_cantidades(filas_cant))
    h.update(f"eventos={eventos}\n".encode("ascii"))
    h.update(f"bloque_sorteo={'' if bloque_sorteo is None else bloque_sorteo}\n".encode("ascii"))
    h.update(sal.encode("ascii"))
    return h.hexdigest()


def hash_dia(hash_prev: str, filas_dia) -> str:
    return hashlib.sha256(hash_prev.encode("ascii") + export_eventos(filas_dia)).hexdigest()


def leer_csv(datos: bytes) -> list[tuple]:
    """Lee un export y devuelve filas con los mismos tipos que filas_eventos/filas_objetivos."""
    r = csv.reader(io.StringIO(datos.decode("utf-8")))
    cab = next(r)
    enteros = {"id", "dia", "operacion_id", "de", "a", "cantidad_c", "oferta_id", "num", "valor", "papeletas"}
    filas = []
    for fila in r:
        filas.append(tuple(
            (int(v) if v != "" else None) if c in enteros else (v if v != "" else None)
            for c, v in zip(cab, fila)))
    return filas


def es_v2(encargos_csv: bytes) -> bool:
    """Un export v2 trae encargos.csv con la columna dia; uno v1, objetivos.csv sin ella."""
    return encargos_csv.split(b"\n", 1)[0].decode("utf-8").split(",") == list(COLUMNAS_ENCARGOS)


def recalcular_cadena(eventos_csv: bytes, encargos_csv: bytes, sal: str, dias: int | None = None,
                      cantidades_csv: bytes | None = None, genesis_csv: bytes | None = None) -> dict[int, str]:
    """Desde los ficheros exportados, sin la base de datos: {0: génesis, 1: día 1, ...}.

    v2: encargos.csv, cantidades.csv y genesis.csv. v1 (pilotos archivados): objetivos.csv en
    lugar de encargos.csv, sin los otros dos. dias: número de días de la partida (un día sin
    eventos también tiene hash).
    """
    eventos = leer_csv(eventos_csv)
    por_dia: dict[int, list] = {}
    for f in eventos:
        por_dia.setdefault(f[2], []).append(f)
    if es_v2(encargos_csv):
        if cantidades_csv is None or genesis_csv is None:
            raise ValueError("un export v2 necesita cantidades.csv y genesis.csv para recalcular el génesis")
        g = dict(leer_csv(genesis_csv))
        genesis = hash_genesis_v2(por_dia.get(0, []), leer_csv(encargos_csv), leer_csv(cantidades_csv),
                                  g["eventos"], g["bloque_sorteo"], sal)
    else:
        genesis = hash_genesis(por_dia.get(0, []), leer_csv(encargos_csv), sal)
    cadena = {0: genesis}
    ultimo = dias if dias is not None else (max(por_dia) if por_dia else 0)
    for d in range(1, ultimo + 1):
        cadena[d] = hash_dia(cadena[d - 1], por_dia.get(d, []))
    return cadena

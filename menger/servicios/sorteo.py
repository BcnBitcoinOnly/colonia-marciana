"""Sorteo del premio (D34, D38 a): fuera de línea, en la charla, y comprobable por cualquiera.

Entradas, todas públicas al final:
- papeletas.csv del export (num, papeletas): una papeleta por día cumplido, lista canónica;
- la sal de la partida, que se revela en la charla y está comprometida en el génesis;
- el hash del bloque de Bitcoin cuya altura se comprometió en el génesis (D38 a).

    índice = int(SHA-256(sal || hash_del_bloque || papeletas.csv), 16) mod total_de_papeletas

Las papeletas se ordenan por num y, dentro de cada jugador, se repiten tantas veces como
días cumplidos. Sin papeletas no hay sorteo (D34). Nadie conoce el hash del bloque antes de
que se mine, y la sal sola no basta: el organizador no puede saber el ganador de antemano.
"""

import hashlib
import re

from ..almacen.export import COLUMNAS_PAPELETAS, leer_csv


class ErrorSorteo(ValueError):
    pass


def lista(papeletas_csv: bytes) -> list[int]:
    cab = papeletas_csv.split(b"\n", 1)[0].decode("utf-8").split(",")
    if cab != list(COLUMNAS_PAPELETAS):
        raise ErrorSorteo(f"papeletas.csv tiene que empezar por {','.join(COLUMNAS_PAPELETAS)}")
    filas = leer_csv(papeletas_csv)
    if [n for n, _ in filas] != sorted({n for n, _ in filas}) or any(k <= 0 for _, k in filas):
        raise ErrorSorteo("papeletas.csv no está en forma canónica (num creciente, sin repetidos, papeletas > 0)")
    return [num for num, k in filas for _ in range(k)]


def ganador(sal: str, hash_bloque: str, papeletas_csv: bytes) -> dict | None:
    """El num ganador, el índice y el total; None si no hay papeletas."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", hash_bloque):
        raise ErrorSorteo("el hash del bloque tiene que tener 64 caracteres hexadecimales")
    papeletas = lista(papeletas_csv)
    if not papeletas:
        return None
    h = hashlib.sha256(sal.encode("ascii") + hash_bloque.lower().encode("ascii") + papeletas_csv).hexdigest()
    i = int(h, 16) % len(papeletas)
    return {"num": papeletas[i], "indice": i, "total": len(papeletas), "sha256": h}

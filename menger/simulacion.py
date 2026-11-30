"""Partida simulada con Telegram falso y reloj falso (plan técnico 5.6).

python -m menger.simulacion --dir data/simulacion [--n 5] [--escenario aldea] [--semilla hex]

Jugadores con una estrategia simple y determinista por semilla: ofrecen lo que
les sobra por lo que les falta y aceptan ofertas que les dan algo que necesitan
a cambio de algo que no. No pretende imitar a personas: sirve para ejercitar el
bot de punta a punta y producir un export con el que comprobar la cadena y la
métrica.
"""

import argparse
import hashlib
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

from .almacen import export
from .dominio import escenario
from .dominio.calendario import ZONA
from .dominio.cantidades import formatear
from .metrica import autopsia
from .servicios.despacho import Despachador
from .servicios.juego import ConfigPartida, ErrorJuego, Juego
from .telegram.falso import TelegramFalso

RAIZ = Path(__file__).resolve().parents[1]
ADMIN = 1_000_000


class Reloj:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def simular(directorio: Path, n: int = 5, esc_id: str = "aldea", semilla: str = "5eed",
            arranque: datetime = datetime(2026, 11, 2, 10, 0, tzinfo=ZONA),
            ofertas_por_dia: int = 6) -> dict:
    directorio.mkdir(parents=True, exist_ok=True)
    ruta = directorio / "partida.sqlite"
    if ruta.exists():
        raise FileExistsError(f"{ruta} ya existe")
    cierre = (arranque + timedelta(days=4)).replace(hour=22, minute=0)
    esc = escenario.cargar(RAIZ / "escenarios" / f"{esc_id}.toml")
    cfg = ConfigPartida(esc, "piloto", arranque, cierre, (ADMIN,), directorio)
    reloj = Reloj(arranque - timedelta(days=2))
    j = Juego.abrir(ruta, cfg, reloj)
    tg = TelegramFalso()
    desp = Despachador(j.conn, tg)
    rng = random.Random(int(semilla, 16))

    for i, c in enumerate(j.crear_codigos(n), start=1):
        j.inscribir(i, f"sim{i}", f"Simulado {i}", c)
    # La sal también sale de la semilla: la simulación tiene que ser reproducible (en una partida, al azar).
    j.cerrar_inscripcion(ADMIN, semilla=semilla, sal=hashlib.sha256(f"sal|{semilla}".encode()).hexdigest()[:32])
    reloj.t = arranque
    j.arrancar(ADMIN)
    desp.despachar()

    iniciales = [b.inicial for b in esc.bienes]
    per = esc.bienes[esc.perecedero].inicial

    def falta(t, b):
        return max(0, j.encargo_de(t).get(b, 0) - j.saldo(t, b))

    def sobra(t, b):
        return max(0, j.saldo(t, b) - j.encargo_de(t).get(b, 0))

    for dia in range(1, 6):
        for k in range(ofertas_por_dia):
            reloj.t = (arranque + timedelta(days=dia - 1)).replace(hour=11 + k, minute=rng.randrange(60))
            if reloj.t >= cierre:
                break
            autor = rng.randint(1, n)
            da = [b for b in iniciales if sobra(autor, b) > 0]
            pide = [b for b in iniciales if falta(autor, b) > 0]
            if not da or not pide:
                continue
            b_da, b_pide = rng.choice(da), rng.choice(pide)
            c_da = min(sobra(autor, b_da), 100 * rng.randint(1, 2))
            if b_da != per:
                c_da = max(100, c_da // 100 * 100)
            try:
                oid = j.ofrecer(autor, f"{formatear(c_da)} {b_da} por 1 {b_pide}").datos["oferta_id"]
            except ErrorJuego:
                continue
            # Acepta el primero al que le sirve; si nadie, a veces alguien acepta
            # igualmente para recolocar después (lo que la métrica quiere ver).
            candidatos = [t for t in range(1, n + 1) if t != autor and j.saldo(t, b_pide) >= 100]
            rng.shuffle(candidatos)
            utiles = [t for t in candidatos if falta(t, b_da) > 0 and sobra(t, b_pide) > 0]
            quien = utiles[0] if utiles else (candidatos[0] if candidatos and rng.random() < 0.4 else None)
            if quien is not None:
                try:
                    j.aceptar(quien, oid)
                except ErrorJuego:
                    pass
            if rng.random() < 0.15:
                de, a = rng.sample(range(1, n + 1), 2)
                b = rng.choice([b for b in iniciales if j.saldo(de, b) >= 100] or [per])
                try:
                    j.dar(de, f"@sim{a} 1 {b}")
                except ErrorJuego:
                    pass
            desp.despachar()
        reloj.t = (arranque + timedelta(days=dia)).replace(hour=0, minute=1) if dia < 5 else cierre
        j.tick()
        desp.despachar()

    out = directorio / "export"
    p = j.partida()
    cadena = export.recalcular_cadena(*(
        (out / f).read_bytes() for f in ("eventos.csv", "encargos.csv")), p["sal"], dias=j.dias_totales,
        cantidades_csv=(out / "cantidades.csv").read_bytes(), genesis_csv=(out / "genesis.csv").read_bytes())
    publicados = {r["dia"]: r["hash"] for r in j.conn.execute("SELECT dia, hash FROM hashes")}
    genesis_publicado = next(t for t in tg.textos("registro") if "génesis" in t).rsplit(" ", 1)[1]
    diarios_publicados = {int(t.split()[3].rstrip(":")): t.rsplit(" ", 1)[1]
                          for t in tg.textos("registro") if t.startswith("Hash del día")}
    metrica = autopsia.desde_export(out)
    (out / "metrica.csv").write_text(autopsia.a_csv(metrica), encoding="utf-8")
    return {
        "genesis": p["hash_genesis"],
        "genesis_publicado": genesis_publicado,
        "hashes": publicados,
        "hashes_publicados": diarios_publicados,
        "cadena_recalculada": cadena,
        "coincide": (cadena[0] == p["hash_genesis"] == genesis_publicado
                     and all(cadena[d] == publicados[d] == diarios_publicados[d] for d in publicados)),
        "clasificacion": j.clasificacion(j.dias_totales),
        "operaciones": j.conn.execute(
            "SELECT COUNT(DISTINCT operacion_id) FROM eventos WHERE tipo IN ('INTERCAMBIO','TRANSFERENCIA')"
        ).fetchone()[0],
        "metrica": metrica,
        "registro": tg.textos("registro"),
        "juego": j,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="menger.simulacion")
    ap.add_argument("--dir", required=True, help="directorio nuevo bajo data/")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--escenario", default="aldea")
    ap.add_argument("--semilla", default="5eed")
    a = ap.parse_args(argv)
    d = Path(a.dir).resolve()
    if (RAIZ / "data") not in d.parents:
        print("error: --dir tiene que estar dentro de data/", file=sys.stderr)
        return 1
    r = simular(d, a.n, a.escenario, a.semilla)
    print(f"Génesis publicado: {r['genesis_publicado']}")
    for dia in sorted(r["hashes"]):
        print(f"Día {dia}: publicado {r['hashes_publicados'][dia]}")
        print(f"       recalculado {r['cadena_recalculada'][dia]}")
    print(f"Génesis recalculado desde el export: {r['cadena_recalculada'][0]}")
    print(f"Cadena coincide: {'sí' if r['coincide'] else 'NO'}")
    dias = ", ".join(f"{f['usuario']} {f['dias']}" for f in r["clasificacion"] if f["dias"])
    print(f"Operaciones: {r['operaciones']}   Días cumplidos: {dias or 'nadie'}")
    print()
    print(autopsia.a_csv(r["metrica"]), end="")
    return 0 if r["coincide"] else 1


if __name__ == "__main__":
    sys.exit(main())

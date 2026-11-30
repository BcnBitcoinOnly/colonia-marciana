"""Ensayo de una partida completa a través del adaptador de python-telegram-bot,
contra el Telegram falso a nivel HTTP (sin red, sin token real).

python -m menger.telegram.ensayo --dir data/ensayo [--n 5] [--escenario aldea] [--semilla hex]

Imprime lo que verían los jugadores: Mercado, Registro, privados y resúmenes.
Los jugadores siguen la misma estrategia de juguete que menger.simulacion.
"""

import argparse
import asyncio
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

from ..almacen import export
from ..dominio import escenario
from ..dominio.calendario import ZONA
from ..dominio.cantidades import formatear
from ..servicios.juego import ConfigPartida, Juego
from . import bot as mbot
from .falso_http import TOKEN_FALSO, TelegramHTTPFalso

RAIZ = Path(__file__).resolve().parents[2]
ADMIN = 1_000_000
TEMAS = {"registro": 11, "mercado": 12, "cantina": 13}


class Reloj:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class _Contexto:
    """Lo mínimo que usa bot.tick: bot_data y application."""

    def __init__(self, app):
        self.application, self.bot_data = app, app.bot_data


async def ensayar(directorio: Path, n=5, esc_id="aldea", semilla="5eed",
                  arranque=datetime(2026, 11, 2, 10, 0, tzinfo=ZONA), ofertas_por_dia=6,
                  config_extra: dict | None = None) -> dict:
    directorio.mkdir(parents=True, exist_ok=True)
    ruta = directorio / "partida.sqlite"
    if ruta.exists():
        raise FileExistsError(f"{ruta} ya existe")
    cierre = (arranque + timedelta(days=4)).replace(hour=22, minute=0)
    esc = escenario.cargar(RAIZ / "escenarios" / f"{esc_id}.toml")
    cfg = ConfigPartida(esc, "piloto", arranque, cierre, (ADMIN,), directorio, **(config_extra or {}))
    reloj = Reloj(arranque - timedelta(days=2))
    j = Juego.abrir(ruta, cfg, reloj)
    tg = TelegramHTTPFalso(reloj=reloj)
    app = mbot.construir(j, TOKEN_FALSO, request=tg)
    await app.initialize()
    rng = random.Random(int(semilla, 16))
    ctx = _Contexto(app)

    async def cmd(tg_id, texto, tema=None):
        u = "organizador" if tg_id == ADMIN else f"sim{tg_id}"
        await app.process_update(tg.comando(app.bot, tg_id, u, texto, TEMAS.get(tema)))

    async def pulsar(tg_id, oferta_id):
        await app.process_update(tg.pulsar(app.bot, tg_id, f"sim{tg_id}", tg.oferta(oferta_id).message_id))

    # Montaje del grupo y la inscripción, todo por comandos.
    for tema in TEMAS:
        await cmd(ADMIN, f"/aqui {tema}", tema)
    await cmd(ADMIN, "/publicar_reglamento")
    antes = len(tg.en(ADMIN))
    await cmd(ADMIN, f"/codigos {n}")
    codigos = [linea.split()[0] for m in tg.en(ADMIN)[antes:] for linea in m.texto.splitlines()
               if linea != "Códigos nuevos:"]
    for i, c in enumerate(codigos, start=1):
        await cmd(i, f"/start {c}")
    if not (config_extra or {}).get("parametros"):
        j.cfg.parametros = None
    await cmd(ADMIN, "/cerrar_inscripcion")
    reloj.t = arranque
    await cmd(ADMIN, "/arrancar")

    iniciales = [b.inicial for b in esc.bienes]
    per = esc.bienes[esc.perecedero].inicial
    falta = lambda t, b: max(0, j.encargo_de(t).get(b, 0) - j.saldo(t, b))
    sobra = lambda t, b: max(0, j.saldo(t, b) - j.encargo_de(t).get(b, 0))

    for dia in range(1, 6):
        for k in range(ofertas_por_dia):
            reloj.t = (arranque + timedelta(days=dia - 1)).replace(hour=11 + k, minute=rng.randrange(60))
            autor = rng.randint(1, n)
            da = [b for b in iniciales if sobra(autor, b) > 0]
            pide = [b for b in iniciales if falta(autor, b) > 0]
            if not da or not pide:
                continue
            b_da, b_pide = rng.choice(da), rng.choice(pide)
            c_da = min(sobra(autor, b_da), 100 * rng.randint(1, 2))
            if b_da != per:
                c_da = max(100, c_da // 100 * 100)
            antes = j.conn.execute("SELECT COALESCE(MAX(id), 0) FROM ofertas").fetchone()[0]
            await cmd(autor, f"/ofrecer {formatear(c_da)} {b_da.lower()} por 1 {b_pide.lower()}", "mercado")
            oid = j.conn.execute("SELECT COALESCE(MAX(id), 0) FROM ofertas").fetchone()[0]
            if oid == antes:
                continue
            cands = [t for t in range(1, n + 1) if t != autor and j.saldo(t, b_pide) >= 100]
            rng.shuffle(cands)
            utiles = [t for t in cands if falta(t, b_da) > 0 and sobra(t, b_pide) > 0]
            quien = utiles[0] if utiles else (cands[0] if cands and rng.random() < 0.4 else None)
            if quien is not None:
                await pulsar(quien, oid)
            if rng.random() < 0.15:
                de, a = rng.sample(range(1, n + 1), 2)
                b = rng.choice([b for b in iniciales if j.saldo(de, b) >= 100] or [per])
                await cmd(de, f"/dar @sim{a} 1 {b}")
                await app.process_update(tg.pulsar(app.bot, de, f"sim{de}", tg.confirmacion(de).message_id))
        if dia == 2:
            await cmd(1, "/inventario")
            await cmd(1, "/encargo")
            await cmd(2, "/mercado", "mercado")
        reloj.t = (arranque + timedelta(days=dia)).replace(hour=0, minute=0, second=5) if dia < 5 \
            else cierre + timedelta(seconds=1)
        await mbot.tick(ctx)

    await app.shutdown()
    out = directorio / "export"
    p = j.partida()
    cadena = export.recalcular_cadena((out / "eventos.csv").read_bytes(), (out / "encargos.csv").read_bytes(),
                                      p["sal"], dias=j.dias_totales,
                                      cantidades_csv=(out / "cantidades.csv").read_bytes(),
                                      genesis_csv=(out / "genesis.csv").read_bytes())
    publicados = {r["dia"]: r["hash"] for r in j.conn.execute("SELECT dia, hash FROM hashes")}
    return {"tg": tg, "juego": j, "grupo": tg.grupo_id,
            "coincide": cadena[0] == p["hash_genesis"] and all(cadena[d] == publicados[d] for d in publicados),
            "pendientes": j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado != 'enviado'").fetchone()[0]}


def transcripcion(r: dict, max_lineas: int = 0) -> str:
    tg, g = r["tg"], r["grupo"]
    bloques = []
    for nombre, hilo in TEMAS.items():
        ms = tg.en(g, hilo)
        lineas = []
        for m in ms:
            t = m.texto + (" [botón Aceptar]" if m.boton else "")
            lineas.append(t)
        bloques.append((f"== Tema {nombre} ({len(ms)} mensajes) ==", lineas))
    general = [m.texto.splitlines()[0] + " [...]" for m in tg.en(g, None)]
    bloques.insert(0, ("== General ==", general))
    privados = sorted({m.chat_id for m in tg.mensajes.values() if m.chat_id != g})
    for c in privados:
        quien = "organizador" if c == ADMIN else f"sim{c}"
        bloques.append((f"== Privado con {quien} ==", [m.texto for m in tg.en(c)]))
    bloques.append(("== Avisos del botón Aceptar ==", [f"sim{t}: {x}" for t, x in tg.alertas]))
    salida = []
    for titulo, lineas in bloques:
        salida.append(titulo)
        if max_lineas and len(lineas) > max_lineas:
            lineas = lineas[:max_lineas] + [f"... ({len(lineas) - max_lineas} más)"]
        salida.extend(lineas)
        salida.append("")
    return "\n".join(salida)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="menger.telegram.ensayo")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--escenario", default="aldea")
    ap.add_argument("--semilla", default="5eed")
    ap.add_argument("--max-lineas", type=int, default=0)
    a = ap.parse_args(argv)
    d = Path(a.dir).resolve()
    if (RAIZ / "data") not in d.parents:
        print("error: --dir tiene que estar dentro de data/", file=sys.stderr)
        return 1
    r = asyncio.run(ensayar(d, a.n, a.escenario, a.semilla))
    print(transcripcion(r, a.max_lineas))
    print(f"Cadena recalculada desde el export coincide: {'sí' if r['coincide'] else 'NO'}; "
          f"mensajes sin enviar: {r['pendientes']}")
    return 0 if r["coincide"] and not r["pendientes"] else 1


if __name__ == "__main__":
    sys.exit(main())

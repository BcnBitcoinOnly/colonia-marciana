"""Arranques repetidos del bot (requisito de despliegue, 2026-09-26).

El servicio arranca cada vez que arranca el host mientras exista partida.toml, así que
el bot tiene que poder arrancar en cualquier estado de la partida: antes de la
inscripción, a mitad o ya cerrada. Cada «arranque» aquí es el mismo camino que main
(preparar + initialize + post_init) sobre la misma SQLite, contra el Telegram falso.
"""

import asyncio
from datetime import timedelta

import pytest

from menger.servicios.juego import Juego
from menger.telegram import bot as mbot
from menger.telegram.ensayo import TEMAS
from menger.telegram.falso_http import TOKEN_FALSO, TelegramHTTPFalso
from apoyo import ADMIN, ARRANQUE, CIERRE, DOTACIONES, OBJETIVOS, Reloj, fijar_reparto
from conftest import RAIZ


def escribir_config(raiz, partida="piloto", cierre="2026-11-06T22:00", esc="marte", dir_datos=None, donde=None):
    d = dir_datos or raiz / "data" / partida
    d.mkdir(parents=True, exist_ok=True)
    ruta = donde or d / "partida.toml"
    ruta.write_text(f'escenario = "{RAIZ / "escenarios" / f"{esc}.toml"}"\nmodo = "piloto"\n'
                    f'arranque = "2026-11-02T10:00"\ncierre = "{cierre}"\nadmins = [{ADMIN}]\n'
                    f'dir_datos = "{d}"\n')
    return ruta


class Host:
    """El host: una SQLite en disco, un Telegram (el mismo siempre) y un reloj."""

    def __init__(self, tmp_path):
        self.raiz = tmp_path
        self.ruta = escribir_config(tmp_path)
        self.datos = self.ruta.parent
        self.reloj = Reloj(ARRANQUE - timedelta(days=10))
        self.tg = TelegramHTTPFalso(reloj=self.reloj)
        self.app = self.juego = None

    async def arrancar(self):
        self.app, self.juego = mbot.preparar(self.ruta, TOKEN_FALSO, request=self.tg, reloj=self.reloj,
                                             raiz=self.raiz)
        await self.app.initialize()
        await self.app.post_init(self.app)
        return self.juego

    async def parar(self):
        await self.app.shutdown()
        self.juego.conn.close()

    async def reiniciar(self):
        await self.parar()
        return await self.arrancar()

    async def cmd(self, tg_id, texto, tema=None):
        u = "organizador" if tg_id == ADMIN else f"jug{tg_id}"
        await self.app.process_update(self.tg.comando(self.app.bot, tg_id, u, texto, TEMAS.get(tema)))

    async def dar(self, tg_id, texto):
        """/dar y su confirmación («Sí, dar»)."""
        await self.cmd(tg_id, texto)
        await self.app.process_update(self.tg.pulsar(self.app.bot, tg_id, f"jug{tg_id}",
                                                     self.tg.confirmacion(tg_id).message_id))

    def foto(self):
        """Todo lo que un arranque no debería tocar si no hay nada pendiente."""
        c = self.juego.conn
        tablas = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("eventos", "ofertas", "hashes", "tareas", "publicadas", "jugadores")}
        salida = tuple(c.execute("SELECT id, estado, msg_id FROM salida ORDER BY id").fetchall())
        ficheros = tuple(sorted((str(f.relative_to(self.datos)), f.stat().st_mtime_ns, f.stat().st_size)
                                for sub in ("backups", "export") if (self.datos / sub).exists()
                                for f in (self.datos / sub).iterdir()))
        envios = sum(1 for m in self.tg.llamadas if m in ("sendMessage", "editMessageText"))
        return tablas, salida, tuple(self.juego.partida()), ficheros, envios

    def registro(self):
        return [m.texto for m in self.tg.en(self.tg.grupo_id, TEMAS["registro"])]


def correr(coro):
    return asyncio.run(coro)


async def poner_en_juego(h: Host):
    for t in TEMAS:
        await h.cmd(ADMIN, f"/aqui {t}", t)
    for i, c in enumerate(h.juego.crear_codigos(3), start=1):
        await h.cmd(i, f"/start {c}")
    fijar_reparto(h.juego, OBJETIVOS, DOTACIONES)
    h.reloj.t = ARRANQUE
    await h.cmd(ADMIN, "/arrancar")
    assert h.juego.partida()["estado"] == "en_juego"


def test_post_init_es_el_arranque(tmp_path):
    async def caso():
        h = Host(tmp_path)
        await h.arrancar()
        assert h.app.post_init is mbot.al_arrancar
        assert {j.name for j in h.app.job_queue.jobs()} == {"medianoche", "manana", "aviso", "cierre", "latido"}
        await h.parar()
    correr(caso())


def test_arrancar_antes_de_la_inscripcion_no_hace_nada(tmp_path):
    async def caso():
        h = Host(tmp_path)
        await h.arrancar()
        vacia = h.foto()
        assert h.juego.partida()["estado"] == "inscripcion"
        assert vacia[0] == dict(eventos=0, ofertas=0, hashes=0, tareas=0, publicadas=0, jugadores=0)
        assert vacia[1] == () and vacia[3] == () and vacia[4] == 0
        for _ in range(3):
            await h.reiniciar()
            assert h.foto() == vacia
        # Pasada la fecha de arranque sin que el organizador haya cerrado la inscripción: sigue igual.
        h.reloj.t = ARRANQUE + timedelta(days=1)
        await h.reiniciar()
        assert h.foto() == vacia
        # La inscripción funciona después de rearrancar y no se repite nada al volver a arrancar.
        c = h.juego.crear_codigos(1)[0]
        await h.cmd(1, f"/start {c}")
        despues = h.foto()
        assert despues[0]["jugadores"] == 1
        await h.reiniciar()
        await h.reiniciar()
        assert h.foto() == despues
        assert not (h.datos / "backups").exists()
        await h.parar()
    correr(caso())


def test_arrancar_a_mitad_recupera_las_medianoches_una_vez(tmp_path):
    async def caso():
        h = Host(tmp_path)
        await h.arrancar()
        await poner_en_juego(h)
        await h.dar(2, "/dar @jug1 1 musgo")
        await h.parar()
        h.reloj.a(3, 12)                                   # dos medianoches con el host apagado
        await h.arrancar()
        assert [r[0] for r in h.juego.conn.execute("SELECT dia FROM hashes ORDER BY dia")] == [1, 2]
        foto = h.foto()
        assert foto[1] and all(e == "enviado" for _, e, _ in foto[1])
        for _ in range(3):
            await h.reiniciar()
            assert h.foto() == foto
        assert sum(t.startswith("Hash del día 1:") for t in h.registro()) == 1
        assert sorted(f.name for f in (h.datos / "backups").iterdir()) == ["partida-dia-1.sqlite",
                                                                          "partida-dia-2.sqlite"]
        await h.parar()
    correr(caso())


def test_arrancar_con_la_partida_cerrada_no_reabre_ni_repite(tmp_path):
    async def caso():
        h = Host(tmp_path)
        await h.arrancar()
        await poner_en_juego(h)
        await h.dar(2, "/dar @jug1 1 musgo")
        await h.cmd(1, "/ofrecer 1 hielo por 1 musgo", "mercado")
        await h.parar()

        # El host vuelve después del cierre y Telegram falla en el primer envío.
        h.reloj.t = CIERRE + timedelta(hours=3)
        h.tg.fallar_siguientes = 1
        j = await h.arrancar()
        assert j.partida()["estado"] == "cerrada"
        assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] > 0
        # El siguiente arranque envía lo pendiente, y nada más.
        await h.reiniciar()
        assert h.juego.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] == 0
        cerrada = h.foto()
        assert [r[0] for r in h.juego.conn.execute("SELECT dia FROM hashes ORDER BY dia")] == [1, 2, 3, 4, 5]
        assert sum(t.startswith("Partida cerrada") for t in h.registro()) == 1
        assert sorted(f.name for f in (h.datos / "backups").iterdir()) == sorted([
            *(f"partida-dia-{n}.sqlite" for n in range(1, 5)), "partida-cierre.sqlite"])
        assert (h.datos / "export" / "eventos.csv").exists()
        oferta = h.tg.oferta(1)
        assert oferta.boton is None and "caducada" in oferta.texto

        # Arranques repetidos, días después: ni eventos, ni mensajes, ni ficheros reescritos.
        for dias in (0, 1, 7):
            h.reloj.t = CIERRE + timedelta(days=dias, hours=3)
            await h.reiniciar()
            assert h.foto() == cerrada

        # Nada lo reabre: ni el organizador ni los jugadores.
        eventos = cerrada[0]["eventos"]
        for tg_id, texto in [(ADMIN, "/arrancar"), (ADMIN, "/reanudar"), (ADMIN, "/cerrar_inscripcion"),
                             (ADMIN, "/ajuste @jug1 +1 musgo"), (1, "/ofrecer 1 hielo por 1 musgo"),
                             (2, "/dar @jug1 1 musgo")]:
            await h.cmd(tg_id, texto)
        await h.app.process_update(h.tg.pulsar(h.app.bot, 3, "jug3", oferta.message_id))
        assert h.juego.partida()["estado"] == "cerrada"
        assert h.juego.conn.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == eventos
        assert sum(t.startswith("Partida cerrada") for t in h.registro()) == 1
        await h.parar()
    correr(caso())


def test_caida_entre_el_cierre_y_el_export(tmp_path, monkeypatch):
    async def caso():
        h = Host(tmp_path)
        await h.arrancar()
        await poner_en_juego(h)
        await h.parar()
        h.reloj.t = CIERRE + timedelta(minutes=1)

        def cae(self):
            raise RuntimeError("corte de luz")
        with monkeypatch.context() as m:
            m.setattr(Juego, "exportar", cae)
            with pytest.raises(RuntimeError):
                await h.arrancar()
        assert h.juego.partida()["estado"] == "cerrada"
        assert not (h.datos / "export").exists()
        await h.reiniciar()
        assert (h.datos / "export" / "eventos.csv").exists()
        assert (h.datos / "backups" / "partida-cierre.sqlite").exists()
        assert sum(t.startswith("Partida cerrada") for t in h.registro()) == 1
        foto = h.foto()
        await h.reiniciar()
        assert h.foto() == foto
        await h.parar()
    correr(caso())


# --- configuración de despliegue -------------------------------------------------------------


def test_dir_datos_solo_piloto_o_real(tmp_path):
    for partida in ("piloto", "real"):
        app, j = mbot.preparar(escribir_config(tmp_path, partida), TOKEN_FALSO, request=TelegramHTTPFalso(),
                               raiz=tmp_path)
        assert j.cfg.dir_datos == tmp_path / "data" / partida
        j.conn.close()
    with pytest.raises(mbot.ErrorArranque, match="data/piloto o data/real"):
        mbot.preparar(escribir_config(tmp_path, "otra"), TOKEN_FALSO, raiz=tmp_path)
    with pytest.raises(mbot.ErrorArranque, match="data/piloto o data/real"):
        mbot.preparar(escribir_config(tmp_path, dir_datos=tmp_path / "fuera"), TOKEN_FALSO, raiz=tmp_path)
    # La configuración del piloto no puede apuntar a los datos del juego real.
    cruzada = escribir_config(tmp_path, dir_datos=tmp_path / "data" / "real",
                              donde=tmp_path / "data" / "piloto" / "partida.toml")
    with pytest.raises(mbot.ErrorArranque, match="tiene que estar en"):
        mbot.preparar(cruzada, TOKEN_FALSO, raiz=tmp_path)
    assert not (tmp_path / "data" / "otra" / "partida.sqlite").exists()


def test_config_distinta_de_la_partida_guardada(tmp_path):
    async def caso():
        h = Host(tmp_path)
        await h.arrancar()
        await h.parar()
        # Durante la inscripción, las fechas se pueden cambiar (D15).
        escribir_config(tmp_path, cierre="2026-11-05T22:00")
        j = await h.arrancar()
        assert j.partida()["medianoches"] == 3 and j.partida()["ts_cierre"].startswith("2026-11-05")
        await h.parar()
        # El escenario, nunca.
        escribir_config(tmp_path, cierre="2026-11-05T22:00", esc="aldea")
        with pytest.raises(mbot.ErrorArranque, match="marte/piloto"):
            mbot.preparar(h.ruta, TOKEN_FALSO, raiz=tmp_path)
        # Con la partida en marcha, tampoco las fechas.
        escribir_config(tmp_path, cierre="2026-11-05T22:00")
        await h.arrancar()
        await poner_en_juego(h)
        await h.parar()
        escribir_config(tmp_path)
        with pytest.raises(mbot.ErrorArranque, match="en_juego"):
            mbot.preparar(h.ruta, TOKEN_FALSO, raiz=tmp_path)
    correr(caso())


def test_main_con_config_invalida_sale_con_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN_FALSO)
    fuera = escribir_config(tmp_path, dir_datos=tmp_path / "fuera")   # fuera de data/ del repo
    assert mbot.main(["--config", str(fuera)]) == mbot.SALIDA_CONFIG
    assert mbot.main(["--config", str(tmp_path / "no-existe.toml")]) == mbot.SALIDA_CONFIG
    assert not (tmp_path / "fuera" / "partida.sqlite").exists()

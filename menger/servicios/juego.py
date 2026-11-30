"""Casos de uso de la partida (plan técnico 4). Sin Telegram.

Cada operación que cambia estado corre en una transacción BEGIN IMMEDIATE.
Los mensajes hacia Telegram se escriben en la tabla salida dentro de la misma
transacción; un despachador los envía después (servicios/despacho.py).
Antes de cualquier operación se ponen al día las medianoches y el cierre
pendientes (_al_dia), así el orden de los eventos no depende de que el
programador de tareas llegue puntual.
"""

import json
import math
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable

from ..almacen import db, export
from ..almacen.db import iso, tx
from ..dominio import calendario, derretido, parseo, reglamento
from ..dominio.cantidades import formatear
from ..dominio.escenario import Escenario, normalizar
from ..generador import diario, nucleo
from ..generador import informe as ginforme
from ..generador.modelo import CONFIG_DIARIO, Parametros, cargar_parametros
from . import noche_diaria, textos

CENT = 100


class ConfigIncompatible(Exception):
    """partida.toml ya no casa con la partida guardada en la SQLite: no se arranca."""


class ErrorJuego(Exception):
    """Error para el usuario que no cambia estado. El mensaje se le responde.

    `codigo` es estable y es el que usa el API de la Mini App (contrato v1.1, sección 3).
    """

    def __init__(self, mensaje: str, codigo: str = "error_juego"):
        super().__init__(mensaje)
        self.codigo = codigo


@dataclass
class ConfigPartida:
    escenario: Escenario
    modo: str                    # 'piloto' | 'real'
    arranque: datetime
    cierre: datetime
    admins: tuple[int, ...]
    dir_datos: Path
    minimo_inscritos: int = 15   # D8, solo en modo real
    tope_alta: int | None = None
    parametros: Parametros | None = None
    # D8: control del día 2
    control_dia: int = 2
    control_fraccion_activos: float = 0.5
    control_ops_por_inscrito: float = 2.0
    # Textos del reglamento (D12): importe y fechas que no salen de arranque/cierre.
    bounty: str = "[importe]"
    fecha_inscripcion: str = "[fecha]"
    fecha_charla: str = "[fecha]"
    # Mini App (D20): dónde escucha el API (IP:puerto de WireGuard, nunca 0.0.0.0) y URL de la app.
    api_escucha: str | None = None
    # Máximo de ofertas abiertas por jugador (feedback del piloto, 2026-10-05: 3). None: sin límite.
    ofertas_abiertas_max: int | None = None
    # D31: eventos por partida (None: los del generador, 2).
    eventos: int | None = None
    # D38 a: altura del último bloque de Bitcoin al arrancar (la da el admin: el bot no consulta
    # la red). Obligatoria en modo real. De ella sale la altura del bloque del sorteo.
    altura_bloque_arranque: int | None = None
    url_miniapp: str | None = None


@dataclass
class Resultado:
    ok: bool
    mensaje: str
    datos: dict = field(default_factory=dict)


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


class Juego:
    def __init__(self, conn: sqlite3.Connection, cfg: ConfigPartida,
                 reloj: Callable[[], datetime] = ahora_utc):
        self.conn, self.cfg, self.reloj = conn, cfg, reloj
        self.esc = cfg.escenario
        with tx(conn):
            fila = conn.execute("SELECT * FROM partida").fetchone()
            if fila is None:
                conn.execute(
                    "INSERT INTO partida(id, escenario_id, modo, estado, ts_arranque, ts_cierre, medianoches)"
                    " VALUES (1, ?, ?, 'inscripcion', ?, ?, ?)",
                    (self.esc.id, cfg.modo, iso(cfg.arranque), iso(cfg.cierre),
                     calendario.medianoches(cfg.arranque, cfg.cierre)))
            else:
                self._conciliar(fila)

    def _conciliar(self, fila: sqlite3.Row):
        """Al reabrir una partida guardada, la configuración tiene que ser la misma.

        Escenario y modo no cambian nunca. Las fechas solo pueden cambiar durante la
        inscripción (D15: son configuración); después, el calendario ya está en marcha.
        """
        cfg = self.cfg
        if (fila["escenario_id"], fila["modo"]) != (self.esc.id, cfg.modo):
            raise ConfigIncompatible(
                f"la partida guardada es {fila['escenario_id']}/{fila['modo']} y la configuración dice "
                f"{self.esc.id}/{cfg.modo}")
        fechas = (iso(cfg.arranque), iso(cfg.cierre))
        if (fila["ts_arranque"], fila["ts_cierre"]) == fechas:
            return
        if fila["estado"] != "inscripcion":
            raise ConfigIncompatible(
                f"las fechas de la configuración no son las de la partida guardada ({fila['ts_arranque']} a "
                f"{fila['ts_cierre']}) y la partida ya está en estado {fila['estado']}")
        self.conn.execute("UPDATE partida SET ts_arranque = ?, ts_cierre = ?, medianoches = ?",
                          (*fechas, calendario.medianoches(cfg.arranque, cfg.cierre)))

    @classmethod
    def abrir(cls, ruta, cfg, reloj=ahora_utc) -> "Juego":
        return cls(db.conectar(ruta), cfg, reloj)

    # --- utilidades -----------------------------------------------------------

    def partida(self) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM partida").fetchone()

    def _ahora(self) -> datetime:
        return self.reloj()

    def _dia(self, dt: datetime) -> int:
        """Día de juego (1..) según la fecha local de Madrid."""
        a = self.cfg.arranque.astimezone(calendario.ZONA).date()
        return (dt.astimezone(calendario.ZONA).date() - a).days + 1

    @property
    def dias_totales(self) -> int:
        return self.partida()["medianoches"] + 1

    def _emitir(self, destino: str, **payload):
        self.conn.execute("INSERT INTO salida(destino, payload_json, ts) VALUES (?, ?, ?)",
                          (destino, json.dumps(payload, ensure_ascii=False, sort_keys=True),
                           iso(self._ahora())))

    def _privado(self, tg_id: int, texto: str):
        self._emitir(f"privado:{tg_id}", texto=texto)

    def _admins(self, texto: str):
        for a in self.cfg.admins:
            self._privado(a, texto)

    def _es_admin(self, tg_id: int):
        if tg_id not in self.cfg.admins:
            raise ErrorJuego("Solo el organizador puede usar ese comando.")

    def _jugador(self, tg_id: int) -> sqlite3.Row:
        j = self.conn.execute("SELECT * FROM jugadores WHERE tg_id = ?", (tg_id,)).fetchone()
        if j is None:
            raise ErrorJuego("No estás inscrito. Escribe /start TUCODIGO.", "no_inscrito")
        return j

    def _por_usuario(self, usuario_norm: str) -> sqlite3.Row:
        j = self.conn.execute("SELECT * FROM jugadores WHERE username_norm = ?", (usuario_norm,)).fetchone()
        if j is None:
            raise ErrorJuego(f"@{usuario_norm} no está en la partida.", "usuario_no_existe")
        return j

    def saldo(self, tg_id: int, bien: str) -> int:
        r = self.conn.execute("SELECT cantidad_c FROM saldos WHERE tg_id = ? AND bien = ?",
                              (tg_id, bien)).fetchone()
        return r[0] if r else 0

    def saldos(self, tg_id: int) -> dict[str, int]:
        return {r["bien"]: r["cantidad_c"] for r in self.conn.execute(
            "SELECT bien, cantidad_c FROM saldos WHERE tg_id = ?", (tg_id,)) if r["cantidad_c"]}

    def dia_de_encargo(self) -> int:
        """Día cuyo encargo está vigente (D28, D39): el 1 al arrancar y el n+1 en cuanto se hace la
        medianoche n. Se cuenta por las medianoches hechas, no por el reloj: así nunca se ve el
        encargo de un día antes de que se haya entregado el anterior. 0 antes de arrancar."""
        if self.partida()["estado"] in ("inscripcion", "plan_b", "generada"):
            return 0
        hechas = self.conn.execute("SELECT COUNT(*) FROM tareas WHERE nombre = 'medianoche'").fetchone()[0]
        return min(hechas + 1, self.dias_totales)

    def encargo_de(self, tg_id: int, dia: int | None = None) -> dict[str, int]:
        """El encargo de un día (por defecto, el vigente), en centésimas por inicial."""
        dia = self.dia_de_encargo() if dia is None else dia
        return {r["bien"]: r["cantidad_c"] for r in self.conn.execute(
            "SELECT bien, cantidad_c FROM encargos WHERE tg_id = ? AND dia = ? ORDER BY bien", (tg_id, dia))}

    def _jugadores(self) -> list[int]:
        """tg_id en el orden de num: el índice de cada jugador en las funciones puras de la noche."""
        return [r["tg_id"] for r in self.conn.execute("SELECT tg_id FROM jugadores ORDER BY num")]

    def _tenencias(self, jugadores: list[int]) -> list[list[int]]:
        """Saldos en centésimas, por jugador (orden de num) y bien (orden del escenario)."""
        return [[self.saldo(t, b.inicial) for b in self.esc.bienes] for t in jugadores]

    def _encargos_por_dia(self, jugadores: list[int]) -> list[list[dict[int, int]]]:
        """[día 0..][jugador] -> índice de bien -> unidades, desde la tabla encargos (la comprometida)."""
        indice = {b.inicial: i for i, b in enumerate(self.esc.bienes)}
        pos = {t: k for k, t in enumerate(jugadores)}
        out = [[{} for _ in jugadores] for _ in range(self.dias_totales)]
        for r in self.conn.execute("SELECT tg_id, dia, bien, cantidad_c FROM encargos"):
            out[r["dia"] - 1][pos[r["tg_id"]]][indice[r["bien"]]] = r["cantidad_c"] // CENT
        return out

    def _reparto(self) -> dict:
        """Lo que el generador dejó en reparto_json: cantidad inicial (D29) y plan de eventos (D31)."""
        r = json.loads(self.partida()["reparto_json"])
        return {"cantidad_inicial": r["cantidad_inicial"],
                "eventos": {int(k): noche_diaria.PlanEvento(v["tipo"], tuple(v["orden"]))
                            for k, v in r["eventos"].items()}}

    def dias_cumplidos(self, hasta_dia: int | None = None) -> dict[int, set[int]]:
        """tg_id -> días con el encargo entregado (D28), leídos del libro (eventos ENTREGA)."""
        hasta = self.dias_totales if hasta_dia is None else hasta_dia
        out: dict[int, set[int]] = {t: set() for t in self._jugadores()}
        for r in self.conn.execute("SELECT DISTINCT de, dia FROM eventos WHERE tipo = 'ENTREGA' AND dia <= ?",
                                   (hasta,)):
            out[r["de"]].add(r["dia"])
        return out

    def clasificacion(self, hasta_dia: int) -> list[dict]:
        """D35: por días cumplidos, sin desempate; la racha (días seguidos hasta `hasta_dia`) es un
        distintivo. Todos los jugadores, de más a menos días y por num; quien la publica decide
        si muestra a quien no ha cumplido ninguno (D38 c: no)."""
        jug = {r["tg_id"]: r for r in self.conn.execute("SELECT tg_id, num, username FROM jugadores")}
        filas = []
        for t, dias in self.dias_cumplidos(hasta_dia).items():
            racha, d = 0, hasta_dia
            while d in dias:
                racha, d = racha + 1, d - 1
            filas.append({"tg_id": t, "num": jug[t]["num"], "usuario": jug[t]["username"], "dias": len(dias),
                          "racha": racha})
        orden = {t: k for k, t in enumerate(self._jugadores())}
        return sorted(filas, key=lambda f: (-f["dias"], orden[f["tg_id"]]))

    def _nueva_operacion(self) -> int:
        return self.conn.execute("SELECT COALESCE(MAX(operacion_id), 0) + 1 FROM eventos").fetchone()[0]

    def _publicar(self, op: int) -> int:
        """Número público (1, 2, 3... sin huecos) de una operación que sale en el Registro."""
        n = self.conn.execute("SELECT COALESCE(MAX(numero), 0) + 1 FROM publicadas").fetchone()[0]
        self.conn.execute("INSERT INTO publicadas(numero, operacion_id) VALUES (?, ?)", (n, op))
        return n

    def _evento(self, tipo, op, de, a, bien, c, dia, oferta_id=None, motivo=None):
        u = lambda t: None if t is None else self._jugador(t)["username"]
        self.conn.execute(
            "INSERT INTO eventos(ts, dia, tipo, operacion_id, de, a, bien, cantidad_c, oferta_id,"
            " motivo, username_de, username_a) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (iso(self._ahora()), dia, tipo, op, de, a, bien, c, oferta_id, motivo, u(de), u(a)))

    def _en_juego(self):
        self._al_dia()
        estado = self.partida()["estado"]
        if estado == "pausada":
            raise ErrorJuego("La partida está en pausa.", "partida_no_en_juego")
        if estado != "en_juego":
            raise ErrorJuego("La partida no está en juego.")

    def _bien(self, indice: int) -> str:
        return self.esc.bienes[indice].inicial

    # --- inscripción y arranque (D3) ------------------------------------------------

    def crear_codigos(self, cuantos: int) -> list[str]:
        with tx(self.conn):
            return [self._codigo_nuevo() for _ in range(cuantos)]

    def _codigo_nuevo(self) -> str:
        while True:
            c = secrets.token_hex(4).upper()
            if not self.conn.execute("SELECT 1 FROM codigos WHERE codigo = ?", (c,)).fetchone():
                self.conn.execute("INSERT INTO codigos(codigo) VALUES (?)", (c,))
                return c

    def inscribir(self, tg_id: int, username: str | None, nombre: str | None, codigo: str) -> Resultado:
        self._exigir_usuario(username)
        with tx(self.conn):
            self._inscribir(tg_id, username, nombre, codigo.strip().upper())
        return Resultado(True, textos.INSCRITO)

    @staticmethod
    def _exigir_usuario(username: str | None):
        if not username:
            raise ErrorJuego("Para jugar necesitas un nombre de usuario de Telegram (@usuario). "
                             "Créalo en los ajustes de Telegram y vuelve a escribir /start TUCODIGO.")

    def _inscribir(self, tg_id: int, username: str, nombre: str | None, codigo: str):
        """Dentro de una transacción: con un código entregado o con el interno de una solicitud aprobada."""
        if self.partida()["estado"] != "inscripcion":
            raise ErrorJuego("La inscripción está cerrada.")
        if self.cfg.modo == "real" and tg_id in self.cfg.admins:   # en el real, el organizador solo organiza
            raise ErrorJuego("En el juego real el organizador no juega.")
        if self.inscrito(tg_id):
            raise ErrorJuego("Ya estás inscrito.")
        fila = self.conn.execute("SELECT tg_id FROM codigos WHERE codigo = ?", (codigo,)).fetchone()
        if fila is None or fila["tg_id"] is not None:
            raise ErrorJuego("Ese código no es válido o ya se ha usado.")
        norm = normalizar(username)
        if self.conn.execute("SELECT 1 FROM jugadores WHERE username_norm = ?", (norm,)).fetchone():
            raise ErrorJuego("Ese @usuario ya está inscrito.")
        num = self.conn.execute("SELECT COALESCE(MAX(num), 0) + 1 FROM jugadores").fetchone()[0]
        ahora = iso(self._ahora())
        self.conn.execute("UPDATE codigos SET tg_id = ?, ts_uso = ? WHERE codigo = ?", (tg_id, ahora, codigo))
        # Si tenía una solicitud pendiente y entra con un código, queda resuelta (por = NULL).
        self.conn.execute("UPDATE solicitudes SET estado = 'aprobada', ts_resuelta = ? WHERE tg_id = ?"
                          " AND estado = 'pendiente'", (ahora, tg_id))
        self.conn.execute(
            "INSERT INTO jugadores(tg_id, num, username, username_norm, nombre_visible, codigo, ts_inscripcion)"
            " VALUES (?,?,?,?,?,?,?)", (tg_id, num, username, norm, nombre, codigo, ahora))
        if self.partida()["chat_grupo_id"] is not None:
            self._enviar_enlace(tg_id)
        self._admins(f"Inscrito {num}: @{username}.")

    # --- solicitudes sin código (D48) ---------------------------------------------------

    def solicitar(self, tg_id: int, username: str | None, nombre: str | None) -> Resultado:
        """/start sin código: queda pendiente y el organizador la aprueba o la rechaza por privado."""
        if tg_id in self.cfg.admins:   # el organizador no se pide permiso a sí mismo
            return Resultado(True, textos.ORGANIZADOR_START)
        self._exigir_usuario(username)
        with tx(self.conn):
            if self.inscrito(tg_id):
                raise ErrorJuego("Ya estás inscrito.")
            if self.partida()["estado"] != "inscripcion":
                raise ErrorJuego("La inscripción está cerrada.")
            previa = self.conn.execute("SELECT estado FROM solicitudes WHERE tg_id = ?", (tg_id,)).fetchone()
            if previa is not None and previa["estado"] == "pendiente":
                return Resultado(True, textos.SOLICITUD_PENDIENTE)
            if previa is not None:   # rechazada: no se vuelve a molestar al organizador
                raise ErrorJuego(textos.SOLICITUD_RECHAZADA)
            self.conn.execute("INSERT INTO solicitudes(tg_id, username, nombre_visible, ts) VALUES (?,?,?,?)",
                              (tg_id, username, nombre, iso(self._ahora())))
            for a in self.cfg.admins:
                self._emitir(f"privado:{a}", **self._aviso_solicitud(tg_id, username, nombre))
        return Resultado(True, textos.SOLICITUD_ENVIADA)

    @staticmethod
    def _aviso_solicitud(tg_id: int, username: str, nombre: str | None) -> dict:
        quien = f"@{username}" + (f" ({nombre})" if nombre else "")
        return {"texto": f"{quien} quiere jugar.",
                "teclado": [[["Aprobar", f"ins:si:{tg_id}"], ["Rechazar", f"ins:no:{tg_id}"]]]}

    def pendientes(self, admin: int) -> list[dict]:
        """Para /pendientes: el mismo aviso, con sus botones, de cada solicitud sin resolver."""
        self._es_admin(admin)
        return [self._aviso_solicitud(r["tg_id"], r["username"], r["nombre_visible"]) for r in self.conn.execute(
            "SELECT * FROM solicitudes WHERE estado = 'pendiente' ORDER BY ts, tg_id")]

    def resolver_solicitud(self, admin: int, tg_id: int, aprobar: bool) -> Resultado:
        self._es_admin(admin)
        with tx(self.conn):
            s = self.conn.execute("SELECT * FROM solicitudes WHERE tg_id = ?", (tg_id,)).fetchone()
            if s is None:
                raise ErrorJuego("Esa solicitud no existe.")
            if s["estado"] != "pendiente":
                return Resultado(False, f"La solicitud de @{s['username']} ya estaba {s['estado']}.")
            if aprobar:
                codigo = self._codigo_nuevo()
                try:
                    self._inscribir(tg_id, s["username"], s["nombre_visible"], codigo)
                except ErrorJuego as e:
                    raise ErrorJuego(f"No se puede aprobar a @{s['username']}: {e}") from None
                self._privado(tg_id, textos.INSCRITO)
            else:
                self._privado(tg_id, textos.SOLICITUD_RECHAZADA)
            estado = "aprobada" if aprobar else "rechazada"
            self.conn.execute("UPDATE solicitudes SET estado = ?, ts_resuelta = ?, por = ? WHERE tg_id = ?",
                              (estado, iso(self._ahora()), admin, tg_id))
        return Resultado(True, f"Solicitud de @{s['username']}: {estado}.")

    def _caducar_solicitudes(self):
        """Al cerrar la inscripción, las pendientes caducan y se avisa a quien las pidió."""
        ahora = iso(self._ahora())
        for r in self.conn.execute("SELECT tg_id FROM solicitudes WHERE estado = 'pendiente'").fetchall():
            self._privado(r["tg_id"], textos.SOLICITUD_CADUCADA)
        self.conn.execute("UPDATE solicitudes SET estado = 'caducada', ts_resuelta = ? WHERE estado = 'pendiente'",
                          (ahora,))

    def _enviar_enlace(self, tg_id: int):
        """D17: el enlace del grupo con solicitud de acceso. El despachador lo crea y lo pone."""
        self._emitir(f"privado:{tg_id}", texto=textos.ENLACE_GRUPO, enlace_grupo=True)

    def guardar_enlace(self, enlace: str):
        with tx(self.conn):
            self.conn.execute("UPDATE partida SET enlace_grupo = ?", (enlace,))

    def autor_de_mensaje(self, msg_id: int):
        """Autor de la oferta publicada en ese mensaje de Mercado, si lo es."""
        return self.conn.execute(
            "SELECT j.tg_id, j.username FROM ofertas o JOIN jugadores j ON j.tg_id = o.autor"
            " WHERE o.msg_mercado_id = ?", (msg_id,)).fetchone()

    def inscrito(self, tg_id: int) -> bool:
        return self.conn.execute("SELECT 1 FROM jugadores WHERE tg_id = ?", (tg_id,)).fetchone() is not None

    def actualizar_usuario(self, tg_id: int, username: str):
        """El handle vigente; los eventos guardan el que había en su momento."""
        with tx(self.conn):
            self.conn.execute("UPDATE jugadores SET username = ?, username_norm = ? WHERE tg_id = ?",
                              (username, normalizar(username), tg_id))

    def cerrar_inscripcion(self, admin: int, semilla: str | None = None, sal: str | None = None) -> Resultado:
        """`semilla` y `sal` solo se fijan en pruebas y simulaciones (reproducibles); en la partida, al azar."""
        self._es_admin(admin)
        with tx(self.conn):
            if self.partida()["estado"] != "inscripcion":
                raise ErrorJuego("La inscripción ya está cerrada.")
            n = self.conn.execute("SELECT COUNT(*) FROM jugadores").fetchone()[0]
            if self.cfg.modo == "real" and n < self.cfg.minimo_inscritos:
                self.conn.execute("UPDATE partida SET estado = 'plan_b'")
                self._caducar_solicitudes()
                msg = (f"Solo hay {n} inscritos (mínimo {self.cfg.minimo_inscritos}). "
                       "No se lanza el juego online: plan B (D8).")
                self._admins(msg)
                return Resultado(False, msg)
            if n < 3:
                # Decisión de diseño (2026-09-27): con 2 la coincidencia doble fuerte es inevitable
                # y el generador no la admite. No se le llama; la inscripción sigue abierta.
                raise ErrorJuego(f"Hacen falta al menos 3 jugadores para generar el reparto; ahora hay {n}.")
            p = self.parametros()
            m = self.partida()["medianoches"]
            if m + 1 != p.dias:
                # D36: la partida dura 4 noches; las fechas son configuración (D15) y tienen que dar eso.
                raise ErrorJuego(f"La partida tiene que durar {p.dias - 1} noches (D36) y las fechas de la "
                                 f"configuración dan {m}. Corrige arranque o cierre.")
            semilla = semilla or secrets.token_hex(16)
            sal = sal or secrets.token_hex(16)   # antes de generar: fija eventos y desempates (D31, §15.3)
            try:
                r = diario.generar(n, self.esc.perecedero, p, semilla, sal)
            except nucleo.ErrorGenerador as e:
                raise ErrorJuego(f"El generador ha fallado: {e}") from None
            base = ginforme.linea_base_diaria(n, self.esc.perecedero, p, semilla, 100)
            texto = ginforme.texto_diario(ginforme.informe_diario(r, p, sal, base), self.esc)
            reparto = {"encargos": [[{str(g): q for g, q in o.items()} for o in dia] for dia in r.encargos],
                       "dotaciones": r.dotaciones, "cantidad_inicial": r.cantidad_inicial,
                       "eventos": {str(k): {"tipo": v.tipo, "orden": list(v.orden)} for k, v in r.eventos.items()}}
            self.conn.execute(
                "UPDATE partida SET estado = 'generada', semilla_generador = ?, bien_alta_demanda = ?,"
                " reparto_json = ?, sal = ?",
                (semilla, self._bien(r.alta), json.dumps(reparto), sal))
            self._caducar_solicitudes()
            self._admins("Reparto generado.\n\n" + texto)
        return Resultado(True, f"Inscripción cerrada con {n} jugadores. Te envío el informe del generador.",
                         {"informe": texto})

    def parametros(self) -> Parametros:
        p = self.cfg.parametros or cargar_parametros(CONFIG_DIARIO)
        if self.cfg.tope_alta:
            p = p.con(tope_alta=self.cfg.tope_alta)
        if self.cfg.eventos is not None:
            p = p.con(eventos=self.cfg.eventos)
        return p

    def bloque_sorteo(self) -> int | None:
        """D38 a: altura del último bloque al arrancar + 6 por hora de partida + 72 de margen.
        Va en el génesis: nadie la elige después del cierre."""
        h = self.cfg.altura_bloque_arranque
        if h is None:
            return None
        horas = math.ceil((self.cfg.cierre - self.cfg.arranque).total_seconds() / 3600)
        return h + 6 * horas + 72

    def _filas_cantidades(self) -> list[tuple]:
        inicial = self._reparto()["cantidad_inicial"]
        return [(b.inicial, q * CENT) for b, q in zip(self.esc.bienes, inicial)]

    def arrancar(self, admin: int) -> Resultado:
        self._es_admin(admin)
        with tx(self.conn):
            p = self.partida()
            if p["estado"] != "generada":
                raise ErrorJuego("Primero hay que cerrar la inscripción y generar el reparto.")
            if self.cfg.modo == "real" and self.cfg.altura_bloque_arranque is None:
                raise ErrorJuego("Falta altura_bloque_arranque en la configuración: la altura del último bloque "
                                 "de Bitcoin ahora mismo (D38 a). Sin ella no hay sorteo comprobable.")
            reparto = json.loads(p["reparto_json"])
            jugadores = self.conn.execute("SELECT tg_id FROM jugadores ORDER BY num").fetchall()
            op = 0   # las dotaciones son la operación 0: la primera que ven los jugadores es la 1
            for k, (j, dot) in enumerate(zip(jugadores, reparto["dotaciones"])):
                for dia, encargos in enumerate(reparto["encargos"], start=1):
                    for g, q in encargos[k].items():
                        self.conn.execute("INSERT INTO encargos(tg_id, dia, bien, cantidad_c) VALUES (?,?,?,?)",
                                          (j["tg_id"], dia, self._bien(int(g)), q * CENT))
                for g, q in enumerate(dot):
                    if q:
                        self._evento("DOTACION", op, None, j["tg_id"], self._bien(g), q * CENT, 0)
            bloque = self.bloque_sorteo()
            genesis = export.hash_genesis_v2(export.filas_eventos(self.conn, 0), export.filas_encargos(self.conn),
                                             self._filas_cantidades(), len(reparto["eventos"]), bloque, p["sal"])
            self.conn.execute("UPDATE partida SET estado = 'en_juego', hash_genesis = ?, bloque_sorteo = ?",
                              (genesis, bloque))
            self._emitir("registro", texto=textos.arranque(genesis, bloque))
            for j in jugadores:
                t = j["tg_id"]
                self._privado(t, textos.inventario(self.esc, self.saldos(t)) + "\n\n"
                              + self._narrado(t, 1) + "\n\n"
                              + textos.ejemplo_oferta(*self._ejemplo(t)))
            self._marcar("narrado", 1)   # D39: el del día 1 va con el arranque
        return Resultado(True, f"Partida en juego. Génesis: {genesis}", {"genesis": genesis})

    def _narrado(self, tg_id: int, dia: int) -> str:
        """D32 y D39: el encargo del día contado como un pedido. La variante la elige la sal."""
        enc = self.encargo_de(tg_id, dia)
        lista = textos.lista_encargo(self.esc, enc)
        num = self._jugador(tg_id)["num"]
        variantes = self.esc.narrado or ("Tu encargo de hoy: {lista}.",)
        k = int(noche_diaria.azar(self.partida()["sal"], "narrado", dia, num) * len(variantes))
        return textos.encargo_del_dia(dia, self.dias_totales, variantes[k].format(lista=lista), self._hora_cierre())

    def _hora_cierre(self) -> str:
        return self.cfg.cierre.astimezone(calendario.ZONA).strftime("%H:%M")

    # --- grupo y reglamento ----------------------------------------------------------

    TEMAS = ("registro", "mercado", "cantina")
    # D22 (2026-10-02): con la Mini App, Registro y Cantina; Mercado solo se crea para el plan B.
    TEMAS_APP = ("registro", "cantina", "mercado")

    def temas(self) -> tuple[str, ...]:
        return self.TEMAS_APP if self.cfg.url_miniapp else self.TEMAS

    def ofertas_en_grupo(self) -> bool:
        """D22: con la Mini App las ofertas viven solo en la app, salvo con /plan_b on."""
        v = self.partida()["ofertas_en_grupo"]
        return (not self.cfg.url_miniapp) if v is None else bool(v)

    def plan_b(self, admin: int, args: str) -> Resultado:
        """D20 y D22: /plan_b on publica las ofertas en Mercado (y las abiertas, en bloque); off, solo en la
        app. Con la app, el tema Mercado solo existe para el plan B: hay que crearlo y ligarlo antes."""
        self._es_admin(admin)
        modo = args.strip().lower()
        if modo not in ("on", "off"):
            return Resultado(False, f"Uso: /plan_b on | off. Ahora está {'on' if self.ofertas_en_grupo() else 'off'}.")
        if modo == "on" and self.partida()["tema_mercado_id"] is None:
            return Resultado(False, "Primero crea el tema Mercado en el grupo y escribe /aqui mercado dentro. "
                                    "Después, /plan_b on.")
        with tx(self.conn):
            self.conn.execute("UPDATE partida SET ofertas_en_grupo = ?", (1 if modo == "on" else 0,))
            if modo == "off":
                return Resultado(True, "Plan B desactivado: las ofertas nuevas viven solo en la app.")
            abiertas = self.conn.execute(
                "SELECT * FROM ofertas WHERE estado = 'abierta' AND en_grupo = 0 ORDER BY id").fetchall()
            for o in abiertas:
                self.conn.execute("UPDATE ofertas SET en_grupo = 1 WHERE id = ?", (o["id"],))
                self._emitir("mercado", texto=self._texto_oferta(o), oferta_id=o["id"], boton=True)
        return Resultado(True, f"Plan B activado: las ofertas se publican en Mercado. "
                               f"Publicadas ahora {len(abiertas)} que estaban abiertas.")

    def fijar_tema(self, admin: int, chat_id: int, thread_id: int | None, tema: str) -> Resultado:
        """/aqui <tema>, escrito por el admin dentro del tema del foro."""
        self._es_admin(admin)
        tema = tema.strip().lower()
        if tema not in self.temas():
            raise ErrorJuego(f"Uso: /aqui {' | '.join(self.temas())} (dentro del tema).")
        if thread_id is None:
            raise ErrorJuego("Escríbelo dentro del tema del foro, no en General.")
        with tx(self.conn):
            grupo = self.partida()["chat_grupo_id"]
            if grupo is not None and grupo != chat_id:
                raise ErrorJuego("La partida ya está ligada a otro grupo.")
            self.conn.execute(f"UPDATE partida SET chat_grupo_id = ?, tema_{tema}_id = ?", (chat_id, thread_id))
            if grupo is None:
                for j in self.conn.execute("SELECT tg_id FROM jugadores ORDER BY num").fetchall():
                    self._enviar_enlace(j["tg_id"])
        return Resultado(True, f"Tema {tema} fijado.")

    def texto_reglamento(self) -> str:
        """El reglamento entero (/reglamento y pruebas). En General va partido: partes_reglamento."""
        return "\n\n".join(self.partes_reglamento())

    def partes_reglamento(self) -> list[str]:
        """Los dos mensajes que se publican y se fijan en General, en orden (reglamento.CORTE)."""
        plantilla = reglamento.PLANTILLA_APP.read_text(encoding="utf-8") if self.cfg.url_miniapp else None
        return reglamento.partes(
            self.esc, plantilla, bounty=self.cfg.bounty, fecha_inscripcion=self.cfg.fecha_inscripcion,
            fecha_charla=self.cfg.fecha_charla, fecha_arranque=calendario.formatear(self.cfg.arranque),
            fecha_cierre=calendario.formatear(self.cfg.cierre), dias_comercio=str(self.dias_totales),
            texto_noche=textos.reglamento_noche(self.esc, self.parametros().eventos, self.dias_totales - 1),
            unidades=str(self.parametros().unidades), hora_cierre=self._hora_cierre(),
            texto_abiertas=(f"puedes tener hasta {self.cfg.ofertas_abiertas_max} abiertas a la vez."
                            if self.cfg.ofertas_abiertas_max else "puedes tener varias abiertas a la vez."))

    def publicar_reglamento(self, admin: int) -> Resultado:
        self._es_admin(admin)
        if self.partida()["chat_grupo_id"] is None:
            raise ErrorJuego("Primero liga el grupo: escribe /aqui registro dentro del tema Registro.")
        partes = self.partes_reglamento()
        with tx(self.conn):
            for parte in partes:                 # en orden: la salida se envía por id
                self._emitir("general", texto=reglamento.a_html(parte), formato="html")
        if len(partes) == 1:
            return Resultado(True, "Reglamento enviado al grupo (General). Fíjalo a mano.")
        return Resultado(True, f"Reglamento enviado al grupo (General) en {len(partes)} mensajes. "
                               "Fíjalos a mano, los dos, en orden.")

    # --- comercio -----------------------------------------------------------------

    def _ejemplo(self, tg_id: int) -> tuple[str, str]:
        """(bien que tiene, bien que le falta o cualquier otro), para los ejemplos. Solo los ve él.
        D44: nunca el perecedero ni el de alta demanda, para no sembrar con el ejemplo cuál conviene."""
        saldos, encargo = self.saldos(tg_id), self.encargo_de(tg_id)
        nombre = {b.inicial: b.nombre for b in self.esc.bienes}
        alta = self.partida()["bien_alta_demanda"]
        validos = [b.inicial for b in self.esc.bienes if not b.perecedero and b.inicial != alta]
        tiene = sorted((b for b in validos if saldos.get(b, 0) >= CENT), key=lambda b: saldos.get(b, 0) < 2 * CENT)
        da = tiene[0] if tiene else validos[0]
        falta = [b for b in validos if b in encargo and saldos.get(b, 0) < encargo[b] and b != da]
        otros = [b for b in validos if b != da]
        return nombre[da], nombre[(falta or otros)[0]]

    def _con_ejemplo(self, tg_id: int, e: Exception, plantilla: str) -> Exception:
        if not self.inscrito(tg_id):
            return e
        da, pide = self._ejemplo(tg_id)
        return parseo.ErrorParseo(f"{e} Ejemplo con tus bienes: {plantilla.format(da=da.lower(), pide=pide.lower())}",
                                  getattr(e, "codigo", "peticion_invalida"))

    def ofrecer(self, tg_id: int, args: str) -> Resultado:
        try:
            o = parseo.parsear_ofrecer(args, self.esc)
        except parseo.ErrorParseo as e:
            raise self._con_ejemplo(tg_id, e, textos.EJEMPLO_OFRECER) from None
        return self.ofrecer_datos(tg_id, o)

    @staticmethod
    def visible(o, tg_id: int) -> bool:
        """Una oferta dirigida solo la ven su autor y su destinatario (feedback del piloto, 2026-10-05)."""
        return o["destinatario"] is None or tg_id in (o["autor"], o["destinatario"])

    def ofrecer_datos(self, tg_id: int, o: parseo.Oferta) -> Resultado:
        """Lo común a /ofrecer y al API de la Mini App: misma transacción, mismas reglas."""
        self._en_juego()
        with tx(self.conn):
            autor = self._jugador(tg_id)
            tope = self.cfg.ofertas_abiertas_max
            if tope is not None and self.conn.execute(
                    "SELECT COUNT(*) FROM ofertas WHERE autor = ? AND estado = 'abierta'", (tg_id,)).fetchone()[0] >= tope:
                raise ErrorJuego(f"Ya tienes {tope} ofertas abiertas, el máximo. Retira alguna antes de publicar otra.",
                                 "demasiadas_ofertas")
            dest = None
            if o.destinatario:
                d = self._por_usuario(o.destinatario)
                if d["tg_id"] == tg_id:
                    raise ErrorJuego("No puedes dirigirte una oferta a ti mismo.", "a_ti_mismo")
                dest = d
            en_grupo = self.ofertas_en_grupo()
            cur = self.conn.execute(
                "INSERT INTO ofertas(autor, da_bien, da_cant_c, pide_bien, pide_cant_c, destinatario,"
                " estado, ts_creada, en_grupo) VALUES (?,?,?,?,?,?, 'abierta', ?, ?)",
                (tg_id, self._bien(o.da_bien), o.da_cant, self._bien(o.pide_bien), o.pide_cant,
                 dest["tg_id"] if dest else None, iso(self._ahora()), int(en_grupo)))
            fila = self.conn.execute("SELECT * FROM ofertas WHERE id = ?", (cur.lastrowid,)).fetchone()
            if en_grupo:   # D22: con la Mini App, solo en la app salvo con /plan_b on
                texto = textos.oferta(self.esc, fila, autor["username"], dest["username"] if dest else None)
                # Una oferta dirigida no va al tablón público: solo a su destinatario, por privado.
                self._emitir(f"privado:{dest['tg_id']}" if dest else "mercado", texto=texto, oferta_id=fila["id"],
                             boton=True)
        return Resultado(True, f"Publicada la oferta #{fila['id']}.", {"oferta_id": fila["id"]})

    def _texto_oferta(self, o) -> str:
        autor = self._jugador(o["autor"])["username"]
        dest = self._jugador(o["destinatario"])["username"] if o["destinatario"] else None
        return textos.oferta(self.esc, o, autor, dest)

    def _cerrar_oferta(self, o, estado, motivo=None, por=None, op=None):
        self.conn.execute(
            "UPDATE ofertas SET estado = ?, ts_cerrada = ?, motivo_cierre = ?, operacion_id = ?"
            " WHERE id = ? AND estado = 'abierta'", (estado, iso(self._ahora()), motivo, op, o["id"]))
        if o["en_grupo"]:   # solo se edita lo que se publicó (en Mercado o, si es dirigida, al destinatario)
            self._emitir(f"privado:{o['destinatario']}" if o["destinatario"] else "mercado", editar_oferta=o["id"],
                         texto=textos.oferta_cerrada(self._texto_oferta(o), estado, por))

    def cancelar(self, tg_id: int, args: str) -> Resultado:
        return self.retirar_oferta(tg_id, parseo.parsear_cancelar(args))

    def retirar_oferta(self, tg_id: int, n: int) -> Resultado:
        self._en_juego()
        with tx(self.conn):
            o = self.conn.execute("SELECT * FROM ofertas WHERE id = ?", (n,)).fetchone()
            if o is None or o["autor"] != tg_id:
                oculta = o is None or not self.visible(o, tg_id)
                raise ErrorJuego(f"No tienes ninguna oferta #{n}.", "oferta_no_existe" if oculta else "no_es_tuya")
            if o["estado"] != "abierta":
                raise ErrorJuego(f"La oferta #{n} ya no está abierta.", "oferta_no_abierta")
            self._cerrar_oferta(o, "cancelada")
        return Resultado(True, f"Oferta #{n} retirada.")

    def aceptar(self, tg_id: int, oferta_id: int) -> Resultado:
        """Atómico: las dos patas o ninguna (spec §9). Regla de saldo de D14.6."""
        self._en_juego()
        with tx(self.conn):
            acept = self._jugador(tg_id)
            o = self.conn.execute("SELECT * FROM ofertas WHERE id = ?", (oferta_id,)).fetchone()
            if o is not None and not self.visible(o, tg_id):   # para un tercero, una dirigida no existe
                raise ErrorJuego(f"No existe la oferta #{oferta_id}.", "oferta_no_existe")
            if o is None or o["estado"] != "abierta":
                raise ErrorJuego("Esa oferta ya no está abierta.", "oferta_no_existe" if o is None else "oferta_no_abierta")
            if o["autor"] == tg_id:
                raise ErrorJuego("No puedes aceptar tu propia oferta.", "oferta_propia")
            if o["destinatario"] is not None and o["destinatario"] != tg_id:
                raise ErrorJuego("Esa oferta está dirigida a otra persona.", "oferta_dirigida_a_otro")
            autor = self._jugador(o["autor"])
            if self.saldo(o["autor"], o["da_bien"]) < o["da_cant_c"]:
                # Falla el autor: la oferta se cierra como fallida (D14.6).
                self._cerrar_oferta(o, "fallida", "saldo insuficiente del autor")
                self._privado(o["autor"], f"Tu oferta #{o['id']} se ha cerrado: @{acept['username']} "
                              "la aceptó, pero ya no tenías lo que ofrecías.")
                return Resultado(False, f"La oferta #{o['id']} ha fallado: su autor ya no tiene lo que "
                                 "ofrecía. Se ha cerrado.", {"error": "autor_sin_saldo"})
            if self.saldo(tg_id, o["pide_bien"]) < o["pide_cant_c"]:
                # Falla el aceptante: aviso solo a él, la oferta sigue abierta (D14.6).
                tengo = self.saldo(tg_id, o["pide_bien"])
                raise ErrorJuego(
                    f"Te falta {textos.cantidad(self.esc, o['pide_cant_c'] - tengo, o['pide_bien'])}: la oferta pide "
                    f"{textos.cantidad(self.esc, o['pide_cant_c'], o['pide_bien'])} y tienes {formatear(tengo)}. "
                    "La oferta sigue abierta.", "saldo_insuficiente")
            op = self._nueva_operacion()
            dia = self._dia(self._ahora())
            self._evento("INTERCAMBIO", op, o["autor"], tg_id, o["da_bien"], o["da_cant_c"], dia, o["id"])
            self._evento("INTERCAMBIO", op, tg_id, o["autor"], o["pide_bien"], o["pide_cant_c"], dia, o["id"])
            self._cerrar_oferta(o, "aceptada", por=acept["username"], op=op)
            num = self._publicar(op)
            self._emitir("registro", texto=textos.registro_intercambio(
                self.esc, num, autor["username"], acept["username"], o))
            self._privado(o["autor"], f"@{acept['username']} ha aceptado tu oferta #{o['id']}.")
        return Resultado(True, f"Hecho: operación {num}.", {"operacion_id": op, "numero": num})

    def _parsear_dar(self, tg_id: int, args: str):
        try:
            return parseo.parsear_dar(args, self.esc)
        except parseo.ErrorParseo as e:
            raise self._con_ejemplo(tg_id, e, "/dar @usuario 1 {da}") from None

    def preparar_dar(self, tg_id: int, args: str) -> tuple[int, str]:
        """Mejora de uso 6: /dar no tiene vuelta atrás, así que primero se pide un «Sí»."""
        d = self._parsear_dar(tg_id, args)
        self._en_juego()
        with tx(self.conn):
            self._jugador(tg_id)
            a = self._por_usuario(d.destinatario)
            if a["tg_id"] == tg_id:
                raise ErrorJuego("No puedes darte algo a ti mismo.", "a_ti_mismo")
            bien = self._bien(d.bien)
            if self.saldo(tg_id, bien) < d.cant:
                raise ErrorJuego(f"No tienes {textos.cantidad(self.esc, d.cant, bien)}.", "saldo_insuficiente")
            cid = self._confirmacion(tg_id, "dar", args)
        return cid, (f"¿Das {textos.cantidad(self.esc, d.cant, bien)} a @{a['username']} sin pedir nada a cambio? "
                     "No tiene vuelta atrás.")

    def preparar_oferta(self, tg_id: int, args: str) -> tuple[int, str]:
        """El asistente de /ofrecer termina aquí: la oferta se publica al confirmar."""
        o = parseo.parsear_ofrecer(args, self.esc)
        self._en_juego()
        with tx(self.conn):
            self._jugador(tg_id)
            cid = self._confirmacion(tg_id, "ofrecer", args)
        return cid, (f"¿Publico en Mercado esta oferta: das {textos.cantidad(self.esc, o.da_cant, self._bien(o.da_bien))} "
                     f"por {textos.cantidad(self.esc, o.pide_cant, self._bien(o.pide_bien))}?")

    def _confirmacion(self, tg_id: int, tipo: str, args: str) -> int:
        return self.conn.execute("INSERT INTO confirmaciones(tg_id, tipo, args, ts) VALUES (?,?,?,?)",
                                 (tg_id, tipo, args, iso(self._ahora()))).lastrowid

    def confirmar(self, tg_id: int, cid: int, si: bool) -> Resultado:
        """Un botón de confirmación vale una sola vez, y solo para quien lo pidió."""
        with tx(self.conn):
            c = self.conn.execute("SELECT * FROM confirmaciones WHERE id = ?", (cid,)).fetchone()
            if c is None or c["tg_id"] != tg_id or c["estado"] != "pendiente":
                raise ErrorJuego("Ese botón ya no vale.", "boton_caducado")
            self.conn.execute("UPDATE confirmaciones SET estado = ? WHERE id = ?",
                              ("hecha" if si else "descartada", cid))
        if not si:
            return Resultado(False, "Vale, no hago nada.")
        try:
            r = self.dar(tg_id, c["args"]) if c["tipo"] == "dar" else self.ofrecer(tg_id, c["args"])
        except (ErrorJuego, parseo.ErrorParseo):
            with tx(self.conn):
                self.conn.execute("UPDATE confirmaciones SET estado = 'descartada' WHERE id = ?", (cid,))
            raise
        return r

    def dar(self, tg_id: int, args: str) -> Resultado:
        return self.dar_datos(tg_id, self._parsear_dar(tg_id, args))

    def dar_datos(self, tg_id: int, d: parseo.Dar) -> Resultado:
        """Lo común a /dar (tras su confirmación) y al API de la Mini App."""
        self._en_juego()
        with tx(self.conn):
            de = self._jugador(tg_id)
            a = self._por_usuario(d.destinatario)
            if a["tg_id"] == tg_id:
                raise ErrorJuego("No puedes darte algo a ti mismo.", "a_ti_mismo")
            bien = self._bien(d.bien)
            if self.saldo(tg_id, bien) < d.cant:
                raise ErrorJuego(f"No tienes {textos.cantidad(self.esc, d.cant, bien)}.", "saldo_insuficiente")
            op = self._nueva_operacion()
            self._evento("TRANSFERENCIA", op, tg_id, a["tg_id"], bien, d.cant, self._dia(self._ahora()))
            num = self._publicar(op)
            self._emitir("registro", texto=textos.registro_transferencia(
                self.esc, num, de["username"], a["username"], d.cant, bien))
            self._privado(a["tg_id"], f"@{de['username']} te ha dado {textos.cantidad(self.esc, d.cant, bien)}.")
        return Resultado(True, f"Hecho: operación {num}.", {"operacion_id": op, "numero": num})

    # --- consultas ----------------------------------------------------------------

    def inventario(self, tg_id: int) -> str:
        self._jugador(tg_id)
        return textos.inventario(self.esc, self.saldos(tg_id), self.encargo_de(tg_id))

    def encargo(self, tg_id: int) -> str:
        """/encargo (y su sinónimo /objetivo): el encargo vigente, con lo que falta (D28, D39)."""
        self._jugador(tg_id)
        dia = self.dia_de_encargo()
        if dia == 0:
            return "Todavía no hay encargo: llega al arrancar la partida."
        return textos.encargo(self.esc, dia, self.dias_totales, self.encargo_de(tg_id, dia), self.saldos(tg_id),
                              self._hora_cierre(), cerrada=self.partida()["estado"] == "cerrada")

    def clasificacion_privada(self, tg_id: int) -> str:
        """/clasificacion por privado: la misma que publica el Registro tras la última noche hecha
        (o la final, tras el cierre), más los días que lleva quien pregunta (D35, D38 c, D40 b)."""
        self._jugador(tg_id)
        p = self.partida()
        if p["estado"] in ("inscripcion", "plan_b", "generada"):
            return "Todavía no hay clasificación: la partida no ha empezado."
        cerrada = p["estado"] == "cerrada"
        n = self.dias_totales if cerrada else self.conn.execute(
            "SELECT COUNT(*) FROM tareas WHERE nombre = 'medianoche'").fetchone()[0]
        if n == 0:
            return "Todavía no hay clasificación: sale tras la primera medianoche."
        filas = self.clasificacion(n)
        mio = next(f for f in filas if f["tg_id"] == tg_id)
        return (textos.clasificacion(filas, n, self.dias_totales, final=cerrada) + "\n\n"
                + f"Tú llevas {textos.plural(mio['dias'], 'día cumplido', 'días cumplidos')} de {n}.")

    def mercado(self, tg_id: int | None = None) -> str:
        """Ofertas abiertas que puede ver tg_id (las dirigidas, solo su autor y su destinatario)."""
        filas = [o for o in self.conn.execute("SELECT * FROM ofertas WHERE estado = 'abierta' ORDER BY id")
                 if tg_id is None or self.visible(o, tg_id)]
        if not filas:
            return "No hay ofertas abiertas."
        lineas, largo = [], 0
        for o in filas:
            t = self._texto_oferta(o)
            if largo + len(t) > 3500:   # Telegram corta a 4096 caracteres
                lineas.append(f"... y {len(filas) - len(lineas)} más.")
                break
            lineas.append(t)
            largo += len(t) + 1
        return "Ofertas abiertas:\n" + "\n".join(lineas)

    # --- administración -----------------------------------------------------------------

    def ajuste(self, admin: int, args: str) -> Resultado:
        self._es_admin(admin)
        aj = parseo.parsear_ajuste(args, self.esc)
        self._al_dia()
        with tx(self.conn):
            if self.partida()["estado"] not in ("en_juego", "pausada"):
                raise ErrorJuego("Solo hay ajustes con la partida en juego o en pausa.")
            j = self._por_usuario(aj.destinatario)
            bien = self._bien(aj.bien)
            if aj.cant < 0 and self.saldo(j["tg_id"], bien) < -aj.cant:
                raise ErrorJuego("El ajuste dejaría el saldo en negativo.")
            op = self._nueva_operacion()
            de, a = (j["tg_id"], None) if aj.cant < 0 else (None, j["tg_id"])
            self._evento("AJUSTE", op, de, a, bien, abs(aj.cant), self._dia(self._ahora()), motivo=aj.motivo)
            num = self._publicar(op)
            self._emitir("registro", texto=textos.registro_ajuste(
                self.esc, num, j["username"], aj.cant, bien, aj.motivo))
        return Resultado(True, f"Ajuste registrado: operación {num}.")

    def pausar(self, admin: int) -> Resultado:
        self._es_admin(admin)
        self._al_dia()
        with tx(self.conn):
            if self.partida()["estado"] != "en_juego":
                raise ErrorJuego("La partida no está en juego.", "partida_no_en_juego")
            self.conn.execute("UPDATE partida SET estado = 'pausada'")
            self._emitir("registro", texto="Partida en pausa. Las medianoches siguen su curso.")
        return Resultado(True, "Partida en pausa.")

    def reanudar(self, admin: int) -> Resultado:
        self._es_admin(admin)
        self._al_dia()
        with tx(self.conn):
            if self.partida()["estado"] != "pausada":
                raise ErrorJuego("La partida no está en pausa.")
            self.conn.execute("UPDATE partida SET estado = 'en_juego'")
            self._emitir("registro", texto="Se reanuda la partida.")
        return Resultado(True, "Partida reanudada.")

    # --- tiempo: medianoches y cierre (plan 4.4) -----------------------------------

    def _medianoches_debidas(self, hasta: datetime) -> list[int]:
        """Días N cuya medianoche de cierre (inicio del día N+1) ya ha pasado."""
        a = self.cfg.arranque.astimezone(calendario.ZONA).date()
        m = self.partida()["medianoches"]
        return [n for n in range(1, m + 1) if calendario.medianoche(a + timedelta(days=n)) <= hasta]

    def _hecha(self, nombre: str, clave) -> bool:
        return self.conn.execute("SELECT 1 FROM tareas WHERE nombre = ? AND clave = ?",
                                 (nombre, str(clave))).fetchone() is not None

    def _marcar(self, nombre: str, clave):
        self.conn.execute("INSERT INTO tareas(nombre, clave, ts_ejecucion) VALUES (?,?,?)",
                          (nombre, str(clave), iso(self._ahora())))

    def _al_dia(self):
        """Ejecuta, en orden, las medianoches, el mensaje de la mañana, el aviso de las 20:00 y el
        cierre que ya tocan."""
        estado = self.partida()["estado"]
        if estado == "cerrada":
            self._tras_cierre()
            return
        if estado not in ("en_juego", "pausada"):
            return
        ahora = self._ahora()
        for n in self._medianoches_debidas(ahora):
            if not self._hecha("medianoche", n):
                self._medianoche(n)
            if not self._hecha("backup", n):
                self._backup(n)
        if ahora < self.cfg.cierre:
            self._mananas(ahora)
            self._avisos_tarde(ahora)
        if ahora >= self.cfg.cierre:
            self._cerrar()
            self._tras_cierre()

    def hora_narrado(self, dia: int) -> datetime:
        """D39: el mensaje narrado del día llega a las 08:00 de Madrid."""
        fecha = self.cfg.arranque.astimezone(calendario.ZONA).date() + timedelta(days=dia - 1)
        return datetime.combine(fecha, time(8, 0), tzinfo=calendario.ZONA)

    def _mananas(self, ahora: datetime):
        """Mensajes de la mañana (D39), idempotentes en `tareas` (clave = día). Cada uno lleva lo de
        la noche anterior y el encargo narrado del día. Si el bot estuvo caído, al volver se envía
        solo el del día en curso: los atrasados se marcan sin enviar. Nunca después del cierre."""
        pendientes = [d for d in range(2, self.dias_totales + 1)
                      if ahora >= self.hora_narrado(d) and self._hecha("medianoche", d - 1)
                      and not self._hecha("narrado", d)]
        for d in pendientes:
            with tx(self.conn):
                if self._hecha("narrado", d):
                    continue
                if d == pendientes[-1]:
                    for t in self._jugadores():
                        self._privado(t, self._resumen_noche(t, d - 1) + "\n\n" + self._narrado(t, d))
                self._marcar("narrado", d)

    def hora_aviso(self, dia: int) -> datetime:
        """D42: el aviso de lo que falta llega a las 20:00 de Madrid, también el último día."""
        fecha = self.cfg.arranque.astimezone(calendario.ZONA).date() + timedelta(days=dia - 1)
        return datetime.combine(fecha, time(20, 0), tzinfo=calendario.ZONA)

    def _avisos_tarde(self, ahora: datetime):
        """D42: a las 20:00, por privado y solo a quien no tiene completo el encargo del día, lo que
        le falta a él. Idempotente en `tareas` (clave = día). Si el bot estuvo caído, al volver se
        envía solo si el encargo de ese día sigue vigente (antes de su medianoche o del cierre)."""
        pendientes = [d for d in range(1, self.dias_totales + 1)
                      if ahora >= self.hora_aviso(d) and not self._hecha("aviso_tarde", d)]
        for d in pendientes:
            with tx(self.conn):
                if self._hecha("aviso_tarde", d):
                    continue
                if d == pendientes[-1] and self.dia_de_encargo() == d:
                    for t in self._jugadores():
                        saldos = self.saldos(t)
                        falta = {b: c - saldos.get(b, 0) for b, c in self.encargo_de(t, d).items()
                                 if saldos.get(b, 0) < c}
                        if falta:
                            self._privado(t, textos.aviso_tarde(self.esc, d, self.dias_totales, falta,
                                                                self._hora_cierre()))
                self._marcar("aviso_tarde", d)

    def _resumen_noche(self, tg_id: int, n: int) -> str:
        """Lo de la noche n de este jugador, leído del libro: entrega, deterioro, reposición y evento.
        Solo por privado: los inventarios no se publican."""
        evs = self.conn.execute("SELECT * FROM eventos WHERE dia = ? AND (de = ? OR a = ?) AND tipo IN "
                                "('ENTREGA', 'DERRETIDO', 'REPOSICION', 'EVENTO') ORDER BY id",
                                (n, tg_id, tg_id)).fetchall()
        dias = len(self.dias_cumplidos(n)[tg_id])
        return textos.resumen_noche(self.esc, n, evs, dias, self._falto(tg_id, n))

    def _falto(self, tg_id: int, n: int) -> dict[str, tuple[int, int]]:
        """D43: bienes del encargo del día n que le faltaban a medianoche: inicial -> (tenía, pedía),
        en centésimas. Lo que tenía se lee del libro: todo lo anterior a la noche n (lo del día
        n+1, como los intercambios de madrugada, no cuenta). Vacío si lo tenía completo."""
        tenia = {r["bien"]: r["c"] for r in self.conn.execute(
            "SELECT bien, SUM(CASE WHEN a = :t THEN cantidad_c ELSE -cantidad_c END) AS c FROM eventos"
            " WHERE (de = :t OR a = :t) AND (dia < :n OR (dia = :n AND tipo NOT IN"
            " ('ENTREGA', 'DERRETIDO', 'REPOSICION', 'EVENTO'))) GROUP BY bien", {"t": tg_id, "n": n})}
        return {b: (tenia.get(b, 0), c) for b, c in self.encargo_de(tg_id, n).items() if tenia.get(b, 0) < c}

    def tick(self):
        """Lo llama el programador de tareas (y cualquier operación, vía _al_dia)."""
        self._al_dia()

    def _caducar_ofertas(self):
        for o in self.conn.execute("SELECT * FROM ofertas WHERE estado = 'abierta'").fetchall():
            self._cerrar_oferta(o, "caducada")

    def _hash_dia(self, n: int):
        prev = (self.partida()["hash_genesis"] if n == 1 else
                self.conn.execute("SELECT hash FROM hashes WHERE dia = ?", (n - 1,)).fetchone()[0])
        filas = export.filas_eventos(self.conn, n)
        h = export.hash_dia(prev, filas)
        self.conn.execute(
            "INSERT INTO hashes(dia, primer_evento, ultimo_evento, hash_prev, hash, ts) VALUES (?,?,?,?,?,?)",
            (n, filas[0][0] if filas else None, filas[-1][0] if filas else None, prev, h, iso(self._ahora())))
        self._emitir("registro", texto=f"Hash del día {n}: {h}")
        return h

    def _actividad(self, desde_dia: int, hasta_dia: int) -> tuple[int, int]:
        """(operaciones, jugadores activos): INTERCAMBIO y TRANSFERENCIA; activo = parte en alguna."""
        ops = self.conn.execute(
            "SELECT COUNT(DISTINCT operacion_id) FROM eventos WHERE tipo IN ('INTERCAMBIO','TRANSFERENCIA')"
            " AND dia BETWEEN ? AND ?", (desde_dia, hasta_dia)).fetchone()[0]
        activos = self.conn.execute(
            "SELECT COUNT(DISTINCT j) FROM (SELECT de AS j FROM eventos WHERE tipo IN ('INTERCAMBIO','TRANSFERENCIA')"
            " AND dia BETWEEN ? AND ? UNION SELECT a FROM eventos WHERE tipo IN ('INTERCAMBIO','TRANSFERENCIA')"
            " AND dia BETWEEN ? AND ?)", (desde_dia, hasta_dia, desde_dia, hasta_dia)).fetchone()[0]
        return ops, activos

    def _medianoche(self, n: int):
        """Cierra el día n (D28-D31, plan §15.4). Una transacción: o se hace entera o no se hace
        (idempotente). Orden: ofertas caducadas, entrega, deterioro, reposición hasta la cantidad
        inicial, evento si toca, hash, resumen y clasificación. Lo calcula noche_diaria (puro);
        aquí solo se escribe en el libro."""
        with tx(self.conn):
            if self._hecha("medianoche", n):
                return
            self._caducar_ofertas()
            jugadores = self._jugadores()
            encargos = self._encargos_por_dia(jugadores)
            rep = self._reparto()
            t = self._tenencias(jugadores)
            recibido = self._recibido(jugadores)
            res = noche_diaria.noche(self.partida()["sal"], n, t, encargos, rep["cantidad_inicial"],
                                     self.esc.perecedero, rep["eventos"], recibido)
            self._entregar(jugadores, encargos[n - 1], res.entregaron, n)
            per = self._bien(self.esc.perecedero)
            self._escribir("DERRETIDO", n, [(jugadores[i], per, -p) for i, p in enumerate(res.deterioro_c)])
            self._escribir("REPOSICION", n, [(jugadores[i], self._bien(b), x * CENT)
                                             for i, fila in enumerate(res.reposicion) for b, x in enumerate(fila)],
                           motivo="reposicion")
            if res.evento is not None:
                ev = res.evento
                self._escribir("EVENTO", n, [(jugadores[i], self._bien(ev.bien), c) for i, c in enumerate(ev.deltas_c)],
                               motivo=ev.motivo)
                self._emitir("registro", texto=textos.anuncio_evento(self.esc, n, ev.motivo, self._bien(ev.bien)))
            if self._tenencias(jugadores) != t:
                # El libro tiene que quedar exactamente como la noche calculada; si no, no se escribe nada.
                raise RuntimeError(f"la noche {n} no cuadra con el libro")
            self._hash_dia(n)
            ops, activos = self._actividad(n, n)
            self._emitir("registro", texto=textos.resumen_dia(n, ops, activos))
            self._emitir("registro", texto=textos.clasificacion(self.clasificacion(n), n, self.dias_totales))
            if n == self.cfg.control_dia:
                self._control(n)
            self._marcar("medianoche", n)

    def _recibido(self, jugadores: list[int]) -> list[list[int]]:
        """Unidades de reposición recibidas hasta ahora, por jugador y bien (para la equidad, D29)."""
        indice = {b.inicial: i for i, b in enumerate(self.esc.bienes)}
        pos = {t: k for k, t in enumerate(jugadores)}
        out = [[0] * len(self.esc.bienes) for _ in jugadores]
        for r in self.conn.execute("SELECT a, bien, SUM(cantidad_c) AS c FROM eventos WHERE tipo = 'REPOSICION'"
                                   " GROUP BY a, bien"):
            out[pos[r["a"]]][indice[r["bien"]]] = r["c"] // CENT
        return out

    def _entregar(self, jugadores: list[int], encargos_dia: list[dict[int, int]], entregaron: list[bool], dia: int):
        """D28: quien tiene completo su encargo del día lo entrega (se consume); a los demás, nada."""
        self._escribir("ENTREGA", dia, [(jugadores[i], self._bien(b), -q * CENT)
                                        for i, si in enumerate(entregaron) if si for b, q in encargos_dia[i].items()])

    def _escribir(self, tipo: str, dia: int, movimientos: list[tuple[int, str, int]], motivo: str | None = None):
        """Movimientos de la noche al libro, en una operación: (tg_id, bien, centésimas con signo).
        Negativo: sale del jugador (de); positivo: le llega (a). Los ceros no se escriben."""
        movimientos = [m for m in movimientos if m[2]]
        if not movimientos:
            return
        op = self._nueva_operacion()
        for t, bien, c in movimientos:
            de, a = (t, None) if c < 0 else (None, t)
            self._evento(tipo, op, de, a, bien, abs(c), dia, motivo=motivo)

    def _control(self, n: int):
        """D8, segundo control. Solo al admin, nunca al grupo."""
        inscritos = self.conn.execute("SELECT COUNT(*) FROM jugadores").fetchone()[0]
        ops, activos = self._actividad(1, n)
        frac = activos / inscritos if inscritos else 0
        por = ops / inscritos if inscritos else 0
        alerta = frac < self.cfg.control_fraccion_activos or por < self.cfg.control_ops_por_inscrito
        self._admins(
            f"Control del día {n} (D8): {activos}/{inscritos} inscritos con alguna operación "
            f"({frac:.0%}), {textos.plural(ops, 'operación', 'operaciones')} ({por:.2f} por inscrito). "
            + ("POR DEBAJO DEL UMBRAL: preparar el plan B." if alerta else "Por encima del umbral."))

    def _backup(self, n: int | str):
        """Copia en data/<partida>/backups/*.sqlite: ahí la recoge la copia de seguridad externa."""
        destino = Path(self.cfg.dir_datos) / "backups"
        destino.mkdir(parents=True, exist_ok=True)
        nombre = f"partida-dia-{n}.sqlite" if isinstance(n, int) else f"partida-{n}.sqlite"
        dst = sqlite3.connect(destino / nombre)
        try:
            self.conn.backup(dst)
        finally:
            dst.close()
        with tx(self.conn):
            if not self._hecha("backup", n):
                self._marcar("backup", n)

    def _cerrar(self):
        """Cierre (spec §11, D15, D36): congela, caduca ofertas, entrega del último día, hash del
        último día, clasificación final y papeletas del sorteo (D34)."""
        with tx(self.conn):
            if self.partida()["estado"] == "cerrada":
                return
            n = self.dias_totales
            self._caducar_ofertas()
            self.conn.execute("UPDATE partida SET estado = 'cerrada'")
            if not self.conn.execute("SELECT 1 FROM hashes WHERE dia = ?", (n,)).fetchone():
                jugadores = self._jugadores()
                hoy = self._encargos_por_dia(jugadores)[n - 1]
                self._entregar(jugadores, hoy, noche_diaria.entregas(self._tenencias(jugadores), hoy), n)
                self._hash_dia(n)
            ops, activos = self._actividad(n, n)
            self._emitir("registro", texto=textos.resumen_dia(n, ops, activos))
            clas = self.clasificacion(n)
            self._emitir("registro", texto=textos.clasificacion(clas, n, n, final=True))
            for f in clas:
                self._privado(f["tg_id"], textos.cierre_privado(f["dias"], n, f["tg_id"] in self._entregaron(n),
                                                                f["num"]))
            self._marcar("cierre", n)
            self._emitir("registro", texto=textos.papeletas(clas, self.partida()["bloque_sorteo"]))

    def _entregaron(self, dia: int) -> set[int]:
        return {r["de"] for r in self.conn.execute("SELECT DISTINCT de FROM eventos WHERE tipo = 'ENTREGA' AND dia = ?",
                                                   (dia,))}

    def _tras_cierre(self):
        """Export y copia final. Idempotente: si el proceso cae después del cierre y antes
        de esto, se completa al volver, sin repetir el cierre ni sus mensajes."""
        if not self._hecha("export", "cierre"):
            self.exportar()
            with tx(self.conn):
                if not self._hecha("export", "cierre"):
                    self._marcar("export", "cierre")
        if not self._hecha("backup", "cierre"):
            self._backup("cierre")

    def papeletas(self) -> list[tuple[int, int]]:
        """D34: (num, papeletas) de quien ha cumplido algún día, por num. Una por día cumplido."""
        num = {r["tg_id"]: r["num"] for r in self.conn.execute("SELECT tg_id, num FROM jugadores")}
        return sorted((num[t], len(d)) for t, d in self.dias_cumplidos().items() if d)

    def exportar(self) -> Path:
        """Ficheros para la autopsia y la verificación, en data/ (contienen handles)."""
        out = Path(self.cfg.dir_datos) / "export"
        out.mkdir(parents=True, exist_ok=True)
        (out / "eventos.csv").write_bytes(export.export_eventos(export.filas_eventos(self.conn)))
        (out / "encargos.csv").write_bytes(export.export_encargos(export.filas_encargos(self.conn)))
        p = self.partida()
        (out / "cantidades.csv").write_bytes(export.export_cantidades(self._filas_cantidades()))
        (out / "genesis.csv").write_bytes(export.export_genesis(len(self._reparto()["eventos"]), p["bloque_sorteo"]))
        (out / "papeletas.csv").write_bytes(export.export_papeletas(self.papeletas()))
        filas = self.conn.execute("SELECT dia, hash_prev, hash FROM hashes ORDER BY dia").fetchall()
        (out / "hashes.csv").write_text("dia,hash_prev,hash\n" + "".join(
            f"{r['dia']},{r['hash_prev']},{r['hash']}\n" for r in filas), encoding="utf-8")
        (out / "publicadas.csv").write_text("numero,operacion_id\n" + "".join(
            f"{r['numero']},{r['operacion_id']}\n" for r in self.conn.execute(
                "SELECT numero, operacion_id FROM publicadas ORDER BY numero")), encoding="utf-8")
        (out / "jugadores.csv").write_text("num,username\n" + "".join(
            f"{r['num']},{r['username']}\n" for r in self.conn.execute(
                "SELECT num, username FROM jugadores ORDER BY num")), encoding="utf-8")
        return out

"""SQLite de la partida (plan técnico 2.3 y, para el juego v2, 15.2).

La fuente de verdad es la tabla eventos, que solo admite INSERT. El saldo es
una vista que suma eventos. Un trigger impide, además, cualquier saldo negativo.

Juego v2 (D28): un encargo por jugador y día en `encargos`; tipos ENTREGA (lo que se
consume al cumplir el encargo del día) y REPOSICION (D29). INGRESO era del piloto C y
ya no se escribe; solo se lee en los exports v1 (almacen/export.py).
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

TIPOS = ("DOTACION", "INTERCAMBIO", "TRANSFERENCIA", "DERRETIDO", "AJUSTE", "ENTREGA", "REPOSICION", "EVENTO")

ESQUEMA = f"""
CREATE TABLE IF NOT EXISTS partida(
  id INTEGER PRIMARY KEY CHECK (id = 1),
  escenario_id TEXT NOT NULL,
  modo TEXT NOT NULL CHECK (modo IN ('piloto', 'real')),
  estado TEXT NOT NULL CHECK (estado IN
    ('inscripcion', 'plan_b', 'generada', 'en_juego', 'pausada', 'cerrada')),
  ts_arranque TEXT NOT NULL,
  ts_cierre TEXT NOT NULL,
  medianoches INTEGER,
  bien_alta_demanda TEXT,
  semilla_generador TEXT,
  sal TEXT,
  hash_genesis TEXT,
  reparto_json TEXT,
  bloque_sorteo INTEGER,     -- D38 a: altura del bloque de Bitcoin del sorteo, comprometida en el génesis
  chat_grupo_id INTEGER,
  tema_registro_id INTEGER,
  tema_mercado_id INTEGER,
  tema_cantina_id INTEGER,
  enlace_grupo TEXT,
  ofertas_en_grupo INTEGER   -- D22: NULL = según la config (sin app, sí); 1/0 = /plan_b on/off
);

CREATE TABLE IF NOT EXISTS codigos(
  codigo TEXT PRIMARY KEY,
  tg_id INTEGER UNIQUE,
  ts_uso TEXT
);

-- D48: /start sin código. El organizador aprueba o rechaza por privado; al aprobar se crea un
-- código interno y se inscribe como con uno entregado (codigos.tg_id = solicitudes.tg_id).
CREATE TABLE IF NOT EXISTS solicitudes(
  tg_id INTEGER PRIMARY KEY,
  username TEXT NOT NULL,
  nombre_visible TEXT,
  ts TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'aprobada', 'rechazada', 'caducada')),
  ts_resuelta TEXT,
  por INTEGER                -- organizador que la resolvió
);

CREATE TABLE IF NOT EXISTS jugadores(
  tg_id INTEGER PRIMARY KEY,
  num INTEGER NOT NULL UNIQUE,
  username TEXT NOT NULL,
  username_norm TEXT NOT NULL UNIQUE,
  nombre_visible TEXT,
  codigo TEXT NOT NULL UNIQUE REFERENCES codigos(codigo),
  ts_inscripcion TEXT NOT NULL
);

-- D28: el encargo de cada jugador para cada día (1..5), todos insertados al arrancar y
-- comprometidos en el génesis. El de un día solo se muestra desde su medianoche.
CREATE TABLE IF NOT EXISTS encargos(
  tg_id INTEGER NOT NULL REFERENCES jugadores(tg_id),
  dia INTEGER NOT NULL CHECK (dia >= 1),
  bien TEXT NOT NULL,
  cantidad_c INTEGER NOT NULL CHECK (cantidad_c > 0),
  PRIMARY KEY (tg_id, dia, bien)
);

CREATE TABLE IF NOT EXISTS eventos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  dia INTEGER NOT NULL CHECK (dia >= 0),
  tipo TEXT NOT NULL CHECK (tipo IN ({", ".join(f"'{t}'" for t in TIPOS)})),
  operacion_id INTEGER NOT NULL,
  de INTEGER REFERENCES jugadores(tg_id),
  a INTEGER REFERENCES jugadores(tg_id),
  bien TEXT NOT NULL,
  cantidad_c INTEGER NOT NULL CHECK (cantidad_c > 0),
  oferta_id INTEGER,
  motivo TEXT,
  username_de TEXT,
  username_a TEXT,
  CHECK (de IS NOT NULL OR a IS NOT NULL),
  CHECK (de IS NULL OR a IS NULL OR de != a),
  CHECK (tipo != 'AJUSTE' OR motivo IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS eventos_dia ON eventos(dia);

CREATE TRIGGER IF NOT EXISTS eventos_sin_update BEFORE UPDATE ON eventos
BEGIN SELECT RAISE(ABORT, 'eventos solo admite INSERT'); END;
CREATE TRIGGER IF NOT EXISTS eventos_sin_delete BEFORE DELETE ON eventos
BEGIN SELECT RAISE(ABORT, 'eventos solo admite INSERT'); END;

CREATE VIEW IF NOT EXISTS saldos AS
  SELECT tg_id, bien, SUM(c) AS cantidad_c FROM (
    SELECT a AS tg_id, bien, cantidad_c AS c FROM eventos WHERE a IS NOT NULL
    UNION ALL
    SELECT de AS tg_id, bien, -cantidad_c AS c FROM eventos WHERE de IS NOT NULL)
  GROUP BY tg_id, bien;

CREATE TRIGGER IF NOT EXISTS saldo_no_negativo AFTER INSERT ON eventos
WHEN NEW.de IS NOT NULL AND
  (SELECT cantidad_c FROM saldos WHERE tg_id = NEW.de AND bien = NEW.bien) < 0
BEGIN SELECT RAISE(ABORT, 'saldo negativo'); END;

CREATE TABLE IF NOT EXISTS ofertas(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  autor INTEGER NOT NULL REFERENCES jugadores(tg_id),
  da_bien TEXT NOT NULL,
  da_cant_c INTEGER NOT NULL CHECK (da_cant_c > 0),
  pide_bien TEXT NOT NULL,
  pide_cant_c INTEGER NOT NULL CHECK (pide_cant_c > 0),
  destinatario INTEGER REFERENCES jugadores(tg_id),
  estado TEXT NOT NULL CHECK (estado IN ('abierta', 'aceptada', 'cancelada', 'caducada', 'fallida')),
  ts_creada TEXT NOT NULL,
  ts_cerrada TEXT,
  motivo_cierre TEXT,
  msg_mercado_id INTEGER,
  operacion_id INTEGER,
  en_grupo INTEGER NOT NULL DEFAULT 1   -- D22: se publicó en Mercado (sus cambios se editan allí)
);

-- Número público de las operaciones que se publican en el Registro (INTERCAMBIO,
-- TRANSFERENCIA, AJUSTE): 1, 2, 3... sin huecos. El derretido no se publica (D5)
-- y por eso no tiene número público. operacion_id sigue siendo el interno.
CREATE TABLE IF NOT EXISTS publicadas(
  numero INTEGER PRIMARY KEY CHECK (numero > 0),
  operacion_id INTEGER NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS hashes(
  dia INTEGER PRIMARY KEY,
  primer_evento INTEGER,
  ultimo_evento INTEGER,
  hash_prev TEXT NOT NULL,
  hash TEXT NOT NULL,
  ts TEXT NOT NULL,
  msg_registro_id INTEGER
);

CREATE TABLE IF NOT EXISTS tareas(
  nombre TEXT NOT NULL,
  clave TEXT NOT NULL,
  ts_ejecucion TEXT NOT NULL,
  PRIMARY KEY (nombre, clave)
);

-- Acciones que esperan un «Sí» del jugador (confirmación de /dar, oferta del asistente).
-- No son eventos: hasta que se confirman no pasa nada. Un botón solo vale una vez.
CREATE TABLE IF NOT EXISTS confirmaciones(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tg_id INTEGER NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('dar', 'ofrecer')),
  args TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'hecha', 'descartada')),
  ts TEXT NOT NULL
);

-- Idempotencia del API de la Mini App (contrato v1.1): misma clave del mismo jugador,
-- misma respuesta, sin repetir la operación. Se guarda 24 h.
CREATE TABLE IF NOT EXISTS idempotencia(
  tg_id INTEGER NOT NULL,
  clave TEXT NOT NULL,
  estado_http INTEGER NOT NULL,
  cuerpo TEXT NOT NULL,
  ts TEXT NOT NULL,
  PRIMARY KEY (tg_id, clave)
);

CREATE TABLE IF NOT EXISTS salida(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  destino TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'enviado', 'descartado')),
  error TEXT,
  intentos INTEGER NOT NULL DEFAULT 0,
  ts TEXT NOT NULL,
  msg_id INTEGER
);
"""


def conectar(ruta: str | Path) -> sqlite3.Connection:
    """Conexión en modo autocommit: las transacciones se abren a mano con tx()."""
    conn = sqlite3.connect(str(ruta), isolation_level=None, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(ruta) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(ESQUEMA)
    _migrar(conn)
    return conn


def _migrar(conn: sqlite3.Connection):
    """Columnas añadidas después de crear bases que ya existen (2026-10: D17)."""
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(partida)")}
    if "enlace_grupo" not in columnas:
        conn.execute("ALTER TABLE partida ADD COLUMN enlace_grupo TEXT")
    if "ofertas_en_grupo" not in columnas:   # D22
        conn.execute("ALTER TABLE partida ADD COLUMN ofertas_en_grupo INTEGER")
    if "bloque_sorteo" not in columnas:   # D38 a (juego v2)
        conn.execute("ALTER TABLE partida ADD COLUMN bloque_sorteo INTEGER")
    if "en_grupo" not in {r[1] for r in conn.execute("PRAGMA table_info(ofertas)")}:
        conn.execute("ALTER TABLE ofertas ADD COLUMN en_grupo INTEGER NOT NULL DEFAULT 1")


@contextmanager
def tx(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE: un único escritor; todo o nada."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def iso(dt: datetime) -> str:
    """Instante en UTC, precisión de segundos, sufijo Z (export canónico, plan 2.4)."""
    if dt.tzinfo is None:
        raise ValueError("fecha sin zona horaria")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def desde_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

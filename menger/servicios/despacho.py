"""Despachador de la tabla salida hacia Telegram (plan técnico 4.2).

Los mensajes se escriben en la misma transacción que la operación; aquí se
envían en orden. Si un envío falla por algo pasajero (red, límite de ritmo),
se para y se reintenta en la siguiente pasada: nunca hay operación sin publicar
ni publicación sin operación. Si falla por algo permanente (un jugador que ha
bloqueado al bot), el mensaje se marca como descartado para no atascar la cola.
Si lo descartado iba al grupo (la génesis, el hash de una noche...), se avisa por
privado al organizador para que lo publique a mano (2026-10-26, juego real).
"""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Awaitable, Protocol


class ErrorPermanente(Exception):
    """El mensaje no se podrá enviar nunca; no hay que reintentarlo."""


class Mensajero(Protocol):
    def enviar(self, destino: str, payload: dict) -> int | None:
        """Envía o edita. Devuelve el id del mensaje de Telegram, si lo hay."""


class MensajeroAsync(Protocol):
    def enviar(self, destino: str, payload: dict) -> Awaitable[int | None]:
        ...


AVISO_TEXTO = 300   # caracteres del mensaje perdido que se copian en el aviso


class Despachador:
    def __init__(self, conn: sqlite3.Connection, mensajero, avisar: tuple[int, ...] = ()):
        self.conn, self.mensajero, self.avisar = conn, mensajero, avisar

    def _pendientes(self):
        for fila in self.conn.execute(
                "SELECT id, destino, payload_json FROM salida WHERE estado = 'pendiente' ORDER BY id").fetchall():
            payload = json.loads(fila["payload_json"])
            if "editar_oferta" in payload:
                r = self.conn.execute("SELECT msg_mercado_id FROM ofertas WHERE id = ?",
                                      (payload["editar_oferta"],)).fetchone()
                payload["msg_id"] = r["msg_mercado_id"] if r else None
            yield fila["id"], fila["destino"], payload

    def _enviado(self, fila_id, payload, msg_id):
        self.conn.execute("UPDATE salida SET estado = 'enviado', msg_id = ? WHERE id = ?", (msg_id, fila_id))
        if payload.get("boton") and "oferta_id" in payload:
            self.conn.execute("UPDATE ofertas SET msg_mercado_id = ? WHERE id = ?", (msg_id, payload["oferta_id"]))

    def _descartado(self, fila_id, destino, payload, e) -> bool:
        """Devuelve True si ha dejado avisos nuevos en la cola."""
        self.conn.execute("UPDATE salida SET estado = 'descartado', intentos = intentos + 1, error = ? WHERE id = ?",
                          (str(e)[:500], fila_id))
        if destino.startswith("privado:") or "editar_oferta" in payload or not self.avisar:
            return False
        texto = payload.get("texto", "")
        corte = texto[:AVISO_TEXTO] + ("…" if len(texto) > AVISO_TEXTO else "")
        aviso = (f"No se ha podido publicar en {destino.capitalize()} ({e}). Publícalo a mano.\n\n"
                 f"Texto:\n{corte}")
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for a in self.avisar:
            self.conn.execute("INSERT INTO salida(destino, payload_json, ts) VALUES (?, ?, ?)",
                              (f"privado:{a}", json.dumps({"texto": aviso}, ensure_ascii=False), ts))
        return True

    def _fallo(self, fila_id, e):
        self.conn.execute("UPDATE salida SET intentos = intentos + 1, error = ? WHERE id = ?", (str(e)[:500], fila_id))

    def despachar(self) -> int:
        enviados, avisos = 0, False
        for fila_id, destino, payload in self._pendientes():
            try:
                msg_id = self.mensajero.enviar(destino, payload)
            except ErrorPermanente as e:
                avisos |= self._descartado(fila_id, destino, payload, e)
                continue
            except Exception as e:
                self._fallo(fila_id, e)
                break
            self._enviado(fila_id, payload, msg_id)
            enviados += 1
        return enviados + (self.despachar() if avisos else 0)   # los avisos, en la misma pasada

    async def despachar_async(self) -> int:
        enviados, avisos = 0, False
        for fila_id, destino, payload in self._pendientes():
            try:
                msg_id = await self.mensajero.enviar(destino, payload)
            except ErrorPermanente as e:
                avisos |= self._descartado(fila_id, destino, payload, e)
                continue
            except Exception as e:
                self._fallo(fila_id, e)
                break
            self._enviado(fila_id, payload, msg_id)
            enviados += 1
        return enviados + (await self.despachar_async() if avisos else 0)

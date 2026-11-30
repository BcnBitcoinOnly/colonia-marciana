"""Telegram falso a nivel HTTP: una BaseRequest de python-telegram-bot que responde
en memoria. Ejercita el código real de PTB (serialización, handlers, botones) sin
abrir ninguna conexión. Solo para pruebas y ensayos.

Guarda lo que «ve» cada chat y cada tema, y fabrica los updates que mandarían
los jugadores.
"""

import itertools
import json
from dataclasses import dataclass, field

from telegram import Update
from telegram.request import BaseRequest

TOKEN_FALSO = "123456:falso-no-es-un-token"
BOT = {"id": 123456, "is_bot": True, "first_name": "Menger", "username": "menger_falso_bot",
       "can_join_groups": True, "can_read_all_group_messages": False, "supports_inline_queries": False}


@dataclass
class Mensaje:
    message_id: int
    chat_id: int
    thread_id: int | None
    texto: str
    boton: str | None = None          # el primer botón (Aceptar en las ofertas)
    ediciones: list[str] = field(default_factory=list)
    botones: list[str] = field(default_factory=list)   # callback_data de todos los botones


class TelegramHTTPFalso(BaseRequest):
    def __init__(self, grupo_id: int = -100777, reloj=None):
        self.grupo_id = grupo_id
        self.reloj = reloj
        self.mensajes: dict[int, Mensaje] = {}
        self.alertas: list[tuple[int, str]] = []   # (tg_id, texto) de answerCallbackQuery
        self.llamadas: list[str] = []
        self._ids = itertools.count(1)
        self._updates = itertools.count(1)
        self._callbacks: dict[str, int] = {}
        self.fallar_siguientes = 0
        self.bloqueados: set[int] = set()   # jugadores que han bloqueado al bot
        self.enlaces: list[dict] = []        # createChatInviteLink
        self.solicitudes: list[tuple[str, int, int]] = []   # (aprobada|rechazada, chat_id, tg_id)
        self.menus: dict[str, list[str]] = {}               # setMyCommands por alcance
        self.boton_menu: dict | None = None                  # setChatMenuButton
        self.chats_sin_abrir: set[int] = set()               # no han escrito al bot: «chat not found»
        self.temas_cerrados: set[int] = set()                # el bot no puede escribir: TOPIC_CLOSED

    # --- BaseRequest ---------------------------------------------------------------

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @property
    def read_timeout(self):
        return 5.0

    def _fecha(self) -> int:
        return int(self.reloj().timestamp()) if self.reloj else 1_700_000_000

    def _chat(self, chat_id):
        if chat_id == self.grupo_id:
            return {"id": chat_id, "type": "supergroup", "title": "Partida", "is_forum": True}
        return {"id": chat_id, "type": "private", "first_name": "x"}

    async def do_request(self, url, method, request_data=None, read_timeout=None, write_timeout=None,
                         connect_timeout=None, pool_timeout=None):
        metodo = url.rsplit("/", 1)[1]
        p = request_data.parameters if request_data else {}
        self.llamadas.append(metodo)
        if self.fallar_siguientes and metodo in ("sendMessage", "editMessageText"):
            self.fallar_siguientes -= 1
            return 502, json.dumps({"ok": False, "error_code": 502, "description": "Bad Gateway"}).encode()
        if metodo == "getMe":
            res = BOT
        elif metodo in ("sendMessage", "editMessageText") and len(p.get("text", "")) > 4096:
            return 400, json.dumps({"ok": False, "error_code": 400,
                                    "description": "Bad Request: message is too long"}).encode()
        elif metodo == "sendMessage":
            chat_id = int(p["chat_id"])
            if chat_id in self.bloqueados:
                return 403, json.dumps({"ok": False, "error_code": 403,
                                        "description": "Forbidden: bot was blocked by the user"}).encode()
            if p.get("message_thread_id") is not None and int(p["message_thread_id"]) in self.temas_cerrados:
                return 400, json.dumps({"ok": False, "error_code": 400,
                                        "description": "Bad Request: TOPIC_CLOSED"}).encode()
            botones = self._botones(p)
            m = Mensaje(next(self._ids), chat_id, p.get("message_thread_id"), p["text"],
                        botones[0] if botones else None, botones=botones)
            self.mensajes[m.message_id] = m
            res = self._msg_json(m)
        elif metodo == "editMessageText":
            m = self.mensajes[int(p["message_id"])]
            m.ediciones.append(p["text"])
            m.botones = self._botones(p)
            m.texto, m.boton = p["text"], (m.botones[0] if m.botones else None)
            res = self._msg_json(m)
        elif metodo == "createChatInviteLink":
            res = {"invite_link": f"https://t.me/+falso{len(self.enlaces) + 1}", "creator": BOT,
                   "creates_join_request": bool(p.get("creates_join_request")), "is_primary": False,
                   "is_revoked": False, "name": p.get("name")}
            self.enlaces.append(res)
        elif metodo in ("approveChatJoinRequest", "declineChatJoinRequest"):
            self.solicitudes.append(("aprobada" if metodo.startswith("approve") else "rechazada",
                                     int(p["chat_id"]), int(p["user_id"])))
            res = True
        elif metodo == "setMyCommands":
            alcance = p.get("scope") or {}
            alcance = alcance if isinstance(alcance, dict) else json.loads(alcance)
            cmds = p["commands"] if isinstance(p["commands"], list) else json.loads(p["commands"])
            if int(alcance.get("chat_id", 0)) in self.chats_sin_abrir:
                return 400, json.dumps({"ok": False, "error_code": 400,
                                        "description": "Bad Request: chat not found"}).encode()
            clave = alcance.get("type", "default") + (f":{alcance['chat_id']}" if "chat_id" in alcance else "")
            self.menus[clave] = [c["command"] for c in cmds]
            res = True
        elif metodo == "setChatMenuButton":
            mb = p.get("menu_button") or {}
            self.boton_menu = mb if isinstance(mb, dict) else json.loads(mb)
            res = True
        elif metodo == "answerCallbackQuery":
            self.alertas.append((self._callbacks.pop(p["callback_query_id"]), p.get("text", "")))
            res = True
        else:
            return 400, json.dumps({"ok": False, "error_code": 400, "description": f"no simulado: {metodo}"}).encode()
        return 200, json.dumps({"ok": True, "result": res}).encode()

    @staticmethod
    def _botones(p) -> list[str]:
        if not p.get("reply_markup"):
            return []
        rm = p["reply_markup"] if isinstance(p["reply_markup"], dict) else json.loads(p["reply_markup"])
        return [b["callback_data"] for fila in rm.get("inline_keyboard", []) for b in fila]

    def _msg_json(self, m: Mensaje) -> dict:
        d = {"message_id": m.message_id, "date": self._fecha(), "chat": self._chat(m.chat_id), "text": m.texto,
             "from": BOT}
        if m.thread_id is not None:
            d["message_thread_id"] = m.thread_id
            d["is_topic_message"] = True
        return d

    # --- updates que mandan los humanos --------------------------------------------------

    def _usuario(self, tg_id, username):
        u = {"id": tg_id, "is_bot": False, "first_name": f"Persona {tg_id}"}
        if username:
            u["username"] = username
        return u

    def comando(self, bot, tg_id: int, username: str | None, texto: str, thread_id: int | None = None,
                grupo: int | None = None, responde_a: int | None = None) -> Update:
        """Un comando escrito en privado (thread_id None) o en un tema de un grupo
        (por defecto, el de la partida; `grupo` simula otro)."""
        en_grupo = thread_id is not None
        if en_grupo and grupo is not None and grupo != self.grupo_id:
            chat = {"id": grupo, "type": "supergroup", "title": "Otro grupo", "is_forum": True}
        else:
            chat = self._chat(self.grupo_id if en_grupo else tg_id)
        largo = len(texto.split()[0])
        msg = {"message_id": next(self._ids), "date": self._fecha(), "chat": chat,
               "from": self._usuario(tg_id, username), "text": texto,
               "entities": [{"type": "bot_command", "offset": 0, "length": largo}]}
        if en_grupo:
            msg["message_thread_id"] = thread_id
            msg["is_topic_message"] = True
        if responde_a is not None:
            msg["reply_to_message"] = self._msg_json(self.mensajes[responde_a])
        return Update.de_json({"update_id": next(self._updates), "message": msg}, bot)

    def solicitud(self, bot, tg_id: int, username: str | None, grupo: int | None = None) -> Update:
        """Alguien pulsa el enlace del grupo y pide entrar (D17)."""
        g = grupo if grupo is not None else self.grupo_id
        chat = {"id": g, "type": "supergroup", "title": "Partida", "is_forum": True}
        return Update.de_json({"update_id": next(self._updates), "chat_join_request": {
            "chat": chat, "from": self._usuario(tg_id, username), "user_chat_id": tg_id,
            "date": self._fecha()}}, bot)

    def pulsar(self, bot, tg_id: int, username: str | None, message_id: int, data: str | None = None) -> Update:
        """Pulsa un botón del mensaje: por defecto el primero; `data` elige otro."""
        m = self.mensajes[message_id]
        cid = f"cb{next(self._updates)}"
        self._callbacks[cid] = tg_id
        return Update.de_json({"update_id": next(self._updates), "callback_query": {
            "id": cid, "from": self._usuario(tg_id, username), "chat_instance": "falso",
            "data": data if data is not None else m.boton, "message": self._msg_json(m)}}, bot)

    # --- lectura -------------------------------------------------------------------

    def en(self, chat_id: int, thread_id: int | None = None) -> list[Mensaje]:
        return [m for m in self.mensajes.values() if m.chat_id == chat_id and m.thread_id == thread_id]

    def confirmacion(self, chat_id: int) -> Mensaje:
        """El último mensaje con botón de confirmación («Sí, dar», «Publicar») en ese chat."""
        return next(m for m in reversed(list(self.mensajes.values()))
                    if m.chat_id == chat_id and any(d.startswith("ok:") for d in m.botones))

    def oferta(self, n: int) -> Mensaje:
        return next(m for m in self.mensajes.values() if m.texto.startswith(f"Oferta #{n}:"))

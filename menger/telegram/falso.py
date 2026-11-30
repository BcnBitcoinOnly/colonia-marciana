"""Telegram falso en memoria, para pruebas y simulaciones. No abre ninguna conexión."""


class TelegramFalso:
    def __init__(self):
        self.enviados: list[tuple[str, dict]] = []
        self.ediciones: list[tuple[int, str]] = []
        self.fallar_siguientes = 0
        self._siguiente_id = 1000

    def enviar(self, destino: str, payload: dict) -> int | None:
        if self.fallar_siguientes > 0:
            self.fallar_siguientes -= 1
            raise ConnectionError("fallo simulado de Telegram")
        if "editar_oferta" in payload:
            self.ediciones.append((payload.get("msg_id"), payload["texto"]))
            return payload.get("msg_id")
        self._siguiente_id += 1
        self.enviados.append((destino, payload))
        return self._siguiente_id

    def textos(self, destino: str) -> list[str]:
        return [p["texto"] for d, p in self.enviados if d == destino]

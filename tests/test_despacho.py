"""Cola de salida hacia Telegram (plan técnico 4.2)."""

from menger.servicios.despacho import Despachador
from menger.telegram.falso import TelegramFalso
from apoyo import partida


def test_envio_en_orden_y_reintento(tmp_path):
    j, _ = partida(tmp_path)
    tg = TelegramFalso()
    d = Despachador(j.conn, tg)
    oid = j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"]
    tg.fallar_siguientes = 1
    assert d.despachar() == 0                                    # falla el primero y para
    assert j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] > 0
    n = d.despachar()
    assert n > 0 and j.conn.execute("SELECT COUNT(*) FROM salida WHERE estado = 'pendiente'").fetchone()[0] == 0
    assert tg.textos("registro")[0].startswith("Arranca la partida. Hash de génesis:")
    msg = j.conn.execute("SELECT msg_mercado_id FROM ofertas WHERE id = ?", (oid,)).fetchone()[0]
    assert msg is not None
    j.aceptar(3, oid)
    d.despachar()
    assert tg.ediciones[-1][0] == msg and "[aceptada por @jug3]" in tg.ediciones[-1][1]
    assert any(t.startswith("Operación") for t in tg.textos("registro"))
    assert d.despachar() == 0                                    # nada se envía dos veces

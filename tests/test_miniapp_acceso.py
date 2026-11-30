"""Solo juegan los invitados (requisito de diseño, 2026-10-01; contrato v1.1, sección 2)."""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import pytest

from menger.miniapp.acceso import ErrorAcceso, firmar, jugador, verificar
from menger.servicios.juego import Juego
from apoyo import Reloj, config, inscribir

TOKEN = "123456:token-de-mentira"
AHORA = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)


def init_data(uid, username=None, edad=timedelta(minutes=5), token=TOKEN, extra=None, hash_=None):
    user = {"id": uid, "first_name": "X"}
    if username:
        user["username"] = username
    campos = {"auth_date": str(int((AHORA - edad).timestamp())), "query_id": "AAE", "user": json.dumps(user)}
    campos.update(extra or {})
    return urlencode({**campos, "hash": hash_ or firmar(campos, token)})


@pytest.fixture
def juego(tmp_path):
    j = Juego.abrir(tmp_path / "p.sqlite", config(tmp_path), Reloj())
    inscribir(j, 3)                      # tg_id 1, 2, 3 como @jug1, @jug2, @jug3
    return j


def codigo(fn):
    with pytest.raises(ErrorAcceso) as e:
        fn()
    return e.value.codigo, e.value.estado


def test_inscrito_entra_por_su_id(juego):
    assert jugador(juego, init_data(2, "jug2"), TOKEN, AHORA)["username"] == "jug2"


def test_sin_cabecera_o_firma_mala_es_401(juego):
    assert codigo(lambda: jugador(juego, None, TOKEN, AHORA)) == ("init_data_invalido", 401)
    assert codigo(lambda: jugador(juego, "", TOKEN, AHORA)) == ("init_data_invalido", 401)
    assert codigo(lambda: jugador(juego, init_data(2, hash_="0" * 64), TOKEN, AHORA)) == ("init_data_invalido", 401)
    otro_bot = init_data(2, token="999:otro")                       # firmado con otro token
    assert codigo(lambda: jugador(juego, otro_bot, TOKEN, AHORA)) == ("init_data_invalido", 401)


def test_initdata_manipulado_no_vale(juego):
    bueno = init_data(1, "jug1")
    falso = bueno.replace("%22id%22%3A+1", "%22id%22%3A+2")       # cambiar el id rompe la firma
    assert falso != bueno
    assert codigo(lambda: jugador(juego, falso, TOKEN, AHORA)) == ("init_data_invalido", 401)


def test_caducado_y_del_futuro(juego):
    assert codigo(lambda: jugador(juego, init_data(1, edad=timedelta(hours=25)), TOKEN, AHORA)) == \
        ("init_data_caducado", 401)
    assert codigo(lambda: jugador(juego, init_data(1, edad=-timedelta(hours=1)), TOKEN, AHORA)) == \
        ("init_data_invalido", 401)


def test_no_inscrito_es_403_aunque_la_firma_sea_buena(juego):
    assert codigo(lambda: jugador(juego, init_data(77, "intruso"), TOKEN, AHORA)) == ("no_inscrito", 403)


def test_se_ata_por_id_nunca_por_handle(juego):
    # Alguien con otro id que se pone el @ de un inscrito: fuera.
    assert codigo(lambda: jugador(juego, init_data(77, "jug1"), TOKEN, AHORA)) == ("no_inscrito", 403)
    # Un inscrito que ha cambiado de @, o sin @: sigue siendo él.
    assert jugador(juego, init_data(1, "otro_nombre"), TOKEN, AHORA)["tg_id"] == 1
    assert jugador(juego, init_data(1), TOKEN, AHORA)["tg_id"] == 1


def test_solo_cuenta_esta_partida(tmp_path, juego):
    otra = Juego.abrir(tmp_path / "otra.sqlite", config(tmp_path), Reloj())
    inscribir(otra, 5)                   # en la otra partida está el tg_id 5
    assert codigo(lambda: jugador(juego, init_data(5), TOKEN, AHORA)) == ("no_inscrito", 403)
    assert jugador(otra, init_data(5), TOKEN, AHORA)["tg_id"] == 5


def test_campos_repetidos_o_raros_no_valen(juego):
    bueno = init_data(1)
    assert codigo(lambda: jugador(juego, bueno + "&user=%7B%22id%22%3A2%7D", TOKEN, AHORA))[0] == "init_data_invalido"
    raro = {"auth_date": str(int(AHORA.timestamp())), "user": json.dumps({"id": "1"})}
    assert codigo(lambda: verificar(urlencode({**raro, "hash": firmar(raro, TOKEN)}), TOKEN, AHORA))[0] == \
        "init_data_invalido"


def test_p11_signature_entra_en_la_firma(juego):
    """P11 resuelto con el primer initData real: «signature» entra en el data_check_string."""
    base = {"auth_date": str(int(AHORA.timestamp())), "user": json.dumps({"id": 1}), "signature": "abc"}
    con = urlencode({**base, "hash": firmar(base, TOKEN)})
    assert jugador(juego, con, TOKEN, AHORA)["tg_id"] == 1
    sin = urlencode({**base, "hash": firmar({k: v for k, v in base.items() if k != "signature"}, TOKEN)})
    assert codigo(lambda: jugador(juego, sin, TOKEN, AHORA))[0] == "init_data_invalido"   # la otra, fuera

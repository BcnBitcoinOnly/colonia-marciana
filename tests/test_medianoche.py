"""Medianoche, hash encadenado y cierre (plan técnico 5.3, 5.4 y 4.4)."""

import json
import sqlite3

import pytest

from menger.almacen import export
from menger.dominio import derretido
from menger.servicios.juego import ErrorJuego, Juego
from apoyo import ADMIN, Reloj, config, partida


def mensajes(j, destino):
    return [json.loads(r[0])["texto"] for r in j.conn.execute(
        "SELECT payload_json FROM salida WHERE destino = ? ORDER BY id", (destino,))]


def test_derretido_a_medianoche(tmp_path):
    j, reloj = partida(tmp_path)
    j.dar(1, "@jug2 0,37 hielo")                        # jug1: 4,63; jug2: 0,37; jug3: 2
    reloj.a(2, 0, 1)
    j.tick()
    assert j.saldo(1, "H") == derretido.derretir(463) == 417
    assert j.saldo(2, "H") == derretido.derretir(37) == 33
    assert j.saldo(3, "H") == 180
    ev = j.conn.execute("SELECT dia, de, cantidad_c FROM eventos WHERE tipo = 'DERRETIDO' ORDER BY de").fetchall()
    assert [tuple(e) for e in ev] == [(1, 1, 46), (1, 2, 4), (1, 3, 20)]   # pertenecen al día 1 (D9)
    assert not any("se sublima" in t for t in mensajes(j, "privado:1"))    # nada por privado a medianoche
    reloj.a(2, 8, 0)                                     # D39: lo de la noche llega con el mensaje de las 08:00
    j.tick()
    assert any("Tu Hielo se sublima: pierdes 0,46 Hielo." in t for t in mensajes(j, "privado:1"))


def _foto(j):
    return (j.conn.execute("SELECT COUNT(*) FROM eventos").fetchone()[0],
            [tuple(r) for r in j.conn.execute("SELECT * FROM saldos ORDER BY tg_id, bien")],
            [tuple(r) for r in j.conn.execute("SELECT nombre, clave FROM tareas ORDER BY nombre, clave")])


def test_medianoche_idempotente_y_recupera_atrasos(tmp_path):
    j, reloj = partida(tmp_path)
    reloj.a(4, 9)                                       # el bot «estuvo caído» 3 medianoches
    j.tick()
    foto = _foto(j)
    j.tick()
    assert _foto(j) == foto
    assert [r[0] for r in j.conn.execute("SELECT dia FROM hashes ORDER BY dia")] == [1, 2, 3]
    assert j.conn.execute("SELECT COUNT(*) FROM tareas WHERE nombre = 'medianoche'").fetchone()[0] == 3
    assert [r[0] for r in j.conn.execute("SELECT DISTINCT dia FROM eventos WHERE tipo = 'DERRETIDO'")] == [1, 2, 3]
    # Al volver, solo el mensaje de la mañana del día en curso; los atrasados se marcan sin enviar.
    manana = [t for t in mensajes(j, "privado:1") if t.startswith("Noche ")]
    assert len(manana) == 1 and manana[0].startswith("Noche 3:") and "Día 4 de 5." in manana[0]
    assert {r[0] for r in j.conn.execute("SELECT clave FROM tareas WHERE nombre = 'narrado'")} == {"1", "2", "3", "4"}
    # Un fallo dentro de la medianoche no deja nada a medias.
    reloj.a(5, 0, 5)
    original = j._hash_dia
    j._hash_dia = lambda n: (_ for _ in ()).throw(RuntimeError("caída"))
    with pytest.raises(RuntimeError):
        j.tick()
    assert _foto(j) == foto
    j._hash_dia = original
    j.tick()
    assert [r[0] for r in j.conn.execute("SELECT dia FROM hashes ORDER BY dia")] == [1, 2, 3, 4]


def test_ofertas_caducan(tmp_path):
    j, reloj = partida(tmp_path)
    oid = j.ofrecer(1, "2 hielo por 1 musgo").datos["oferta_id"]
    reloj.a(2, 8)
    with pytest.raises(ErrorJuego, match="abierta"):
        j.aceptar(3, oid)                               # la operación pone el día al día primero
    assert j.conn.execute("SELECT estado FROM ofertas WHERE id = ?", (oid,)).fetchone()[0] == "caducada"
    assert j.saldo(1, "H") == 450                       # la oferta no sobrevive al derretido


def test_pausa_no_detiene_el_derretido(tmp_path):
    j, reloj = partida(tmp_path)
    j.pausar(ADMIN)
    reloj.a(2, 12)
    j.tick()
    assert j.saldo(1, "H") == 450


def test_resumen_sin_desglose_y_control_dia2_solo_admin(tmp_path):
    j, reloj = partida(tmp_path)
    j.aceptar(3, j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"])
    reloj.a(3, 1)
    j.tick()
    resumenes = [t for t in mensajes(j, "registro") if t.startswith("Resumen")]
    assert resumenes == ["Resumen del día 1: 1 operación, 2 jugadores activos.",
                         "Resumen del día 2: 0 operaciones, 0 jugadores activos."]
    nombres = [b.nombre for b in j.esc.bienes]
    assert not any(n in t for t in resumenes for n in nombres)
    control = [t for t in mensajes(j, f"privado:{ADMIN}") if t.startswith("Control")]
    assert len(control) == 1 and "POR DEBAJO" in control[0]
    assert not any("Control" in t for t in mensajes(j, "registro"))


def test_backup(tmp_path):
    j, reloj = partida(tmp_path)
    reloj.a(2, 1)
    j.tick()
    copia = tmp_path / "data" / "backups" / "partida-dia-1.sqlite"
    assert copia.exists()
    c = sqlite3.connect(copia)
    assert c.execute("SELECT COUNT(*) FROM eventos WHERE tipo = 'DERRETIDO'").fetchone()[0] == 2  # jug1 y jug3 tienen Hielo


def test_cierre_verifica_y_exporta(tmp_path):
    j, reloj = partida(tmp_path)
    # jug1 necesita 2 M, 2 F, 2 R; se los damos todos con ajustes y comercio.
    j.ajuste(ADMIN, "@jug1 +2 musgo prueba")
    j.ajuste(ADMIN, "@jug1 +1 fibra prueba")
    j.ajuste(ADMIN, "@jug1 +2 regolito prueba")
    oid = j.ofrecer(3, "1 hielo por 1 esporas").datos["oferta_id"]
    j.aceptar(1, oid)
    reloj.a(5, 22, 0)
    with pytest.raises(ErrorJuego, match="no está en juego"):
        j.ofrecer(1, "1 hielo por 1 musgo")             # a las 22:00 ya está cerrada
    assert j.partida()["estado"] == "cerrada"
    # El encargo del día 1 se entrega esa noche; los demás días (el mismo encargo) ya no los cubre:
    # la reposición nunca le da un bien de su encargo de mañana (D29).
    assert j.dias_cumplidos() == {1: {1}, 2: set(), 3: set()}
    registro = mensajes(j, "registro")
    assert "Partida cerrada. Clasificación final (días cumplidos de 5):\n- 1 día: @jug1" in registro
    assert registro[-1] == ("Papeletas del sorteo, una por día cumplido, en el orden del sorteo (por número de jugador):\n"
                            "- n.º 1 @jug1: 1 papeleta\nTotal: 1.")
    assert ("Cierre: no tenías completo tu último encargo. Has cumplido 1 de 5 días: tienes 1 papeleta para el sorteo. "
            "Tu número de jugador es 1.") in mensajes(j, "privado:1")
    assert any(t.endswith("Tu número de jugador es 2.") for t in mensajes(j, "privado:2"))   # también sin papeletas
    assert [r[0] for r in j.conn.execute("SELECT dia FROM hashes ORDER BY dia")] == [1, 2, 3, 4, 5]
    assert (tmp_path / "data" / "export" / "papeletas.csv").read_text() == "num,papeletas\n1,1\n"


def test_cadena_recalculada_desde_el_export(tmp_path):
    j, reloj = partida(tmp_path)
    j.aceptar(3, j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"])
    reloj.a(3, 15)
    j.dar(2, "@jug1 1 regolito")
    reloj.a(5, 23)
    j.tick()
    out = tmp_path / "data" / "export"
    ev, obj = (out / "eventos.csv").read_bytes(), (out / "encargos.csv").read_bytes()
    extra = {"cantidades_csv": (out / "cantidades.csv").read_bytes(), "genesis_csv": (out / "genesis.csv").read_bytes()}
    cadena = export.recalcular_cadena(ev, obj, j.partida()["sal"], dias=5, **extra)
    publicados = {r["dia"]: r["hash"] for r in j.conn.execute("SELECT * FROM hashes")}
    assert cadena[0] == j.partida()["hash_genesis"]
    assert all(cadena[d] == publicados[d] for d in range(1, 6))
    # Export estable: repetirlo da los mismos bytes.
    j.exportar()
    assert (out / "eventos.csv").read_bytes() == ev
    # Manipular un evento del día 3 cambia los hashes 3-5 y ninguno anterior.
    lineas = ev.decode().splitlines(keepends=True)
    k = next(i for i, l in enumerate(lineas) if ",3,TRANSFERENCIA," in l)
    lineas[k] = lineas[k].replace(",100,", ",200,")
    otra = export.recalcular_cadena("".join(lineas).encode(), obj, j.partida()["sal"], dias=5, **extra)
    assert [otra[d] == cadena[d] for d in range(6)] == [True, True, True, False, False, False]
    # Y tocar un encargo (de cualquier día), la cantidad inicial o el número de eventos cambia la
    # génesis y todo lo que sigue.
    lineas = obj.decode().splitlines(keepends=True)
    k = next(i for i, l in enumerate(lineas) if l.startswith("2,4,"))      # jugador 2, día 4
    tocado = "".join(lineas[:k] + [lineas[k].replace(",300\n", ",400\n")] + lineas[k + 1:]).encode()
    assert tocado != obj
    otra = export.recalcular_cadena(ev, tocado, j.partida()["sal"], dias=5, **extra)
    assert all(otra[d] != cadena[d] for d in range(6))
    for clave, cambio in (("cantidades_csv", (b"H,700", b"H,800")), ("genesis_csv", (b"eventos,0", b"eventos,2"))):
        assert cambio[0] in extra[clave]
        otra = export.recalcular_cadena(ev, obj, j.partida()["sal"], dias=5,
                                        **{**extra, clave: extra[clave].replace(*cambio)})
        assert otra[0] != cadena[0]


def test_export_no_depende_de_handles(tmp_path):
    j, _ = partida(tmp_path)
    j.dar(1, "@jug2 1 hielo")
    antes = export.export_eventos(export.filas_eventos(j.conn))
    j.actualizar_usuario(2, "nuevo_nombre")
    assert export.export_eventos(export.filas_eventos(j.conn)) == antes
    assert b"jug" not in antes


def test_numeracion_publica_sin_huecos(tmp_path):
    """Decisión de diseño (2026-09-26): el Registro numera 1, 2, 3... aunque el derretido consuma operacion_id."""
    j, reloj = partida(tmp_path)
    j.aceptar(3, j.ofrecer(1, "1 hielo por 1 musgo").datos["oferta_id"])
    reloj.a(2, 12)
    j.dar(2, "@jug1 1 regolito")                        # tras el primer derretido
    j.ajuste(ADMIN, "@jug2 +1 fibra prueba")
    reloj.a(3, 12)
    r = j.dar(1, "@jug2 1 hielo")
    ops = [t for t in mensajes(j, "registro") if t.startswith("Operación")]
    assert [int(t.split()[1].rstrip(":")) for t in ops] == [1, 2, 3, 4]
    assert r.mensaje == "Hecho: operación 4." and r.datos["operacion_id"] > 4   # el interno sí tiene huecos
    publicadas = [tuple(x) for x in j.conn.execute("SELECT numero, operacion_id FROM publicadas ORDER BY numero")]
    internas = [x[0] for x in j.conn.execute(
        "SELECT DISTINCT operacion_id FROM eventos WHERE tipo IN ('INTERCAMBIO','TRANSFERENCIA','AJUSTE')"
        " ORDER BY operacion_id")]
    assert publicadas == list(enumerate(internas, start=1))


def test_d43_que_falto_en_el_mensaje_de_las_0800(tmp_path):
    """D43: quien no entregó ve lo que le faltó y lo que tenía a medianoche: antes del deterioro,
    y sin lo que recibe de madrugada (eso ya es del día 2)."""
    j, reloj = partida(tmp_path)
    j.dar(1, "@jug2 2,5 hielo")                          # jug2 pide 3 Hielo y 3 Fibra: llega con 2,5 y 0
    reloj.a(2, 1, 0)
    j.dar(3, "@jug1 1 musgo")                           # de madrugada: no cuenta para la noche 1
    reloj.a(2, 8, 0)
    j.tick()
    uno = next(t for t in mensajes(j, "privado:1") if t.startswith("Noche 1:"))
    assert uno.splitlines()[0] == ("Noche 1: no tenías completo tu encargo del día: no se ha entregado nada. "
                                   "Te faltaron 2 Musgo, 1 Fibra y 2 Regolito "
                                   "(tenías 0 de 2 Musgo, 1 de 2 Fibra y 0 de 2 Regolito).")
    dos = next(t for t in mensajes(j, "privado:2") if t.startswith("Noche 1:"))
    assert dos.splitlines()[0].endswith("Te faltaron 0,50 Hielo y 3 Fibra (tenías 2,50 de 3 Hielo y 0 de 3 Fibra).")


def _avisos(j, destino):
    return [t for t in mensajes(j, destino) if t.startswith("Son las 20:00")]


def test_d42_aviso_de_las_2000_solo_a_quien_le_falta(tmp_path):
    """D42: a las 20:00, por privado, solo a quien no tiene completo el encargo y solo con lo suyo."""
    j, reloj = partida(tmp_path)
    j.ajuste(ADMIN, "@jug1 +2 musgo carga")              # jug1 pide 2 M, 2 F y 2 R: le faltan 1 F y 2 R
    j.ajuste(ADMIN, "@jug3 +3 fibra carga")              # jug3 pide 4 F y 2 E: tiene 4 F y le faltan 2 E
    j.ajuste(ADMIN, "@jug3 +2 esporas carga")            # ... y con esto lo tiene completo
    reloj.a(1, 19, 59)
    j.tick()
    assert not _avisos(j, "privado:1")
    reloj.a(1, 20, 0)
    j.tick()
    j.tick()                                             # idempotente
    assert _avisos(j, "privado:1") == ["Son las 20:00 y todavía no tienes completo el encargo de hoy: te faltan "
                                       "1 Fibra y 2 Regolito. Se entrega a medianoche, todo o nada. Lo tienes en /encargo."]
    assert len(_avisos(j, "privado:2")) == 1 and not _avisos(j, "privado:3")
    assert all("@" not in t and "jug" not in t for t in _avisos(j, "privado:1"))   # nada de otros jugadores


def test_d42_el_ultimo_dia_tambien_y_sin_atrasados(tmp_path):
    """El último día el aviso dice que se entrega al cierre. Si el bot estuvo caído y vuelve
    después de la medianoche, el aviso de ese día ya no sale (su encargo ya no está vigente)."""
    j, reloj = partida(tmp_path)
    reloj.a(3, 9, 0)                                     # caído desde el día 1: los avisos de los días 1 y 2 no salen
    j.tick()
    assert not _avisos(j, "privado:1")
    reloj.a(5, 20, 0)
    j.tick()
    avisos = _avisos(j, "privado:1")
    assert len(avisos) == 1 and "Se entrega al cierre, a las 22:00, todo o nada." in avisos[0]
    assert {r[0] for r in j.conn.execute("SELECT clave FROM tareas WHERE nombre = 'aviso_tarde'")} == {"1", "2", "3", "4", "5"}

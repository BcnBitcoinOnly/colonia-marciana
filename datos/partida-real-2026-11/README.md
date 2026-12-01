# Datos de la partida real (2 al 6 de noviembre de 2026)

La partida que se jugó con la comunidad de Barcelona Bitcoin Only y se contó en el meetup del
19 de noviembre de 2026 (`docs/charla-meetup-2026-11-19/`). Escenario de Marte, 32 jugadores,
5 días y 4 noches: del lunes 2 a las 10:00 al viernes 6 a las 22:00, hora de Madrid.

**Anónimos.** Cada jugador es un número del 1 al 32. No hay @usuarios, nombres ni ids de
Telegram, y la tabla que unía números y usuarios no se publica.

## Ficheros

Las cantidades van en centésimas (`cantidad_c`: 100 = 1 unidad), porque el Hielo pierde un 10 %
cada medianoche. Las horas, en UTC. Los bienes, por su inicial: **H** Hielo (el perecedero),
**M** Musgo, **F** Fibra, **R** Regolito, **E** Esporas, **P** Poliuretano.

| Fichero | Qué es |
|---|---|
| `eventos.csv` | El libro de la partida: todo movimiento de bienes. `dia` 0 es el reparto inicial. Tipos: `DOTACION` (reparto), `INTERCAMBIO` (dos filas por intercambio, una por cada lado), `TRANSFERENCIA` (regalos con /dar), `ENTREGA` (encargo cumplido a medianoche), `REPOSICION` (lo que el almacén repone por la noche), `DERRETIDO` (el 10 % del Hielo) y `EVENTO` (las dos cosechas de Musgo). `de` y `a` son números de jugador; vacío es el almacén. |
| `encargos.csv` | El encargo de cada jugador para cada día. |
| `cantidades.csv` | Cantidad inicial total de cada bien. |
| `ofertas.csv` | Las 1.539 ofertas publicadas: quién ofrecía qué por qué, a quién iba dirigida (vacío si era abierta) y cómo acabó (`aceptada`, `cancelada` por su autor, `caducada` a medianoche o `fallida` por falta de saldo). `operacion_id` enlaza con `eventos.csv`. No forma parte de la cadena de hashes: se exportó después. |
| `papeletas.csv` | Papeletas del sorteo: una por día cumplido. |
| `genesis.csv` | Número de sucesos de la partida y altura del bloque del sorteo. |
| `hashes.csv` | El hash publicado cada noche en el grupo. |
| `publicadas.csv` | Número de operación tal como se publicó en el Registro del grupo. |

## Comprobarlo

La **sal** de la partida, que se reveló en la charla, es:

```
1aab8cb052dd569688eeef6aa43165ad
```

**La cadena de hashes.** Desde la raíz del repositorio, con el entorno instalado:

```python
from pathlib import Path
from menger.almacen import export

d = Path("datos/partida-real-2026-11")
leer = lambda n: (d / n).read_bytes()
cadena = export.recalcular_cadena(leer("eventos.csv"), leer("encargos.csv"),
                                  "1aab8cb052dd569688eeef6aa43165ad", dias=5,
                                  cantidades_csv=leer("cantidades.csv"),
                                  genesis_csv=leer("genesis.csv"))
print(cadena[0])   # génesis publicado el día 1: da69db78974e40fcbcbe351bb0223e88695219a18de427167d1ddfda5e2e0049
for dia in range(1, 6):
    print(dia, cadena[dia])   # los mismos que hashes.csv
```

El génesis incluye el reparto, los encargos de los cinco días, las cantidades, el número de
sucesos, el bloque del sorteo y la sal: con él publicado el primer día, nada de eso se pudo
cambiar después.

**El sorteo.** El bloque 974953 se minó el 7 de noviembre; su hash es
`000000000000000000003dbb4c515023c6c83013efa430090086d6423848f47d`.

```sh
.venv/bin/python herramientas/sorteo.py --export datos/partida-real-2026-11 \
    --sal 1aab8cb052dd569688eeef6aa43165ad \
    --bloque 000000000000000000003dbb4c515023c6c83013efa430090086d6423848f47d
```

Sale el jugador n.º 16, como en la charla.

**Las tablas de la charla.** `herramientas/tabla_bienes.py` trabaja sobre la base de datos de la
partida, que no se publica porque lleva los usuarios; las cifras se pueden rehacer a partir de
`eventos.csv`, `encargos.csv` y `ofertas.csv`.

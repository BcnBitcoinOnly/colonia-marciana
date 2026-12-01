# La Colonia Marciana

Juego de trueque por Telegram que se jugó en noviembre de 2026 con la comunidad de Barcelona
Bitcoin Only (BBO), como experimento sobre el origen del dinero de Carl Menger, y se contó en
el meetup de BBO del 19 de noviembre de 2026.

Juego de trueque que se juega durante unos días en un grupo de Telegram, con un bot y una
Mini App. Cada jugador recibe unos bienes y un encargo secreto: reunir ciertos bienes antes
del cierre. Nadie tiene lo que necesita, así que hay que intercambiar. Un bien es perecedero
y pierde un 10 % cada medianoche. Todas las operaciones se publican en un registro con un
hash encadenado cada noche.

## La partida y la charla

- `docs/charla-meetup-2026-11-19/`: la presentación del meetup (fuente de presenterm, PDF y
  notas del ponente).
- `datos/partida-real-2026-11/`: los datos anónimos de la partida real, con cómo comprobar la
  cadena de hashes y el sorteo.

## Qué hay

- `menger/dominio/`: bienes, cantidades, deterioro, calendario y parseo de comandos.
- `menger/generador/`: el reparto de dotaciones y encargos (holgura por bien, sin
  coincidencias dobles fuertes, pocas débiles).
- `menger/almacen/`: SQLite con libro de eventos de solo añadir, y export canónico.
- `menger/servicios/`: la partida (inscripción, ofertas, intercambios, medianoches, cierre).
- `menger/telegram/`: el bot (python-telegram-bot) y un Telegram falso para las pruebas.
- `menger/miniapp/`: el API de la Mini App (aiohttp, dentro del mismo proceso del bot).
- `escenarios/`: los bienes y textos de cada escenario. `plantillas/`: el reglamento.
- `miniapp-web/`: el front de la Mini App (estático, sin dependencias), con sus pruebas de node.
  Lo escribió Kilombino.
- `menger/metrica/`: la autopsia de una partida (qué bienes se aceptaron sin necesitarlos).
- `menger/simulacion.py`: jugadores simulados para probar el reparto antes de jugar.
- `herramientas/tabla_bienes.py`: tabla por bien y por día de una partida, solo lectura.
- `herramientas/sorteo.py`: el sorteo verificable del premio.
- `herramientas/tarjetas.py`: tarjetas de inscripción para imprimir, con QR al bot.

## Instalar

Python 3.13.

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt -r requirements-dev.txt

## Pruebas

    .venv/bin/python -m pytest -q

Las pruebas no usan la red: el bot habla con un Telegram falso a nivel HTTP.

## Probarlo sin Telegram

Una partida completa simulada, por el código real del bot, contra el Telegram falso:

    .venv/bin/python -m menger.telegram.ensayo --dir data/ensayo --n 5

## Desplegar una partida

Crear el bot y el grupo de Telegram, el servicio systemd, la Mini App con HTTPS y lo que hace
el organizador de la inscripción al sorteo: `docs/despliegue.md`. El contrato del API de la
Mini App está en `docs/api-miniapp.md`.

## Configuración

Ejemplo comentado en `config/partida.example.toml`. El token del bot se pasa solo por la
variable de entorno `TELEGRAM_BOT_TOKEN`.

## Licencia

MIT. Ver `LICENSE`.

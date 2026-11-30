# Desplegar y llevar una partida

Guía para montar una partida desde cero: el bot, el grupo de Telegram, el servicio, la Mini App
y lo que hace el organizador de principio a fin. Los nombres de dominio, rutas y puertos son de
ejemplo.

## 1. Qué hace falta

- Un servidor Linux siempre encendido durante la partida, con Python 3.13 y `tzdata`. El bot
  usa la hora de `Europe/Madrid` aunque el servidor esté en otra zona.
- Una cuenta de Telegram para el organizador.
- Para la Mini App (opcional, pero es como se juega más cómodo): un dominio con HTTPS y un
  servidor web que sirva estáticos y haga de proxy (en los ejemplos, Caddy).

Sin Mini App el juego funciona entero por comandos y las ofertas se publican en el tema
Mercado del grupo.

## 2. Instalar y probar

```sh
git clone <url del repositorio> /srv/colonia && cd /srv/colonia
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q                      # sin red: usa un Telegram falso
.venv/bin/python -m menger.telegram.ensayo --dir data/ensayo --n 5   # partida simulada entera
```

## 3. Crear el bot

En Telegram, con @BotFather:

1. `/newbot`: nombre visible y usuario (acaba en `bot`). BotFather devuelve el **token**.
   Guárdalo como un secreto: quien lo tenga controla el bot.
2. `/setdescription` y `/setuserpic`, si quieres. Lo ven los jugadores al abrir el bot.
3. El modo privacidad puede quedarse **activado** (el valor por defecto): en el grupo el bot
   solo necesita los comandos y las respuestas a sus propios mensajes.
4. Si vas a usar la Mini App, se crea después, con el dominio ya funcionando (sección 7).

Usa **un bot distinto para cada partida** (por ejemplo, uno para un piloto y otro para la
partida de verdad), cada uno con su base de datos. La Mini App firma con el token del bot, así
que cada bot necesita también su propio dominio.

## 4. Configurar la partida

El bot solo acepta datos en `data/piloto` o `data/real`, y la configuración tiene que estar
dentro: `data/<partida>/partida.toml`. Así un bot no puede escribir nunca en la partida de otro.

```sh
mkdir -p data/real && chmod 700 data/real
cp config/partida.example.toml data/real/partida.toml
```

Lo que hay que rellenar (el ejemplo está comentado):

| Clave | Qué es |
|---|---|
| `escenario` | `escenarios/marte.toml` (la colonia) o `escenarios/aldea.toml`. |
| `modo` | `piloto` o `real`. En `real` el organizador no puede jugar, hay mínimo de inscritos y el sorteo es obligatorio. |
| `arranque`, `cierre` | Hora de Madrid. Tiene que haber un número exacto de medianoches entre los dos (por ejemplo, de lunes a las 10:00 a viernes a las 22:00: 4 noches, 5 días). |
| `admins` | El id numérico de Telegram del organizador (no su @usuario). Lo da cualquier bot de tipo «userinfo». |
| `dir_datos` | `data/real` o `data/piloto`, el mismo directorio donde está el toml. |
| `minimo_inscritos` | En modo real, por debajo de este número no se juega online (plan B). |
| `ofertas_abiertas_max`, `eventos` | Ofertas abiertas por jugador y plagas o cosechas por partida. |
| `altura_bloque_arranque` | Solo en modo real, y se pone el día del arranque (sección 8). |
| `bounty`, `fecha_inscripcion`, `fecha_charla` | Textos que salen en el reglamento. |
| `url_miniapp`, `api_escucha` | Solo con Mini App (sección 7). |

Las fechas se pueden cambiar mientras dura la inscripción. Con la partida ya generada, el
escenario, el modo y las fechas no pueden cambiar: si cambian, el bot no arranca.

El token **no** va en este fichero: el bot lo lee de la variable de entorno
`TELEGRAM_BOT_TOKEN`.

## 5. Crear el grupo

1. Crea un grupo y activa los **Temas** (Ajustes del grupo → Temas). Así es un foro.
2. Crea los temas **Registro** y **Cantina**. Si juegas sin Mini App, crea también **Mercado**
   (con Mini App, Mercado solo hace falta para el plan B, sección 9).
3. Añade el bot como **administrador** con estos permisos: invitar usuarios mediante enlace y
   gestionar temas. El primero sirve para que el bot cree el enlace de entrada y apruebe a los
   inscritos; el segundo, para que pueda escribir en temas cerrados.
4. Cierra **General** y **Registro** (⋮ → Cerrar tema): ahí solo escribe el bot. La charla entre
   jugadores va en Cantina.
5. Con el bot ya en marcha (sección 6), escribe tú, dentro de cada tema:
   `/aqui registro`, `/aqui cantina` y, si lo has creado, `/aqui mercado`.
   El bot responde «Tema … fijado». No hace falta buscar ningún id.
6. `/publicar_reglamento` (en privado al bot): publica el reglamento en General. Fíjalo a mano.

Nadie entra al grupo por su cuenta: el bot crea un enlace con solicitud de entrada y solo
aprueba a quien está inscrito. A cada inscrito le manda el enlace por privado.

## 6. El servicio

Un usuario sin privilegios, el código en `/srv/colonia` y el token en un fichero que solo lee
ese usuario:

```sh
sudo useradd --system --home /srv/colonia colonia
sudo install -d -m 700 -o colonia /etc/colonia
echo 'TELEGRAM_BOT_TOKEN=<token>' | sudo tee /etc/colonia/real.env >/dev/null
sudo chmod 600 /etc/colonia/real.env && sudo chown colonia /etc/colonia/real.env
sudo chown -R colonia /srv/colonia/data
```

`/etc/systemd/system/colonia-real.service`:

```ini
[Unit]
Description=La Colonia Marciana, bot de la partida real
After=network-online.target
Wants=network-online.target
ConditionPathExists=/srv/colonia/data/real/partida.toml

[Service]
Type=simple
User=colonia
WorkingDirectory=/srv/colonia
EnvironmentFile=/etc/colonia/real.env
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/srv/colonia/.venv/bin/python -m menger.telegram.bot --config data/real/partida.toml
Restart=on-failure
RestartSec=10
# 2 = configuración inválida: reintentar no sirve de nada.
RestartPreventExitStatus=2
TimeoutStopSec=90s
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/srv/colonia/data/real

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now colonia-real
journalctl -u colonia-real -f
```

Códigos de salida: **2**, la configuración es inválida o no encaja con la partida guardada (en
el log sale `no arranco: …`); **3**, el API de la Mini App dejó de servir y systemd lo reinicia.

Reiniciar es seguro en cualquier momento. Al arrancar, el bot se pone al día:

- antes de la partida o durante la inscripción, no hace nada;
- a mitad de partida, ejecuta una vez las medianoches que se perdió (con su hash, su resumen
  y su copia) y envía los mensajes que quedaron pendientes;
- con la partida cerrada, no repite nada; si se cayó entre el cierre y el export, lo completa.

Los mensajes que los jugadores mandan con el servidor apagado (Telegram los guarda hasta 24 h)
se procesan al volver, con la hora del momento de procesarlos.

## 7. La Mini App

Se sirve la carpeta `miniapp-web/web/` como estáticos y se pasa `/api/` al bot, todo en el
mismo origen. En el `partida.toml`:

```toml
url_miniapp = "https://colonia.ejemplo.org/"
api_escucha = "127.0.0.1:8711"     # dirección privada; nunca 0.0.0.0
```

Si el servidor web está en otra máquina, `api_escucha` es una IP privada (por ejemplo, de una
VPN) y el proxy apunta a ella.

Caddy, con la CSP del anexo de `docs/api-miniapp.md`:

```
colonia.ejemplo.org {
    handle /api/* {
        reverse_proxy 127.0.0.1:8711
    }
    handle {
        root * /srv/colonia-web
        file_server
        header Content-Security-Policy "default-src 'none'; script-src 'self' https://telegram.org; connect-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; frame-ancestors https://web.telegram.org; base-uri 'none'; form-action 'none'"
    }
}
```

`/srv/colonia-web` es una copia de `miniapp-web/web/` (o el paquete de `miniapp-web/empaquetar.sh`).
Comprueba que `index.html` lleva `<meta name="app-modo" content="api">`.

Luego, en @BotFather: `/newapp`, eliges el bot, la URL del dominio, un nombre corto (sale en el
enlace `t.me/<bot>/<nombre corto>`) y una imagen de 640×360 (hay una en
`miniapp-web/botfather/`). Ese enlace es el que se fija en el grupo.

Con `url_miniapp` puesto, las ofertas viven en la app y el tema Mercado no se usa, salvo con el
plan B.

## 8. Llevar la partida

Todo lo del organizador se hace **en privado con el bot**, salvo `/aqui`.

**Inscripción.**
- Con códigos: `/codigos 40` crea 40 códigos de un solo uso, cada uno con su enlace directo
  `t.me/<bot>?start=CÓDIGO`. Para repartirlos en papel:
  `.venv/bin/python herramientas/tarjetas.py --bot <usuario del bot> --hasta "domingo 8 a las 23:59" -o tarjetas.html < codigos.txt`
  (pega en `codigos.txt` la respuesta de `/codigos`; ocho tarjetas con QR por hoja A4).
- Sin código: quien escribe `/start` al bot deja una solicitud; te llega con botones de Aprobar y
  Rechazar, y `/pendientes` las vuelve a mostrar.
- Para jugar hace falta un @usuario de Telegram. Te llega un aviso por cada alta. `/estado`
  dice cómo va.

**Cierre de la inscripción.** `/cerrar_inscripcion` genera el reparto (dotaciones y encargos).
En modo real, si hay menos inscritos que `minimo_inscritos`, la partida pasa a plan B y **no
tiene vuelta atrás**: mira `/estado` antes.

**Arranque.** El sorteo del premio se decide con un bloque de Bitcoin que se fija al arrancar:
1. Poco antes de la hora de arranque, mira en un explorador la altura del último bloque y ponla
   en `altura_bloque_arranque`.
2. Reinicia el servicio para que la lea.
3. A la hora de arranque, `/arrancar`. El bot publica en Registro el hash génesis y el bloque
   del sorteo (la altura + 6 por cada hora de partida + 72), y manda a cada jugador su
   inventario y su primer encargo.

**Durante la partida.** Cada medianoche el bot entrega los encargos, repone, aplica los
sucesos, publica el hash del día y la clasificación, y guarda una copia. Comandos útiles:
- `/pausar` y `/reanudar`;
- `/ajuste @usuario <+/-cantidad> <bien> <motivo>`, para corregir un inventario (queda en el
  Registro);
- `/plan_b on|off`, si la Mini App falla: las ofertas pasan al tema Mercado (hay que haberlo
  creado y ligado con `/aqui mercado`);
- `/exportar`, para sacar el export en cualquier momento.

**Cierre.** A la hora de cierre el bot cierra solo: entrega el último encargo, calcula las
papeletas, publica el resultado y deja el export en `data/real/export/` (CSV del génesis, los
hashes, los eventos, los encargos, los jugadores y las papeletas).

**Sorteo.** Cuando se mina el bloque del sorteo:

```sh
.venv/bin/python herramientas/sorteo.py --export data/real/export --sal <sal> --bloque <hash del bloque>
```

La sal está en la base de datos (`SELECT sal FROM partida`) y no la ve nadie durante la partida:
la revelas al anunciar el ganador. Con ella, el export y el hash del bloque, cualquiera puede
repetir el sorteo y comprobar los hashes de cada noche.

**Después.**
- `.venv/bin/python herramientas/tabla_bienes.py data/real/partida.sqlite -o tabla.md`: cuánto
  circuló cada bien y cuánto se aceptó sin necesitarlo, por día.
- `menger/metrica/`: la autopsia de la partida.

## 9. Copias y datos

El bot deja copias en `data/<partida>/backups/`: `partida-dia-<n>.sqlite` después de cada
medianoche y `partida-cierre.sqlite` al cerrar. Llévalas fuera del servidor (por ejemplo, con
un timer de systemd), **cifradas y a un destino privado**: contienen los @usuarios y los ids de
Telegram de los jugadores. Por lo mismo, `data/` nunca va al repositorio (ya está en
`.gitignore`).

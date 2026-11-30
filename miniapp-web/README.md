# Front de la Mini App

Front de la Mini App de Telegram, cableado contra el **contrato del API v2.0** (`docs/api-miniapp.md` en la raíz del repositorio): un encargo por día, entrega a medianoche, días cumplidos, clasificación y premio por sorteo. Son ficheros estáticos sin paso de compilación ni dependencias. **Se despliega solo la carpeta `web/`.**

Escrito por Kilombino (v1.1 a v1.3.1) y adaptado al contrato v2.

| Fichero | Qué hace |
|---|---|
| `web/index.html` | Página. Carga `telegram-web-app.js` y los scripts. |
| `web/app.js` | Pinta `GET /api/estado` y llama a las rutas de escritura. **No tiene reglas de juego**: los errores se muestran con el `mensaje` del bot. |
| `web/api.js` | Transporte: cabecera `X-Telegram-Init-Data`, `Idempotency-Key` por acción y errores `{error, mensaje}`. |
| `web/sky.js` | Cabecera animada (Marte o aldea) con el cielo a la hora de Madrid. Es decoración: no muestra datos. |
| `demo/mock.js` | Servidor de mentira que cumple el contrato. **No va en el paquete de producción**: `web/app.js` solo lo carga en modo demo. |
| `tests/` | Comprueban que el mock y el cliente cumplen el contrato: `node --test tests/*.test.js`. `estado-api-v2.json` es un volcado del API real (lo genera `python tests/volcar_estado_api.py` desde la raíz del repositorio) y un test compara su forma con la del mock. |
| `empaquetar.sh` | Hace el paquete reproducible de `web/` para un tag, con su sha256. |
| `web/fonts/` | Fuentes servidas desde el propio dominio (subconjunto latin) y sus licencias OFL. |

## Cómo verlo

```bash
python3 -m http.server 8765
```

Desde esta carpeta (`miniapp-web/`), abre `http://localhost:8765/web/`. Fuera de Telegram no hay `initData`, así que arranca en **modo demo**: usa el mock, juegas como `ana` y puedes simular medianoches y el cierre. Para verlo así en local, pon `app-modo` en `demo` (ver abajo). En la demo, `#aldea` elige el escenario de la aldea y `#quieto` para a los jugadores inventados; el botón de arriba simula la medianoche (entrega, reposición y sucesos) y, el último día, el cierre.

## Desplegar

**Modo.** `index.html` trae `<meta name="app-modo" content="api">`:
- `api`: dentro de Telegram habla con el API. Fuera de Telegram solo muestra «Abre la app desde Telegram», sin pedir datos.
- `demo`: datos de ejemplo en todas partes, también dentro de Telegram. Sirve para probar sin API.

- El mismo front sirve para varias partidas, cada una con su bot y su API en `/api/`, en el mismo origen (por ejemplo, `https://aldea.ejemplo.org/` y `https://colonia.ejemplo.org/`). Antes de que llegue `partida.escenario`, la marca y el paisaje salen de `<meta name="app-escenario" content="marte">` (o `aldea`) si está puesto, o si no del primer trozo del nombre de dominio (`aldea.…` o `colonia.…`). Si el API va en otra ruta, cambia `<meta name="app-api" content="/api">` en `index.html`.
- En @BotFather, `/newapp` (o el apartado de Mini App) con esa URL. Así se obtiene el enlace `t.me/<bot>/<app>` para fijarlo en el grupo y el botón de menú del privado.
- La CSP del anexo del contrato encaja: no hay scripts en línea, las fuentes son del propio dominio y el único origen externo es `telegram.org`.

## Entregas

Cada versión que se despliega lleva un tag (`v2.0.0`…). Se despliega el contenido de `web/` de ese tag. Para comprobar lo que se despliega:

```bash
./empaquetar.sh v2.0.0
```

Escribe el `.tar.gz` y un `.sha256` con tres comprobaciones:
- `arbol`: `git rev-parse v2.0.0:web` (o `v2.0.0:miniapp-web/web` dentro del repositorio del juego). Es el mismo en cualquier máquina.
- `contenido`: sha256 del `.tar` sin comprimir (`gzip -dc … | sha256sum`). El `.tar` lo hace `git archive` con permisos fijos, así que tampoco depende de la máquina, ni de Linux o macOS ni de la umask.
- `tar.gz`: solo orientativo, porque el gzip de GNU y el de macOS comprimen distinto.

## Lo que hace el front con el contrato

- Pide `/api/estado` al abrir, al volver al primer plano y cada 15 s. Tras la primera carga usa `registro_desde`.
- Cada acción del usuario lleva su `Idempotency-Key`. Solo se reutiliza si la petición no tuvo respuesta (corte de red) y el usuario pulsa «Reintentar».
- Muestra `401 init_data_caducado`, `init_data_invalido` y `403 no_inscrito` como pantallas que bloquean la app y explican qué hacer. Un `429` pausa el sondeo 60 s.
- Avisa cuando alguien acepta tu oferta, cuando te dan algo, cuando hay un ajuste, cuando pasa la medianoche (también si ha pasado desde la última visita) y al cierre.
- Mercado en el orden del API, sin filtros ni búsqueda. Tus ofertas van en una sección fija arriba («Tus ofertas · n de 3») y debajo las de los demás, también en el orden del API.
- No hay `/dar` sin una pantalla de confirmación previa.

## Cambios

### v2.0 (juego con un encargo por día)

- **Contrato v2.0.** Si el servidor responde con otra `version`, la app se bloquea con «Hay que actualizar la app» en vez de pintar datos mal.
- **Encargo de hoy** (`encargo` = `{dia, entrega, bienes}` o `null`): «Tu encargo de hoy · sol 2 de 5», con lo que tienes y lo que te falta, y cuándo se entrega (a medianoche, o al cierre el último día), todo o nada. Al cambiar `encargo.dia`, aviso «Nuevo encargo para hoy».
- **Tus días** (`mis_dias`): cinco casillas (cumplido, sin cumplir o por jugar), el total y la racha desde 2. Al cerrarse un día, aviso «Día N cumplido: encargo entregado» o «sin cumplir: no se ha entregado nada».
- **Clasificación** (`clasificacion`): en el Registro, tal como la publica el grupo: por días cumplidos, sin puesto, solo quien lleva alguno y la racha desde 2. No se destaca más que el mercado.
- **Premio y sorteo** (`partida.premio_sats`, `sorteo.bloque`): una línea bajo tus días. Con 0, «Esta partida no tiene premio».
- **Cierre** (`cierre` = `{dias_cumplidos, papeletas}`): «Has cumplido 3 de 5 días: tienes 3 papeletas para el sorteo».
- Fuera `ingreso_diario`: el almacén dice que cada noche se repone lo consumido. Los avisos de la noche («Esta noche: −6 Fibra, +2 Musgo») incluyen la entrega y la reposición.
- Eventos: sin cambios. Solo se ven los que ya han pasado, y no se dice cuántos quedan.
- `empaquetar.sh` funciona también desde una subcarpeta de otro repositorio.
- El mock cumple la v2: encargo por día, entrega, reposición, sucesos, clasificación y cierre con papeletas.

### v1.3.1

- Sección fija «Tus ofertas» arriba del Mercado, con el contador y su botón Retirar. Debajo, «De los demás». No filtra por necesidad: solo separa lo que has publicado tú (`mia: true`). Sin cambios en el API.

### v1.3 (piloto C)

- **Eventos de la noche** (`eventos`): en el Registro, arriba del día de su noche («Noche 2: plaga en Resina. Cada uno pierde un tercio de su Resina.»), y como aviso al pasar la medianoche o al abrir si hay alguno nuevo desde la última visita. Se aceptan `tipo` `plaga` y `cosecha`/`buena_cosecha`.
- **Ingreso diario**: línea fija en el almacén si `partida.ingreso_diario` es mayor que 0. Al pasar la medianoche con la app abierta, aviso con la diferencia del almacén sin el perecedero («Esta noche: +1 Barro»), salvo que en el mismo sondeo haya operaciones tuyas.
- **Máximo de ofertas abiertas** (`partida.ofertas_abiertas_max`, `null` sin límite): «Tus ofertas abiertas: 2 de 3» en el Mercado. Con el máximo, Ofrecer y Contraofertar quedan desactivados («Retira alguna para publicar otra»). El `409 demasiadas_ofertas` se muestra con su `mensaje`.
- **Ofertas dirigidas** (v1.2): fuera la tarjeta «Solo para @x».
- El mock cumple la v1.3 (encargos de 12 unidades, dotaciones de 18, eventos, ingreso, máximo de 3) y tiene la aldea (`#aldea`; `#quieto` para a los jugadores inventados).

### v1.1.x

- Sin «Menger» a la vista del jugador (D21): la marca es «Colonia» o «Aldea» según el escenario, y «Partida» si no lo conoce.
- Ningún nombre interno lleva «menger» (metas `app-api` y `app-modo`, globales `AppApi`, `AppSky` y `AppMock`, clave `app.visto.*`), y el `<title>` arranca vacío.
- Oferta fallida: «no tenías saldo suficiente cuando la aceptaron», en segunda persona.

### v1.1

- Escape de HTML en todo lo que viene del API, también números (`Number()`) y hashes.
- «En el bot sería: /ofrecer…» solo aparece en la demo. En el juego real los comandos no se anuncian (D20).
- El día y la semana salen de `partida.arranque`. En `inscripcion` y `generada` se muestra cuándo empieza.
- Contraofertar: bienes invertidos y cantidades en blanco.
- Fuentes servidas desde `fonts/`, sin Google.
- Se usan `premio_sats` (en el encargo, si es mayor que 0), `escenario_textos` (deterioro y jugador) y `mis_ofertas_cerradas` (avisa de las fallidas con su motivo y de las retiradas por comando).

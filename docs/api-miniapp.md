# Menger: contrato del API de la Mini App (v2.0)

Contrato entre el front de la Mini App y el bot, que hace el API (D20). Con esto el front se puede construir con datos de mentira antes de que el API exista. Todos los ejemplos son ficticios.

Estado: **v2.0** (2026-10-10), para el juego real v2 (D28-D40). Implementado en el API (`menger/miniapp/vista.py`). Si algo de aquí no encaja con el front, se cambia aquí antes de implementarlo.

**Cambios desde v1.3** (2026-10-10). **Incompatible:** el juego pasa a un encargo por día (D28), y un front v1.3 no funciona con este API sin cambios. Todo es de `GET /api/estado`; las rutas de escritura no cambian.
- **`version`: 2.**
- **`encargo`** deja de ser una lista y pasa a ser un objeto, o `null` antes del arranque: `{dia, entrega: "medianoche"|"cierre", bienes: [{bien, cantidad_c}]}`.
  - Es solo el encargo **de hoy**: el del día cuya entrega viene, desde la medianoche anterior (D39).
  - Los encargos de días futuros no salen nunca.
  - `entrega` es `"cierre"` el último día (D36): se entrega al cierre, no a medianoche.
- **`mis_dias`** (nuevo): `{dias: [{dia, cumplido}], cumplidos, racha}`. Lo tuyo en los días ya cerrados. `racha` son los días seguidos cumplidos hasta el último cerrado.
- **`clasificacion`** (nueva, pública): `{tras_dia, grupos: [{dias, jugadores: [{usuario, racha}]}]}`. Es la misma que publica el Registro tras cada medianoche (D35, D38 c y D40 b):
  - agrupada por días cumplidos, de más a menos, y sin puesto;
  - solo quien ha cumplido alguno;
  - `racha` es un número solo desde 2 días seguidos, y si no, `null`.
- **`sorteo`** (nuevo): `{bloque}`, la altura del bloque de Bitcoin del sorteo, comprometida en el génesis y pública desde el arranque (D34 y D38 a). Es `null` antes del arranque o si la partida no la tiene.
- **`partida.premio_sats`** es ahora el **bote del sorteo**, para una sola persona (D34), y no un importe por encargo.
- **Fuera `partida.ingreso_diario`:** ya no hay ingreso fijo. Cada noche se repone lo consumido (D29), y lo que recibe cada uno se ve en su `inventario` y en el mensaje de las 08:00 (D40 a).
- **`eventos`** solo lista los que **ya han pasado** (noche, tipo y bien). Ni el plan ni cuántos hay (D40 c). `tipo` es siempre `"plaga"` o `"cosecha"`.
- **`cierre`** (solo con la partida cerrada) pasa de `{cumples}` a `{dias_cumplidos, papeletas}`: una papeleta por día cumplido (D34).


**Historial anterior. Cambios en v1.3** (2026-10-05): cada medianoche puede haber un **ingreso** (cada jugador recibe bienes que no están en su encargo) y un **evento** (plaga o buena cosecha sobre un bien, para todos).
- Nuevos campos en `partida`: `ofertas_abiertas_max` (entero o `null` si no hay límite) e `ingreso_diario` (unidades que recibe cada jugador cada noche; 0 si no hay ingreso).
- Nuevo campo de primer nivel `eventos: [{noche, tipo: "plaga"|"cosecha", bien}]`: público. Lo que recibe o pierde cada uno no sale aquí: se ve en tu `inventario` y te llega por privado del bot.
- El inventario puede cambiar de noche en noche por esto, además del deterioro.

**Cambios en v1.2** (feedback del piloto, 2026-10-05):
- **Ofertas dirigidas ocultas:** una oferta con `destinatario` solo la ven su autor y su destinatario. No aparece en `ofertas` para nadie más, y para un tercero no existe: aceptarla o retirarla da `404 oferta_no_existe`, igual que un id inventado. `oferta_dirigida_a_otro` ya no se devuelve.
- **Como mucho N ofertas abiertas por jugador** (configurable; en el piloto, 3): publicar la siguiente da `409 demasiadas_ofertas`.

**Cambios respecto a v1** (todos aditivos; lo que valía en v1 sigue valiendo):
- **Acceso solo para invitados** (sección 2). Es un requisito del organizador: toda ruta exige `initData` verificado y un `user.id` inscrito en esta partida. Si no, `403` sin ningún dato. Se ata por id, nunca por @handle.
- **Nuevos campos de `partida`:** `arranque` y `premio_sats`.
- **Nuevos campos de primer nivel:** `escenario_textos` y `mis_ofertas_cerradas`.
- **Precisados:** cuándo es `null` `proxima_medianoche` y cuándo aparece `tras_medianoche_c`.
- **Aclaraciones:**
  - la `Idempotency-Key` se guarda por jugador y durante 24 h;
  - los números son enteros;
  - los hashes son hex en minúsculas de 64 caracteres.
- **Anexo:** CSP recomendada para Caddy.

---

## 0. Reglas de diseño que el API impone

No son preferencias de interfaz. Son del diseño del juego (D5, D16, D20 y la mejora de uso 9), y el API las impone no ofreciendo los datos:

1. **Nada de inventarios ni encargos ajenos.** El API solo devuelve los tuyos.
2. **Sin buscador, sin sugerencias, sin precios de referencia.** No hay rutas ni parámetros para buscar contrapartida, emparejar o valorar.
3. **Nada de agregados durante la partida:** ni volumen por bien, ni rankings, ni gráficos de actividad. La única excepción es la clasificación por días cumplidos (D32 y D35), que el Registro ya publica cada noche y que el API devuelve igual: sin inventarios ni nada de lo que se mide. Hacer visible el patrón dirige a los jugadores, por la misma razón que el reglamento no anuncia la hipótesis (D16). El Registro en lista sí, porque ya es público en el grupo.
4. **Mercado sin filtrar ni ordenar** por lo que necesitas o puedes pagar. Las ofertas abiertas van siempre por número, de la más antigua a la más nueva.
5. **Una sola verdad y sin lógica duplicada.** El API vive dentro del proceso del bot y es solo una capa fina de traducción: llama a las **mismas funciones del dominio que los comandos** (`Juego.ofrecer`, `Juego.aceptar`, `Juego.cancelar`, `Juego.dar`, las consultas de saldos y ofertas) y no contiene reglas de juego propias. Toda validación de juego (saldos, D6, D14.6, estados de la partida) ocurre en esas funciones, con sus pruebas ya hechas. Una oferta hecha desde la app sale también en el tema Mercado con su botón, y cada operación se publica en Registro.

6. **Nada de «Menger» visible para el jugador** (D21): ni en la marca de la app (título, cabecera, pantallas), ni en la dirección web, ni en el nombre corto de la Mini App. Para el público de BBO, el nombre anuncia la hipótesis (D16). Lo que el jugador no ve (nombres de ficheros, variables, cabeceras HTTP, rutas) no importa.

Si el front necesita algo que choque con estas reglas, se habla antes. No se resuelve en el front.

---

## 1. Transporte

- Mismo origen: el front y el API van bajo el mismo dominio (por ejemplo `https://<nombre>.<dominio>/` y `https://<nombre>.<dominio>/api/`), así que no hace falta CORS.
- JSON en UTF-8. Los ids, números y cantidades son siempre enteros. Los hashes van en hex en minúsculas, con 64 caracteres. Las fechas en ISO 8601 UTC con `Z`. El front las muestra en hora de Madrid (CET en los textos).
- **Cantidades en centésimas, siempre enteras:** `cantidad_c`. Por ejemplo, `270` son 2,70. Solo el bien perecedero admite valores que no son múltiplo de 100. El front muestra las cantidades con coma decimal.
- **Actualización:** el front pide `GET /api/estado` al abrirse, al volver al primer plano y cada 15 s mientras está visible. No hay websockets en v1.

---

## 2. Acceso: solo juegan los invitados

Requisito del organizador: «que solo puedan jugar los handles de telegram invitados». Se cumple así, y es regla del API, no del front:

1. **Toda ruta**, también `GET /api/estado`, exige un `initData` válido (firma y `auth_date`) **y** que su `user.id` sea el de un jugador inscrito **en esta partida**. Si falla la firma o la fecha: `401` (`init_data_invalido` o `init_data_caducado`). Si el usuario no está inscrito: **`403 no_inscrito`**. En los dos casos la respuesta es solo el error, **sin ningún dato del juego**.
2. **Se ata por `user.id`, nunca por @handle.** Un handle se puede cambiar o reasignar, y el id no. El @handle solo se usa para mostrarlo. Quien se ponga el @ de un inscrito con otro id no entra. Un inscrito que cambie de @ sigue siendo él.
3. **La inscripción es la del bot** (`/start CODIGO`, y D17: el bot solo aprueba la entrada al grupo a los inscritos). La Mini App no inscribe a nadie. Por eso el enlace de la Mini App, compartido fuera del grupo, no da acceso a nada.
4. **Nada que mande el front decide quién eres.** El usuario sale solo de `initData` verificado en el servidor. Nunca de un campo del cuerpo, de la URL ni de otra cabecera.

Implementado y probado en la rama `miniapp` (`menger/miniapp/acceso.py`, `tests/test_miniapp_acceso.py`). Las pruebas cubren:
- un inscrito entra;
- sin cabecera, con firma mala o firmado por otro bot: 401;
- con un `user.id` manipulado: 401;
- caducado o con fecha del futuro: 401;
- con firma buena pero sin estar inscrito: 403;
- con el @ de un inscrito y otro id: 403;
- un inscrito que ha cambiado de @: sigue entrando;
- inscrito en otra partida: 403;
- con campos repetidos o un id que no es entero: 401.

### 2.1 Validación de `initData`

Cada petición lleva la cabecera:

    X-Telegram-Init-Data: <Telegram.WebApp.initData, tal cual, sin decodificar>

El servidor la valida así (documentación de Telegram, «Validating data received via the Mini App»):

1. Parsea `initData` como query string y separa `hash`.
2. Construye `data_check_string`: el resto de pares `clave=valor`, ordenados alfabéticamente por clave y unidos con `\n`.
3. `clave_secreta = HMAC_SHA256(clave="WebAppData", mensaje=<token del bot>)`.
4. `hash_esperado = hex(HMAC_SHA256(clave=clave_secreta, mensaje=data_check_string))`.
5. Compara `hash_esperado` con `hash` en tiempo constante. Si no coinciden: `401 init_data_invalido`.
6. **Frescura:** `auth_date` no puede tener más de 24 h. Si tiene más: `401 init_data_caducado`, y el front pide reabrir la Mini App. El límite es configurable. Un `auth_date` de más de 5 minutos en el futuro: `401 init_data_invalido`.
7. Toma `user.id` (entero) del campo `user` (JSON). Si no está en `jugadores` de esta partida: `403 no_inscrito`. Si hay claves repetidas en `initData`: `401 init_data_invalido`.

**Comprobado (P11, 2026-10-02, primer `initData` real):** desde Bot API 8.0, `initData` trae además `signature` (para la validación con Ed25519 por terceros). En la validación con HMAC, `signature` **entra** en el `data_check_string`: solo se excluye `hash`.

**Nunca:**
- sacar la identidad de otro sitio que no sea `initData` verificado (ni del cuerpo, ni de la URL, ni de otra cabecera);
- registrar `initData` en los logs, porque permite suplantar al jugador durante su vigencia.

El token del bot no sale del proceso del bot.

---

## 3. Errores

Todas las respuestas de error tienen la misma forma:

```json
{ "error": "saldo_insuficiente", "mensaje": "Te falta 1 Fibra: la oferta pide 2 Fibra y tienes 1. La oferta sigue abierta." }
```

`mensaje` viene en español y listo para mostrar: es el mismo texto que da el bot. `error` es estable y sirve para la lógica del front.

| HTTP | `error` | Cuándo |
|---|---|---|
| 400 | `peticion_invalida` | Falta un campo o tiene un tipo o un valor imposible |
| 400 | `bien_desconocido` | Inicial que no existe en el escenario |
| 400 | `cantidad_invalida` | ≤ 0, o con decimales en un bien que no es el perecedero |
| 400 | `mismo_bien` | Ofrecer un bien por el mismo bien |
| 400 | `a_ti_mismo` | Dirigirse una oferta o dar algo a uno mismo |
| 400 | `falta_confirmacion` | `POST /api/dar` sin `"confirmado": true` |
| 401 | `init_data_invalido` | Firma incorrecta o cabecera ausente |
| 401 | `init_data_caducado` | `auth_date` demasiado antiguo |
| 403 | `no_inscrito` | El usuario de Telegram no está inscrito en la partida |
| 403 | `no_es_tuya` | Retirar una oferta ajena |
| 404 | `oferta_no_existe` | |
| 404 | `usuario_no_existe` | @usuario que no está inscrito |
| 409 | `partida_no_en_juego` | Inscripción, generada, pausada o cerrada; el mensaje dice cuál |
| 409 | `oferta_no_abierta` | Ya aceptada, retirada, caducada o fallida |
| 409 | `oferta_propia` | Aceptar tu propia oferta |
| 409 | `oferta_dirigida_a_otro` | Ya no se devuelve (v1.2): para un tercero, una oferta dirigida no existe |
| 409 | `demasiadas_ofertas` | Ya tienes el máximo de ofertas abiertas (en el piloto, 3). Retira alguna |
| 409 | `saldo_insuficiente` | Tú no tienes lo que pide (o lo que das, en `/dar`). La oferta sigue abierta. |
| 409 | `autor_sin_saldo` | El autor ya no tiene lo que ofrecía. La oferta se cierra como fallida (D14.6). |
| 429 | `demasiadas_peticiones` | Límite de peticiones superado (ver 3.1) |

### 3.1 Límites de peticiones

Los aplica el API, porque el proxy de delante no limita:

1. **Por IP de origen, antes de comprobar la firma:** 600 por minuto. Es barato y sirve para que no se pueda gastar CPU con firmas falsas. Es generoso a propósito: los jugadores que comparten la wifi del local salen con una sola IP, y unas 30 personas sondeando cada 15 s ya hacen unas 120 peticiones por minuto.
2. **Por jugador (`user.id`), después de comprobar el acceso:** 60 por minuto. El sondeo normal hace 4.

Con cualquiera de los dos se responde `429 demasiadas_peticiones` y el front pausa el sondeo 60 s.

---

## 4. Rutas

### `GET /api/estado`

Todo lo que necesita la app en una llamada. Solo datos propios y datos públicos.

```json
{
  "version": 2,
  "ahora": "2026-11-03T13:32:00Z",
  "partida": {
    "escenario": "marte",
    "estado": "en_juego",
    "dia": 2,
    "dias_totales": 5,
    "medianoches_pasadas": 1,
    "medianoches_totales": 4,
    "proxima_medianoche": "2026-11-03T23:00:00Z",
    "arranque": "2026-11-02T09:00:00Z",
    "cierre": "2026-11-06T21:00:00Z",
    "tasa_perecedero_pct": 10,
    "premio_sats": 30000,
    "ofertas_abiertas_max": 3
  },
  "escenario_textos": {
    "lugar": "la colonia",
    "jugador": "colono",
    "jugadores": "colonos",
    "bienes_colectivo": "suministros",
    "deterioro": "se sublima"
  },
  "bienes": [
    { "inicial": "H", "nombre": "Hielo", "perecedero": true },
    { "inicial": "M", "nombre": "Musgo", "perecedero": false },
    { "inicial": "F", "nombre": "Fibra", "perecedero": false },
    { "inicial": "R", "nombre": "Regolito", "perecedero": false },
    { "inicial": "E", "nombre": "Esporas", "perecedero": false },
    { "inicial": "P", "nombre": "Poliuretano", "perecedero": false }
  ],
  "yo": { "usuario": "ana" },
  "inventario": [
    { "bien": "H", "cantidad_c": 300, "tras_medianoche_c": 270 },
    { "bien": "F", "cantidad_c": 400 },
    { "bien": "R", "cantidad_c": 200 }
  ],
  "encargo": {
    "dia": 2,
    "entrega": "medianoche",
    "bienes": [
      { "bien": "M", "cantidad_c": 600 },
      { "bien": "E", "cantidad_c": 400 },
      { "bien": "P", "cantidad_c": 200 }
    ]
  },
  "mis_dias": {
    "dias": [ { "dia": 1, "cumplido": true } ],
    "cumplidos": 1,
    "racha": 1
  },
  "clasificacion": {
    "tras_dia": 1,
    "grupos": [
      { "dias": 1, "jugadores": [ { "usuario": "ana", "racha": null }, { "usuario": "carla", "racha": null } ] }
    ]
  },
  "eventos": [],
  "sorteo": { "bloque": 870720 },
  "ofertas": [
    {
      "id": 14,
      "autor": "bruno",
      "da": { "bien": "M", "cantidad_c": 100 },
      "pide": { "bien": "F", "cantidad_c": 100 },
      "destinatario": null,
      "mia": false,
      "para_mi": false,
      "creada": "2026-11-03T10:05:12Z"
    },
    {
      "id": 15,
      "autor": "ana",
      "da": { "bien": "H", "cantidad_c": 150 },
      "pide": { "bien": "E", "cantidad_c": 100 },
      "destinatario": "carla",
      "mia": true,
      "para_mi": false,
      "creada": "2026-11-03T11:20:40Z"
    }
  ],
  "mis_ofertas_cerradas": [
    { "id": 12, "estado": "aceptada", "motivo": null, "cerrada": "2026-11-03T09:41:03Z" },
    { "id": 9, "estado": "fallida", "motivo": "saldo insuficiente del autor", "cerrada": "2026-11-03T08:02:11Z" }
  ],
  "registro": [
    {
      "numero": 7,
      "ts": "2026-11-03T09:41:03Z",
      "tipo": "INTERCAMBIO",
      "de": "bruno",
      "a": "carla",
      "da": { "bien": "R", "cantidad_c": 100 },
      "recibe": { "bien": "H", "cantidad_c": 120 },
      "oferta_id": 12
    },
    {
      "numero": 8,
      "ts": "2026-11-03T12:02:51Z",
      "tipo": "TRANSFERENCIA",
      "de": "dani",
      "a": "ana",
      "da": { "bien": "F", "cantidad_c": 100 },
      "recibe": null,
      "oferta_id": null
    }
  ],
  "hashes": {
    "genesis": "9f2c…e41a",
    "dias": [ { "dia": 1, "hash": "4b7d…0c93" } ]
  }
}
```

Notas:
- **`partida.proxima_medianoche`:**
  - `null` cuando ya no quedan medianoches (el último día), y también en `inscripcion`, `generada` y `cerrada`;
  - en `pausada` **no** es `null`, porque el deterioro sigue durante la pausa (D14);
  - cuando es `null` en juego, la cuenta atrás va a `cierre`.
- **`partida.arranque`:** el día 1 es la fecha de `arranque` en hora de Madrid. El día y la semana se calculan desde aquí, no desde `cierre`. Está también en `inscripcion` y `generada`, para mostrar cuándo empieza.
- **`partida.premio_sats`:** entero o `null` si no está fijado. En el piloto vale `0`. El front decide si lo muestra.
- **`escenario_textos`:** los textos de ambientación del escenario. La decoración propia del front (por ejemplo «Colonia» o «Sol») puede ir por `partida.escenario`, con un texto genérico de reserva para escenarios que no conozca.
- **`mis_ofertas_cerradas`:**
  - solo **tus** ofertas cerradas desde la última medianoche (o desde el arranque, el primer día), de la más reciente a la más antigua;
  - `estado`: `aceptada`, `cancelada`, `caducada` o `fallida`;
  - `motivo`: el texto del bot cuando lo hay; por ejemplo, la fallida de D14.6;
  - es información propia y no choca con la regla 1.
- **`inventario`:** solo los bienes con saldo mayor que 0. El progreso del encargo lo calcula el front con `inventario` y `encargo`, como hace `/inventario` (mejora de uso 1). `tras_medianoche_c` solo aparece en el perecedero **y solo si hay una medianoche siguiente** (`proxima_medianoche` no nula). Aplica el mismo redondeo que el bot. Es información sobre lo tuyo, no del mercado.
- **`ofertas`:** solo las abiertas que puedes ver (las dirigidas, solo si eres su autor o su destinatario), por `id` ascendente. Sin parámetros de filtro ni de orden (regla 4). `mia` y `para_mi` solo sirven para pintar «es tuya» o «es para ti».
- **`registro`:**
  - Solo operaciones publicadas (INTERCAMBIO, TRANSFERENCIA y AJUSTE) con su número público. El deterioro no se publica (D5).
  - En un intercambio, `de` es el autor de la oferta: `da` es lo que entrega el autor y `recibe` lo que recibe a cambio, igual que el texto del tema Registro.
  - Un AJUSTE lleva `de: null`, `a`, `da` con signo y `motivo`.
  - Para no traerlo todo cada vez, se puede pedir `GET /api/estado?registro_desde=<número>`, y entonces solo vienen las operaciones con número mayor.
- **`hashes`:** los mismos que se publican en Registro.
- **`encargo`** (v2): el de hoy, con `dia` y `entrega`. Cambia en cuanto se hace la medianoche, no por el reloj. El progreso (tienes y te falta) lo calcula el front con `inventario`, como hace `/encargo`.
- **`mis_dias`, `clasificacion` y `sorteo`** (v2): ver «Cambios desde v1.3». La clasificación se puede pintar tal cual: ya viene agrupada y ordenada, y no hay que reordenarla ni numerar puestos (D40 b).
- **Fuera de la partida en juego:** en `inscripcion`, `inventario`, `ofertas` y `registro` vienen vacíos; `encargo` es `null` (también con la partida `cerrada`: el resultado va en `cierre`), `mis_dias.dias` es `[]` y `clasificacion.grupos` es `[]`. En `cerrada` se añade `"cierre": { "dias_cumplidos": 3, "papeletas": 3 }`, que es solo lo tuyo. La lista de papeletas ya es pública en Registro.

### `POST /api/ofertas`

Equivale a `/ofrecer`. Publica la oferta en el tema Mercado con sus botones Aceptar y Retirar.

```json
{ "da": { "bien": "H", "cantidad_c": 150 }, "pide": { "bien": "E", "cantidad_c": 100 }, "destinatario": "carla" }
```

- `destinatario` es opcional: un @usuario sin la @, o `null`.
- No se comprueba el saldo al publicar (D6): se comprueba al aceptar.
- Respuesta `201`: `{ "oferta_id": 15 }`.

**Contraofertar** (front): es la mejora 4 del bot, una oferta dirigida al autor de otra, y por debajo es un `POST /api/ofertas` normal. Si se precarga, que sea con los bienes invertidos y **las cantidades en blanco**. Con las mismas cantidades sería la misma operación que aceptar: lo que se negocia son las condiciones.

### `POST /api/ofertas/{id}/aceptar`

Equivale al botón Aceptar. Es atómico: se mueven las dos partes o ninguna.

- Respuesta `200`: `{ "numero": 9 }`, el número público de la operación en Registro.
- Errores: `oferta_no_abierta`, `oferta_propia`, `oferta_dirigida_a_otro`, `saldo_insuficiente` (la oferta sigue abierta) y `autor_sin_saldo` (la oferta se cierra).

### `DELETE /api/ofertas/{id}`

Equivale a Retirar o a `/retirar n`. Solo vale para el autor y mientras la oferta esté abierta.

- Respuesta `200`: `{ "oferta_id": 15, "estado": "cancelada" }`.

### `POST /api/dar`

Equivale a `/dar`. No tiene vuelta atrás, así que el front **tiene que** pedir confirmación antes de llamar, y el API exige que conste.

```json
{ "destinatario": "carla", "bien": "F", "cantidad_c": 100, "confirmado": true }
```

- Respuesta `200`: `{ "numero": 10 }`.

### Doble envío

Todas las rutas que escriben (`POST` y `DELETE`) aceptan la cabecera `Idempotency-Key: <uuid generado por el front>`. Si llega dos veces la misma clave del mismo jugador, la segunda devuelve la misma respuesta que la primera sin repetir nada. Las claves se guardan **por jugador** (la misma clave de dos jugadores son dos acciones) y durante **24 h**. Así una doble pulsación nunca publica dos ofertas ni da dos veces, igual que con los botones del bot. El front genera una clave por acción del usuario, no una por reintento.

---

## 5. Lo que no hay (a propósito)

- No hay `GET` de inventarios o encargos de otros, ni de los saldos de nadie.
- No hay búsqueda de ofertas, ni filtros por bien, ni orden por precio o por necesidad.
- No hay estadísticas, gráficos, volúmenes por bien ni rankings durante la partida. Si se quieren gráficos para la charla, se hacen después del cierre con el export, fuera de la app.
- No hay chat: la conversación sigue en el grupo (Mercado y Cantina).
- No hay inscripción desde la app: se sigue haciendo con `/start CODIGO` en el bot.
- Los comandos de texto siguen funcionando como plan B oculto (D20): no se anuncian, pero si la web cae se puede jugar por Telegram. Una oferta hecha por comando aparece en la app, y al revés, porque es el mismo libro.

---

## 6. Para el front

- Abrir la Mini App: desde el botón de menú del privado con el bot, y con un enlace `t.me/<bot>/<app>` fijado en el grupo (en los grupos, los botones `web_app` no funcionan).
- Si recibe `401 init_data_caducado`, pedir al jugador que cierre y vuelva a abrir la app.
- Los textos de error (`mensaje`) se muestran tal cual.
- Todo lo que llegue del API y se pinte con `innerHTML` pasa por el escape de HTML, también los números (o se convierte con `Number()`) y los hashes.
- Nada de mostrar la sintaxis de los comandos fuera del modo demo. En el juego real los comandos son un plan B oculto (D20).
- Fuentes servidas desde el propio dominio, no desde Google: se evita que vea la IP de cada jugador. `telegram-web-app.js` sí se carga de `telegram.org`.
- Los nombres, iniciales y textos del escenario vienen en `bienes`. No los escribas fijos: el piloto usa la aldea y el juego real, Marte.
- Hora: mostrar CET, y la cuenta atrás a `proxima_medianoche` y a `cierre`.
- Datos de mentira: los ejemplos de este documento sirven tal cual para el desarrollo.

---

## 7. Pendiente

- Dependencia aiohttp (D20, abierto).

---

## Anexo: CSP recomendada (Caddy)

Segunda barrera contra XSS. Con el front y el API en el mismo origen y las fuentes servidas desde el dominio:

```
Content-Security-Policy: default-src 'none'; script-src 'self' https://telegram.org; connect-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; frame-ancestors https://web.telegram.org; base-uri 'none'; form-action 'none'
```

- `style-src 'unsafe-inline'`: el front usa atributos `style`.
- `frame-ancestors https://web.telegram.org`: los clientes nativos de Telegram abren la Mini App en su propio visor; el cliente web la abre en un iframe de `web.telegram.org`. **Comprobado**: la app carga en web.telegram.org.
- No ponen CSP los ficheros del API (`/api/`), porque devuelven JSON; basta con `Content-Type: application/json` y `X-Content-Type-Options: nosniff`.

{bienvenida}

**Los seis {bienes_colectivo}:** {lista_bienes}. Se escriben con su nombre o su inicial ({lista_iniciales}). {El_perecedero} admite decimales: 1,5 o 1.5.

**{El_perecedero} {deterioro}.** Cada medianoche (CET) pierdes el {tasa}% {del_perecedero} que tengas. Los demás {bienes_colectivo} no se estropean. {El_perecedero} se cuenta con decimales: si tu encargo pide 2 y tienes 1,99, no llegas.

**{En_lugar} no hay dinero:** está prohibido pagar con sats, euros o cualquier cosa de fuera del juego. Solo se comercia con los seis {bienes_colectivo}.

## Cómo se juega

1. **Inscripción** (hasta {fecha_inscripcion}): necesitas un @usuario de Telegram. Abre el bot y pulsa Iniciar: el organizador aprueba tu solicitud. Si te dieron un código, escribe `/start TUCODIGO` (o escanea su QR) y entras al momento. El bot te envía el enlace del grupo: pide entrar.
2. **Un encargo cada día** ({dias_comercio} días, de {fecha_arranque} a {fecha_cierre}): cada día tienes un encargo secreto nuevo, de {unidades} unidades de 2 o 3 {bienes_colectivo}. Lo ves desde medianoche con /encargo, y a las 08:00 el bot te lo cuenta por privado con lo que pasó por la noche. A las 20:00, si aún no tienes completo el encargo del día, el bot te dice por privado qué te falta. Tu inventario dura toda la partida.
3. **Entrega, todo o nada**: a medianoche, si tienes completo el encargo del día, se consume y cuenta como día cumplido. Si te falta algo, no se toca nada y ese encargo se pierde. El último día se entrega al cierre, a las {hora_cierre}.
4. **Comercio**: negocia donde quieras, pero una operación solo cuenta si pasa por el bot.

## Comandos

**/ofrecer** <cantidad> <bien> por <cantidad> <bien> [@usuario]
Publica una oferta en Mercado. Con @usuario, solo esa persona la ve y puede aceptarla. Si respondes al mensaje de una oferta, la tuya va dirigida a su autor. Escribe solo /ofrecer y el bot te guía con botones.
Ej.: /ofrecer 2 {ejemplo_perecedero} por 1 {ejemplo_bien1}

**Aceptar** y **Retirar**: botones bajo cada oferta. Se mueven las dos partes o ninguna. También /retirar <número>.

**/dar** @usuario <cantidad> <bien>: da algo sin pedir nada a cambio, con confirmación.
Ej.: /dar @ana 1 {ejemplo_bien2}

**/encargo**: tu encargo de hoy y lo que te falta. **/inventario**: lo que tienes. **/clasificacion** y **/mercado**: por privado.

Las ofertas **caducan a medianoche** y publicarlas no te bloquea nada: {texto_abiertas}

<!-- mensaje 2 -->{texto_noche}

## Clasificación y premio

Cada noche el Registro publica cuántos días ha cumplido cada uno (solo quien lleva alguno), con los empates en el mismo puesto y las rachas de dos o más días seguidos.

{texto_premio}

## El grupo

**Registro**: solo escribe el bot (operaciones, sucesos de la noche y clasificación). **Mercado**: ofertas. **Cantina**: lo demás.

Consejo: fija arriba el chat con el bot y el grupo (mantén pulsado el chat y elige Fijar) para tenerlos a mano.

## Transparencia

- Todas las operaciones y los días cumplidos se publican en el Registro **con tu handle de Telegram**. Tu inventario y tus encargos no.
- Al arrancar se publica un hash que fija el reparto, los encargos de todos los días y el azar, y cada noche otro encadenado al anterior: nadie, ni el organizador, puede retocar nada sin que se note. En la charla se revela la clave para comprobarlo.
- Al participar aceptas que tu handle y tus operaciones aparezcan en la charla de {fecha_charla} en BBO, donde se analizará la partida.

# Reglamento — Menger (borrador)

> Texto para publicar fijado en el grupo antes de empezar. Las fechas entre [corchetes] se fijan al lanzar. Va en dos mensajes fijados, en orden: el segundo empieza en «Por la noche».

---

**Bienvenido a la colonia.**

Estás en Marte con otros colonos. Cada uno ha recibido una mezcla de suministros, y cada día tiene un encargo secreto: reunir unos suministros concretos antes de medianoche. Nadie tiene todo lo que necesita. Toca comerciar.

**Los seis suministros:** Hielo, Musgo, Fibra, Regolito, Esporas y Poliuretano. Se escriben con su nombre o su inicial (H, M, F, R, E, P). El Hielo admite decimales: 1,5 o 1.5.

**El Hielo se sublima.** Cada medianoche (CET) pierdes el 10% del Hielo que tengas. Los demás suministros no se estropean. El Hielo se cuenta con decimales: si tu encargo pide 2 y tienes 1,99, no llegas.

**En la colonia no hay dinero:** está prohibido pagar con sats, euros o cualquier cosa de fuera del juego. Solo se comercia con los seis suministros.

## Cómo se juega

1. **Inscripción** (hasta [fecha]): necesitas un @usuario de Telegram. Abre el bot y pulsa Iniciar: el organizador aprueba tu solicitud. Si te dieron un código, escribe `/start TUCODIGO` (o escanea su QR) y entras al momento. El bot te envía el enlace del grupo: pide entrar.
2. **Un encargo cada día** (5 días, de [fecha] a [fecha y hora]): cada día tienes un encargo secreto nuevo, de 12 unidades de 2 o 3 suministros. Lo ves desde medianoche con /encargo, y a las 08:00 el bot te lo cuenta por privado con lo que pasó por la noche. A las 20:00, si aún no tienes completo el encargo del día, el bot te dice por privado qué te falta. Tu inventario dura toda la partida.
3. **Entrega, todo o nada**: a medianoche, si tienes completo el encargo del día, se consume y cuenta como día cumplido. Si te falta algo, no se toca nada y ese encargo se pierde. El último día se entrega al cierre, a las 22:00.
4. **Comercio**: negocia donde quieras, pero una operación solo cuenta si pasa por el bot.

## Comandos

**/ofrecer** <cantidad> <bien> por <cantidad> <bien> [@usuario]
Publica una oferta en Mercado. Con @usuario, solo esa persona la ve y puede aceptarla. Si respondes al mensaje de una oferta, la tuya va dirigida a su autor. Escribe solo /ofrecer y el bot te guía con botones.
Ej.: /ofrecer 2 hielo por 1 musgo

**Aceptar** y **Retirar**: botones bajo cada oferta. Se mueven las dos partes o ninguna. También /retirar <número>.

**/dar** @usuario <cantidad> <bien>: da algo sin pedir nada a cambio, con confirmación.
Ej.: /dar @ana 1 fibra

**/encargo**: tu encargo de hoy y lo que te falta. **/inventario**: lo que tienes. **/clasificacion** y **/mercado**: por privado.

Las ofertas **caducan a medianoche** y publicarlas no te bloquea nada: puedes tener varias abiertas a la vez.

**Por la noche.** Después de las entregas, la colonia repone lo consumido o perdido y lo reparte de forma equitativa. Y algunas noches hay una plaga o una buena cosecha de un suministro: es azar fijado desde el arranque, comprobable al final, y se anuncia en el Registro.

## Clasificación y premio

Cada noche el Registro publica cuántos días ha cumplido cada uno (solo quien lleva alguno), con los empates en el mismo puesto y las rachas de dos o más días seguidos.

**Premio: 3.000 sats para una sola persona, por sorteo**, con una papeleta por cada día cumplido. Lo decide un bloque de Bitcoin fijado al arrancar, así que nadie, ni el organizador, sabe antes quién gana. Se sortea en la charla, y no hace falta ir para ganar.

## El grupo

**Registro**: solo escribe el bot (operaciones, sucesos de la noche y clasificación). **Mercado**: ofertas. **Cantina**: lo demás.

Consejo: fija arriba el chat con el bot y el grupo (mantén pulsado el chat y elige Fijar) para tenerlos a mano.

## Transparencia

- Todas las operaciones y los días cumplidos se publican en el Registro **con tu handle de Telegram**. Tu inventario y tus encargos no.
- Al arrancar se publica un hash que fija el reparto, los encargos de todos los días y el azar, y cada noche otro encadenado al anterior: nadie, ni el organizador, puede retocar nada sin que se note. En la charla se revela la clave para comprobarlo.
- Al participar aceptas que tu handle y tus operaciones aparezcan en la charla de [fecha] en BBO, donde se analizará la partida.
# Cedrus Lumina con Elocuente

Hay dos formas de conectarla. Empieza por el modo teclado, que es el más simple. El USB directo da la hora de cada pulso con el reloj de la Lumina.

Lo que sigue se comprobó con una Lumina simulada a partir de la documentación de Cedrus. Falta probarlo con el equipo.

## Modo teclado

1. En el panel de la Lumina pulsa **Set**, avanza con la flecha hasta **Keyboard** y confirma con **Set**. Elige el protocolo **E-Prime**.
2. Conecta el USB. En Elocuente abre **Ajustes → Trigger y botones** y elige **Cedrus Lumina · modo teclado, protocolo E-Prime**.
3. Pulsa **Probar botones y trigger**. Oprime cada botón y comprueba que se enciende en su mano. Si salen cruzadas, marca **Intercambiar mano izquierda y derecha**.

El trigger llega como `^` y los botones como `1` a `5` (izquierda) y `6` a `0` (derecha). Elocuente reconoce la tecla física, así que el idioma del teclado no importa. En el protocolo ASCII ambas manos usan las mismas letras y sólo las separa la mayúscula; úsalo si E-Prime no está disponible. El modo «As RB-820» no manda trigger.

En este modo la ventana de Elocuente tiene que estar activa. Si haces clic en otro programa, la consola lo avisa.

## USB directo

1. En el panel elige **Standard**.
2. En Elocuente elige **Cedrus Lumina · USB directo** y pulsa **Conectar la Lumina por USB**. Aparecen el firmware, el aislamiento óptico y el margen de error de la hora.
3. Cierra SuperLab, Xidon o PsychoPy si estaban abiertos: sólo un programa puede usar el puerto.

Funciona en la app de escritorio, Chrome y Edge. Safari no tiene USB serie. En Windows puede hacer falta el controlador VCP de FTDI.

En una Mac no hay que instalar nada, macOS ya trae el controlador. Si a esa Mac le pusieron D2xxHelper para usar SuperLab 6 o Xidon 2, ese controlador queda apagado y Elocuente no verá la Lumina. [Cedrus explica cómo pasar de uno a otro](https://cedrus.com/support/lumina/tn1657_install_lumina_macos_x.htm).

## Qué cable va a dónde

El trigger no sale del Philips por USB. Sale como pulso eléctrico, entra a la Lumina por su conector de trigger y la Lumina lo pasa a la computadora por USB. Un cable de USB a USB entre la consola del resonador y la computadora no sirve, porque las dos quieren mandar y ninguna contesta. Tampoco conviene: une dos equipos que se alimentan aparte, y uno es equipo médico.

## Firmware

Revísalo antes de probar. Con USB directo Elocuente lo muestra al conectar. La 2.2.9 corrigió una falla que impedía detectar el trigger y la 2.3.0, de febrero de 2025, mejoró la detección ([historial de Cedrus](https://cedrus.com/support/lumina/tn1655_firmware.htm)). Si es anterior a la 2.3.0, actualízala. El programa que lo hace sólo corre en Windows.

## Prueba con el resonador

1. Pregunta al ingeniero de Philips qué ancho y voltaje tiene la salida de trigger y si manda un pulso por dinámica. La Lumina 3G necesita [al menos 7 µs](https://cedrus.com/lumina/specs.htm). El manual de Philips describe un pulso de unos 5 µs, así que puede perder pulsos o no ver ninguno. Si pasa eso, hace falta alargar el pulso entre los dos equipos; lo hace la [caja de trigger](../caja_trigger/LEEME.md).
2. No conectes el cable del trigger sin confirmar voltaje, polaridad y si tu Lumina tiene la entrada con aislamiento óptico. La entrada común saca 5 V por una resistencia de 1 kΩ, así que el resonador tiene que llevarla a tierra. La aislada pide unos 5 mA. Pide a Cedrus el cable para Philips.
3. Sólo entran a la sala los botones y la fibra. El controlador se queda en la consola.
4. Pon un fantoma, abre **Probar botones y trigger** y corre una secuencia BOLD corta, por ejemplo 20 dinámicas con TR de 2 s. Deben llegar 20 triggers cada 2.000 s, sin perdidos ni dobles. Cuenta contra las dinámicas del resonador, porque un primer pulso perdido no se nota en el intervalo.
5. Repite con la tarea completa: **Preparar**, iniciar la secuencia y ver que arranca sola.
6. Si llegan muchos pulsos por TR, el resonador está mandando uno por corte. Pide uno por dinámica en el Philips. Cedrus ofrece un [filtro en Xidon](https://cedrus.com/support/lumina/tn1654_blocking_slice_triggers.htm) que ignora los que llegan antes de cumplirse un TR fijo. Si lo usas y después acortas el TR, se comerá pulsos buenos y Elocuente medirá un TR falso: apágalo o corrígelo en cada cambio.

Anota firmware, modo, ancho del pulso y triggers recibidos contra esperados. Es lo que Cedrus va a pedir si algo falla.

## Si cambia el TR

Con tres triggers seguidos Elocuente mide el TR. Si no es el programado, cuenta con el medido, recalcula las dinámicas y avisa si la secuencia se va a cortar antes que la tarea. Los bloques del paciente no se mueven. Cuando el intervalo es justo la mitad, el doble o una fracción del TR, pregunta antes de cambiar nada, porque también puede ser que se pierdan pulsos o lleguen de más.

## Qué se guarda

`respuestas.tsv` incluye `mano` y `boton`. En las tareas con respuesta correcta, `desempeno.tsv` tiene un renglón por ensayo. `corrida.json` incluye los pulsos perdidos, los dobles y, en `tr_en_vivo`, el TR programado, el medido y el que se usó.

Fuentes: [modo teclado de la Lumina](https://cedrus.com/support/lumina/index.htm) y [protocolo XID](https://cedrus.com/support/xid/commands.htm).

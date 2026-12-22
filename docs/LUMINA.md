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

## Prueba con el resonador

1. Pregunta al ingeniero de Philips qué ancho y voltaje tiene la salida de trigger y si manda un pulso por dinámica. La Lumina 3G necesita al menos 7 µs. El manual de Philips describe un pulso de unos 5 µs, así que puede perder pulsos o no ver ninguno. Si pasa eso, hace falta alargar el pulso entre los dos equipos; lo hace la [caja de trigger](../caja_trigger/LEEME.md).
2. No conectes el cable del trigger sin confirmar voltaje, polaridad y si tu Lumina tiene la entrada con aislamiento óptico.
3. Sólo entran a la sala los botones y la fibra. El controlador se queda en la consola.
4. Pon un fantoma, abre **Probar botones y trigger** y corre una secuencia BOLD corta, por ejemplo 20 dinámicas con TR de 2 s. Deben llegar 20 triggers cada 2.000 s, sin perdidos ni dobles. Cuenta contra las dinámicas del resonador, porque un primer pulso perdido no se nota en el intervalo.
5. Repite con la tarea completa: **Preparar**, iniciar la secuencia y ver que arranca sola.
6. Si llegan muchos pulsos por TR, el resonador está mandando uno por corte.

Anota firmware, modo, ancho del pulso y triggers recibidos contra esperados. Es lo que Cedrus va a pedir si algo falla.

## Qué se guarda

`respuestas.tsv` incluye `mano` y `boton`. En las tareas con respuesta correcta, `desempeno.tsv` tiene un renglón por ensayo. `corrida.json` incluye los pulsos perdidos, los dobles y el TR medido.

Fuentes: [modo teclado de la Lumina](https://cedrus.com/support/lumina/index.htm) y [protocolo XID](https://cedrus.com/support/xid/commands.htm).

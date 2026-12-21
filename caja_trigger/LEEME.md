# Caja de trigger casera para el Philips

Convierte el pulso TTL que manda el Philips en cada dinámica en la tecla **«s»** por USB. La computadora la ve como un teclado normal, así que la app de paradigmas arranca sola con el primer pulso y cuenta los siguientes. No necesita instalar nada en la computadora.

El optoacoplador separa eléctricamente los dos lados: entre el resonador y la computadora no hay ningún cable de cobre, solo luz dentro del chip.

Esquema eléctrico: [esquema.svg](esquema.svg) (también en PNG). Para armarla, el diagrama de cableado muestra cada pin de la Pico visto desde arriba: [cableado.png](cableado.png).

![Cableado de la caja con la Pico](cableado.png)

## Lo que dice Philips (IFU Ingenia Ambition R12.1, pp. 950–951)

- La salida es la **caja FBI**: pulso **TTL de 4 V de unos 5 µs**. La IFU no da conector ni polaridad; en Intera/Achieva los centros reportan coaxial BNC.
- Se programa en la página **din/angio**: «dispositivo ext. sincr.» = **Sí**, y aparecen «inicio en din.» e «intervalo (din.)». Para esta app: **inicio = 1, intervalo = 1** (un pulso por dinámica).
- La propia IFU dice que el pulso «a menudo no puede conectarse directamente a un PC» y que hace falta un convertidor a tecla: es justo esta caja.
- Reportes de otros centros: activar el pulso puede alargar la dinámica ~15 ms (medir el TR real con la prueba de sincronía del copiloto), y las dinámicas de preparación no mandan pulso.

**Ajuste por el pulso corto:** con 5 µs el H11L1 queda justo (tarda 1–4 µs en encender). Cambiar **R1 a 470 Ω** (≈ 6 mA con 4 V) para que encienda más rápido. El firmware ya usa interrupción por flanco, que el RP2040 retiene en hardware, así que no pierde pulsos aunque sean cortos. Si en el osciloscopio el pulso sale de nanosegundos, agregar un estirador con TLC555 monoestable (~1 ms) antes del optoacoplador.

## Antes de comprar nada

1. **Pedir a Philips** que el ingeniero de servicio habilite la salida de trigger TTL y confirme:
   - dónde sale (conector y su ubicación en el gabinete),
   - voltaje, polaridad (pulso positivo o negativo) y ancho del pulso,
   - si sale un pulso por dinámica (lo que queremos) o por corte.
   En la secuencia se activa en la página «Dyn».
2. **Pedir a ingeniería biomédica** que revise la caja antes de conectarla al resonador. Esto no es un equipo certificado.

## Piezas

| Pieza | Cantidad | Para qué |
|---|---|---|
| Raspberry Pi Pico (o Pico 2) | 1 | Cerebro de la caja; se conecta por USB como teclado |
| Optoacoplador **H11L1** (DIP-6) | 1 | Aislamiento; tiene salida con disparador Schmitt, limpia y rápida (con R1 de 470 Ω capta el pulso de 5 µs) |
| Resistencia 470 Ω (R1) | 1 | Limita la corriente al LED del optoacoplador (470 Ω por el pulso de 5 µs del Philips) |
| Diodo 1N4148 (D1) | 1 | Protección si el voltaje llega al revés |
| Resistencia 4.7 kΩ (R2) | 1 | Pull-up de la salida del optoacoplador |
| Capacitor 0.1 µF (C1) | 1 | Desacoplo, lo más cerca posible del H11L1 |
| Resistencia 330 Ω (R3) + LED | 1 + 1 | Indicador que destella con cada pulso |
| Pulsador normalmente abierto | 1 | Botón PRUEBA |
| Conector BNC hembra de panel, **aislado** | 1 | Entrada del pulso; su malla no debe tocar ninguna parte metálica |
| Caja de plástico | 1 | Sin chasis metálico, para que no haya contacto entre lados |
| Base DIP-6, placa perforada, cables | — | Montaje |
| Cable coaxial BNC–BNC | 1 | Del gabinete del Philips a la caja; largo según la distancia |
| Cable USB (micro-USB o USB-C según el Pico) | 1 | De la caja a tu computadora |
| Un segundo Pico (opcional) | 1 | Generador de pulsos para probar en la mesa |

## Conexiones

**Lado del resonador (aislado)**
- BNC vivo → R1 (470 Ω) → H11L1 pin 1 (ánodo del LED)
- BNC malla → H11L1 pin 2 (cátodo del LED)
- D1 entre pin 1 y pin 2 en sentido contrario al LED: ánodo del diodo al pin 2, cátodo (la raya) al pin 1

**Lado de la computadora**
- H11L1 pin 6 (Vcc) → 3V3 del Pico (pin físico 36)
- H11L1 pin 5 (GND) → GND del Pico (pin físico 3; cualquier GND sirve, todos están unidos)
- H11L1 pin 4 (salida) → GP2 (pin físico 4), y R2 de 4.7 kΩ entre GP2 y 3V3
- C1 entre pin 6 y pin 5 del H11L1
- GP3 (pin físico 5): puente a GND solo si Philips confirma pulso **negativo**; si no, suelto
- GP14 (pin físico 19) → pulsador → GND
- GP15 (pin físico 20) → R3 (330 Ω) → LED → GND

La malla del BNC **nunca** se une con el GND del Pico.

## Cargar el firmware (desde tu computadora)

1. Instala Arduino IDE.
2. En Preferencias, en «URLs adicionales de gestor de tarjetas», agrega:
   `https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json`
3. En el gestor de tarjetas instala «Raspberry Pi Pico/RP2040/RP2350» (Earle Philhower).
4. Abre `firmware/caja_trigger/caja_trigger.ino`.
5. Herramientas → Placa: «Raspberry Pi Pico» (o Pico 2). Herramientas → USB Stack: «Pico SDK».
6. Conecta el Pico manteniendo apretado el botón BOOTSEL y dale «Subir».

Al conectarla, el LED destella tres veces. Los dos firmwares compilan con el núcleo Arduino-Pico 6.3.2 y ya corrieron en el simulador (siguiente sección).

## Probar en el simulador, sin piezas

[Wokwi](https://wokwi.com/projects/new/pi-pico) simula la Pico en el navegador, gratis y sin cuenta. La carpeta [`simulacion/`](simulacion/) trae la caja lista para pegar:

1. Abre el enlace. Aparecen dos pestañas: `sketch.ino` y `diagram.json`.
2. Borra el contenido de cada pestaña y pega el archivo del mismo nombre de `simulacion/`.
3. Dale al botón verde de reproducir. Tarda unos segundos en compilar; en el monitor serie, abajo a la derecha, aparece `caja_trigger lista`.
4. Haz clic en el botón amarillo («pulso del Philips»): el LED rojo destella y el monitor escribe `pulso 1`, `tecla s`. El verde es el botón PRUEBA.

El botón amarillo ocupa el lugar del optoacoplador: cuando el H11L1 recibe el pulso, une GP2 con GND, que es lo mismo que apretar el botón. El simulador no emula el teclado USB, así que en `simulacion/sketch.ino` la tecla se escribe en el monitor serie; en todo lo demás es el mismo firmware.

## Probar en la mesa, sin resonador

1. Carga `firmware/generador_prueba/generador_prueba.ino` en el segundo Pico.
2. Une GP2 del generador al vivo del BNC de la caja, y GND del generador a la malla.
3. Conecta la caja a tu computadora y abre la app de paradigmas con el TR en 2 s, inicio «con el primer trigger».
4. Pulsa «Preparar»: el paradigma debe arrancar con el primer pulso. El contador de triggers debe subir uno cada 2 s y el intervalo marcar 2.000 s.
5. El generador manda pulsos de 5 µs, como el Philips. En su Monitor serie puedes cambiar el TR (`tr 2.5`), el ancho del pulso (`ancho 2` para probar con margen), parar (`alto`) y volver a arrancar (`inicio`).
6. El botón PRUEBA de la caja manda una «s» suelta, para revisar la cadena sin generador. No lo uses durante un estudio.

El Monitor serie de la caja (115200) imprime cada pulso con su tiempo en microsegundos.

## Antes del primer paciente

- Corrida en fantoma con la caja conectada al Philips: los triggers recibidos deben coincidir con las dinámicas, con intervalo igual al TR.
- Medir con fotodiodo el retraso entre el pulso y el cambio de imagen en la pantalla del resonador.

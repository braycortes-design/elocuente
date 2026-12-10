// Generador de pulsos de prueba: imita la salida TTL del resonador para probar la caja en la mesa.
// Placa: un SEGUNDO Raspberry Pi Pico (no la caja). Mismo núcleo de Earle Philhower.
//
// Conexiones:
//   GP2 → BNC de la caja (vivo, a través de la resistencia de entrada de la caja)
//   GND → malla del BNC de la caja
// Salida de 3.3 V: con R1 de 470 Ω pasan unos 4.5 mA por el LED del H11L1, de sobra para encenderlo.
//
// Por el puerto serie (115200) se puede cambiar el TR escribiendo, por ejemplo:  tr 2.5
// el ancho del pulso en µs:  ancho 5   (para probar con margen, ancho 2)
// y arrancar/parar con:  inicio  /  alto

const uint8_t PIN_SALIDA = 2;
uint32_t ANCHO_US = 5;           // ancho del pulso: el Philips manda unos 5 µs (IFU Ingenia Ambition R12.1, p. 950)
uint32_t tr_us = 2000000;        // TR por defecto: 2 s
bool activo = true;
uint32_t siguiente = 0, n = 0;

void setup() {
  pinMode(PIN_SALIDA, OUTPUT);
  digitalWrite(PIN_SALIDA, LOW);
  Serial.begin(115200);
  siguiente = micros() + 1000000;
}

void leerComando() {
  static String linea;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      linea.trim();
      if (linea.startsWith("tr ")) { float s = linea.substring(3).toFloat(); if (s >= 0.1) { tr_us = (uint32_t)(s * 1e6); Serial.printf("TR = %.3f s\n", s); } }
      else if (linea.startsWith("ancho ")) { long u = linea.substring(6).toInt(); if (u >= 1 && u <= 100000) { ANCHO_US = u; Serial.printf("ancho = %lu us\n", (unsigned long)u); } }
      else if (linea == "inicio") { activo = true; n = 0; siguiente = micros() + 1000000; Serial.println("generando"); }
      else if (linea == "alto") { activo = false; Serial.println("detenido"); }
      linea = "";
    } else linea += c;
  }
}

void loop() {
  leerComando();
  if (activo && (int32_t)(micros() - siguiente) >= 0) {
    digitalWrite(PIN_SALIDA, HIGH);
    delayMicroseconds(ANCHO_US);
    digitalWrite(PIN_SALIDA, LOW);
    n++;
    Serial.printf("pulso %lu\n", (unsigned long)n);
    siguiente += tr_us;        // sin deriva acumulada
  }
}

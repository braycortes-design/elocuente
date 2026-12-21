// Caja de trigger fMRI: pulso TTL del Philips (aislado con optoacoplador H11L1) → tecla "s" por USB.
// Placa: Raspberry Pi Pico o Pico 2, núcleo "Raspberry Pi Pico/RP2040/RP2350" de Earle Philhower.
// En Arduino IDE: Herramientas → USB Stack: "Pico SDK" (trae teclado + puerto serie a la vez).
//
// Conexiones (ver esquema.svg):
//   GP2  ← salida del H11L1 (pin 4). Pull-up interno + resistencia de 4.7 kΩ a 3V3.
//   GP3  ← puente de polaridad: suelto = pulso positivo (lo normal); a GND = pulso negativo.
//   GP14 ← botón PRUEBA a GND: manda una "s" para revisar la cadena (no usar durante un estudio).
//   GP15 → LED indicador (con resistencia de 330 Ω a GND): destella con cada pulso.
//
// Además del teclado, por el puerto serie (115200) imprime cada pulso con su tiempo en µs,
// para validar la caja con el generador de prueba o con el resonador.

// Versión para el simulador Wokwi: el monitor serie del simulador está en GP0/GP1 (Serial1)
// y el simulador no emula el teclado USB, así que la tecla se escribe en el monitor serie.
#define Serial Serial1

const uint8_t PIN_TRIGGER  = 2;
const uint8_t PIN_POLARIDAD = 3;
const uint8_t PIN_PRUEBA   = 14;
const uint8_t PIN_INDICADOR = 15;

const char     TECLA        = 's';      // la que espera la app ("s" como la SyncBox; cambiar a '5' si se quiere)
const uint32_t BLOQUEO_US   = 50000;    // ignora rebotes/pulsos a menos de 50 ms del anterior
const uint32_t LED_MS       = 60;

volatile uint32_t cola[32];
volatile uint8_t  cabeza = 0, cola_fin = 0;
volatile uint32_t ultimo_us = 0;
volatile uint32_t total_pulsos = 0;

void alPulso() {
  uint32_t t = micros();
  if (total_pulsos && (t - ultimo_us) < BLOQUEO_US) return;
  ultimo_us = t;
  total_pulsos++;
  uint8_t sig = (cabeza + 1) & 31;
  if (sig != cola_fin) { cola[cabeza] = t; cabeza = sig; }
}

void setup() {
  pinMode(PIN_TRIGGER, INPUT_PULLUP);
  pinMode(PIN_POLARIDAD, INPUT_PULLUP);
  pinMode(PIN_PRUEBA, INPUT_PULLUP);
  pinMode(PIN_INDICADOR, OUTPUT);
  pinMode(LED_BUILTIN, OUTPUT);

  // El H11L1 invierte: con el LED interno encendido (pulso positivo) su salida baja → flanco de bajada.
  bool pulso_negativo = digitalRead(PIN_POLARIDAD) == LOW;
  attachInterrupt(digitalPinToInterrupt(PIN_TRIGGER), alPulso, pulso_negativo ? RISING : FALLING);

  // Keyboard.begin();  (sin teclado en el simulador)
  Serial.begin(115200);

  // Saludo: tres destellos al conectar.
  for (int i = 0; i < 3; i++) { digitalWrite(PIN_INDICADOR, HIGH); delay(120); digitalWrite(PIN_INDICADOR, LOW); delay(120); }
  Serial.printf("caja_trigger lista · tecla '%c' · pulso %s\n", TECLA, pulso_negativo ? "negativo" : "positivo");
}

uint32_t led_apagar = 0;
uint32_t prueba_ultimo = 0;
bool prueba_antes = HIGH;
uint32_t enviados = 0;

void destello() {
  digitalWrite(PIN_INDICADOR, HIGH); digitalWrite(LED_BUILTIN, HIGH);
  led_apagar = millis() + LED_MS;
}

void loop() {
  // Pulsos del resonador en cola → teclas.
  while (cola_fin != cabeza) {
    uint32_t t = cola[cola_fin];
    cola_fin = (cola_fin + 1) & 31;
    Serial.printf("tecla %c\n", TECLA);
    enviados++;
    destello();
    Serial.printf("pulso %lu t_us %lu\n", (unsigned long)enviados, (unsigned long)t);
  }

  // Botón de prueba con antirrebote.
  bool p = digitalRead(PIN_PRUEBA);
  if (p == LOW && prueba_antes == HIGH && millis() - prueba_ultimo > 300) {
    prueba_ultimo = millis();
    Serial.printf("tecla %c\n", TECLA);
    destello();
    Serial.println("prueba (boton)");
  }
  prueba_antes = p;

  if (led_apagar && (int32_t)(millis() - led_apagar) >= 0) {
    digitalWrite(PIN_INDICADOR, LOW); digitalWrite(LED_BUILTIN, LOW); led_apagar = 0;
  }
}

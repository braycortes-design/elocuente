// Biblioteca de paradigmas de ejemplo. Son plantillas editables desde la consola.
// Formato:
//   secuencia: lista de bloques {condicion, duracion (s), estimulo} o grupos {repetir: n, bloques: [...]}
//   estimulo.clase: "fijacion" | "texto" | "letra" | "secuencia" | "blanco"
//   Si un campo de texto es una lista, se toma un elemento por repetición (1.ª repetición → 1.er elemento).
//   La condición "reposo" no se escribe en events.tsv (es la línea base).
window.PARADIGMAS_BASE = [
  {
    id: "motor_mano_derecha",
    nombre: "Motor: mano derecha",
    descripcion: "Bloques de 20 s: abrir y cerrar los dedos de la mano derecha contra reposo. 6 ciclos.",
    instrucciones: "Cuando veas MANO DERECHA, abre y cierra los dedos de la mano derecha sin parar.\nCuando veas la cruz, quédate quieto.\nNo muevas la cabeza.",
    secuencia: [
      { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } },
      { repetir: 6, bloques: [
        { condicion: "mano_derecha", duracion: 20, estimulo: { clase: "texto", texto: "MANO DERECHA", sub: "abre y cierra los dedos" } },
        { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } }
      ]}
    ]
  },
  {
    id: "motor_mano_izquierda",
    nombre: "Motor: mano izquierda",
    descripcion: "Bloques de 20 s: abrir y cerrar los dedos de la mano izquierda contra reposo. 6 ciclos.",
    instrucciones: "Cuando veas MANO IZQUIERDA, abre y cierra los dedos de la mano izquierda sin parar.\nCuando veas la cruz, quédate quieto.\nNo muevas la cabeza.",
    secuencia: [
      { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } },
      { repetir: 6, bloques: [
        { condicion: "mano_izquierda", duracion: 20, estimulo: { clase: "texto", texto: "MANO IZQUIERDA", sub: "abre y cierra los dedos" } },
        { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } }
      ]}
    ]
  },
  {
    id: "generacion_palabras",
    nombre: "Lenguaje: generación silenciosa de palabras",
    descripcion: "Bloques de 20 s: pensar palabras que empiecen con la letra, sin hablar, contra reposo. 6 ciclos, una letra por ciclo.",
    instrucciones: "Vas a ver una letra.\nPiensa, sin hablar y sin mover la boca, todas las palabras que puedas que empiecen con esa letra.\nCuando veas la cruz, descansa y no pienses en palabras.",
    secuencia: [
      { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } },
      { repetir: 6, bloques: [
        { condicion: "palabras", duracion: 20, estimulo: { clase: "letra", texto: ["P", "M", "C", "S", "T", "L"], sub: "piensa palabras, sin hablar" } },
        { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } }
      ]}
    ]
  }
];

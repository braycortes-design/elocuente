// Pruebas de presentación fuera del resonador, independientes de la biblioteca clínica.
(() => {
  const cruz = () => ({ condicion: "reposo", duracion: 6, estimulo: { clase: "fijacion" } });
  const mano = lado => ({
    condicion: "mano_" + lado, duracion: 6,
    estimulo: { clase: "texto", texto: "MANO " + lado.toUpperCase(), sub: "abre y cierra los dedos" }
  });
  const palabras = items => ({
    condicion: "verbos", duracion: 6,
    estimulo: { clase: "secuencia", items, cada: 3, sub: "piensa en una acción" }
  });
  window.PARADIGMAS_BASE.unshift({
    id: "ensayo_proyector", ensayo: true, nombre: "Prueba de proyector · 30 s",
    descripcion: "Comprueba que se leen ambas manos y que la cruz queda centrada. Proyecta y pulsa «Iniciar ya» para ensayar sin resonador.",
    instrucciones: "Abre y cierra los dedos de la mano que indique la pantalla.\nCuando veas la cruz, descansa.",
    secuencia: [cruz(), mano("derecha"), cruz(), mano("izquierda"), cruz()]
  }, {
    id: "ensayo_verbos", ensayo: true, nombre: "Verbos en silencio · 30 s",
    descripcion: "Ensayo fuera del resonador. Aparece una palabra cada tres segundos entre los periodos de descanso.",
    instrucciones: "Piensa en una acción para cada palabra.\nPor ejemplo, si ves «lápiz», piensa «escribir».\nHazlo en silencio. Descansa cuando veas la cruz.",
    secuencia: [cruz(), palabras(["pelota", "libro"]), cruz(), palabras(["vaso", "tijeras"]), cruz()]
  });
})();

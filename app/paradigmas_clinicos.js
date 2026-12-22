// Biblioteca clínica prequirúrgica. Se agrega a PARADIGMAS_BASE (consola y copiloto la comparten).
// Cada paradigma lleva "clinico": dominio, para qué región sirve, requisitos del paciente y la
// fuente de la recomendación. Diseño en bloques, como recomienda la ASFNR para uso clínico.
(function () {
  // Tablero de ajedrez invertido para el estímulo visual (8 Hz). Se dibuja aquí para no cargar archivos.
  function tablero(inv) {
    if (typeof document === "undefined") return "";
    const c = document.createElement("canvas"); c.width = 640; c.height = 360;
    const g = c.getContext("2d"), cx = 320, cy = 180;
    g.fillStyle = "#000"; g.fillRect(0, 0, 640, 360);
    // tablero radial (anillos × sectores), el estándar para retinotopía y mapeo visual
    const anillos = 8, sectores = 24, rmax = 340;
    for (let a = 0; a < anillos; a++) for (let s = 0; s < sectores; s++) {
      const r0 = rmax * Math.pow((a) / anillos, 1.6), r1 = rmax * Math.pow((a + 1) / anillos, 1.6);
      const t0 = (s / sectores) * 2 * Math.PI, t1 = ((s + 1) / sectores) * 2 * Math.PI;
      g.beginPath(); g.arc(cx, cy, r1, t0, t1); g.arc(cx, cy, r0, t1, t0, true); g.closePath();
      g.fillStyle = ((a + s + (inv ? 1 : 0)) % 2) ? "#000" : "#fff"; g.fill();
    }
    g.fillStyle = "#d22"; g.beginPath(); g.arc(cx, cy, 5, 0, 2 * Math.PI); g.fill();
    return c.toDataURL("image/png");
  }
  const A = tablero(false), B = tablero(true);
  const parpadeo = (seg, hz) => Array.from({ length: Math.round(seg * hz) }, (_, i) => ({ imagen: i % 2 ? B : A, nombre: i % 2 ? "tablero_b" : "tablero_a" }));

  const ciclo = (n, tarea, reposo = { condicion: "reposo", duracion: 20, estimulo: { clase: "fijacion" } }) =>
    [reposo, { repetir: n, bloques: [tarea, reposo] }];

  const ORACIONES = [
    ["El perro mueve la…", "En invierno hace mucho…", "Para abrir la puerta uso la…", "La leche es de color…"],
    ["Me lavo los dientes con…", "El sol sale por la…", "Para escribir uso un…", "Los peces viven en el…"],
    ["En la noche vemos la…", "Para ver la hora miro el…", "El pan se compra en la…", "Cuando llueve uso un…"],
    ["Me siento en una…", "El tren corre sobre las…", "En la playa hay mucha…", "Para cortar uso unas…"],
    ["La abeja hace la…", "En el cumpleaños hay un…", "El doctor trabaja en el…", "Para dormir me acuesto en la…"],
    ["Las vacas comen…", "El avión vuela por el…", "Para subir uso la…", "En la cocina está la…"]
  ];
  const SIN_SENTIDO = ["#### ## ##### ## ###…", "### ###### ## #####…", "## ##### #### ## ###…", "##### ## ### ######…"];

  const RIMAS = [
    ["CASA · MASA", "SOL · PAN", "GATO · PATO", "MESA · LUNA", "RATÓN · CAJÓN"],
    ["FLOR · PERRO", "CAMA · RAMA", "TREN · BIEN", "VASO · NUBE", "LIMÓN · MELÓN"],
    ["PIE · FUE", "COCHE · LECHE", "MANO · ENANO", "DEDO · LLAVE", "LUZ · CRUZ"],
    ["SILLA · ORILLA", "PELO · MAR", "BOCA · ROCA", "LIBRO · ÁRBOL", "QUESO · BESO"],
    ["CIELO · SUELO", "FUEGO · NIÑO", "BOTA · GOTA", "TAZA · RIO", "CANCIÓN · LIMÓN"],
    ["VACA · FLACA", "PALO · OJO", "MONO · TONO", "PUERTA · HUERTA", "GORRO · SAPO"]
  ];
  const LINEAS = ["/ / \\ · \\ / /", "\\ \\ / · / \\ \\", "/ \\ / · / \\ /", "\\ / \\ · \\ \\ /", "/ / / · \\ \\ \\"];

  // Botón correcto: 1 = riman, 2 = no. COCHE · LECHE sólo comparte la terminación, así que no se califica (0).
  const RIMAS_CLAVE = [[1, 2, 1, 2, 1], [2, 1, 1, 2, 1], [1, 0, 1, 2, 1], [1, 2, 1, 2, 1], [1, 2, 1, 2, 1], [1, 2, 1, 1, 2]];
  const LINEAS_CLAVE = LINEAS.map((l) => { const [a, b] = l.split(" · "); return a === b ? 1 : 2; });

  // ASFNR pediátrico: 10 palabras de 2 s por bloque, 4 bloques.
  const ANTONIMOS = [
    ["ALTO", "FRÍO", "DÍA", "LLENO", "RÁPIDO", "GRANDE", "ARRIBA", "NUEVO", "DURO", "FELIZ"],
    ["CERCA", "SUBIR", "LIMPIO", "ABRIR", "TEMPRANO", "CLARO", "GORDO", "ENTRAR", "MUCHO", "FUERTE"],
    ["DULCE", "LARGO", "BLANCO", "SECO", "RICO", "PRIMERO", "GANAR", "VIVO", "ANCHO", "CALOR"],
    ["SÍ", "DENTRO", "BONITO", "SUAVE", "JOVEN", "LEJOS", "SIEMPRE", "BAJAR", "DESPIERTO", "PESADO"]
  ];
  // ASFNR: 10 s por letra, dos letras por bloque de 20 s, 6 ciclos.
  const LETRAS = [["P", "M"], ["C", "S"], ["T", "L"], ["A", "F"], ["R", "D"], ["B", "N"]];

  const ASFNR_LENG = "ASFNR, recomendaciones para fMRI de lenguaje (Black et al., AJNR 2017)";
  const R = "reposo";

  window.PARADIGMAS_CLINICOS = [
    {
      id: "cl_motor_mano_der", nombre: "Motor · mano derecha (20/20)",
      descripcion: "Abrir y cerrar la mano derecha contra reposo. 6 ciclos de 20 s. Corteza motora primaria y somatosensitiva izquierda.",
      instrucciones: "Cuando veas MANO DERECHA, abre y cierra la mano derecha a ritmo constante, como si apretaras una pelota.\nCuando veas la cruz, quédate quieto.\nNo muevas la cabeza ni el brazo, solo la mano.",
      clinico: { dominio: "motor", regiones: ["motor", "sensitivo"], lado: "der", requiere: ["mano_der"], fuente: "Práctica clínica estándar; 20 s on/off" },
      secuencia: ciclo(6, { condicion: "mano_derecha", duracion: 20, estimulo: { clase: "texto", texto: "MANO DERECHA", sub: "abre y cierra" } })
    },
    {
      id: "cl_motor_mano_izq", nombre: "Motor · mano izquierda (20/20)",
      descripcion: "Abrir y cerrar la mano izquierda contra reposo. 6 ciclos de 20 s. Corteza motora primaria derecha.",
      instrucciones: "Cuando veas MANO IZQUIERDA, abre y cierra la mano izquierda a ritmo constante.\nCuando veas la cruz, quédate quieto.\nNo muevas la cabeza ni el brazo, solo la mano.",
      clinico: { dominio: "motor", regiones: ["motor", "sensitivo"], lado: "izq", requiere: ["mano_izq"], fuente: "Práctica clínica estándar; 20 s on/off" },
      secuencia: ciclo(6, { condicion: "mano_izquierda", duracion: 20, estimulo: { clase: "texto", texto: "MANO IZQUIERDA", sub: "abre y cierra" } })
    },
    {
      id: "cl_motor_pie", nombre: "Motor · pies (20/20)",
      descripcion: "Mover los dedos de los pies o flexionar el tobillo. Lóbulo paracentral y área motora suplementaria (región medial).",
      instrucciones: "Cuando veas PIES, mueve los dedos de los pies hacia arriba y hacia abajo sin parar.\nNo dobles las rodillas ni muevas la cadera.\nCuando veas la cruz, quédate quieto.",
      clinico: { dominio: "motor", regiones: ["motor_medial", "ams"], requiere: ["pies"], fuente: "Práctica clínica estándar" },
      secuencia: ciclo(6, { condicion: "pies", duracion: 20, estimulo: { clase: "texto", texto: "PIES", sub: "mueve los dedos" } })
    },
    {
      id: "cl_motor_labios", nombre: "Motor · labios y lengua (20/20)",
      descripcion: "Fruncir los labios o mover la lengua con la boca cerrada. Porción inferolateral del giro precentral, vecina a Broca.",
      instrucciones: "Cuando veas LABIOS, frunce y relaja los labios, o mueve la lengua dentro de la boca cerrada.\nSin abrir la boca y sin mover la mandíbula.\nCuando veas la cruz, quédate quieto.",
      clinico: { dominio: "motor", regiones: ["motor_lateral", "broca"], requiere: [], fuente: "Práctica clínica estándar" },
      secuencia: ciclo(6, { condicion: "labios", duracion: 20, estimulo: { clase: "texto", texto: "LABIOS", sub: "frunce y relaja" } })
    },
    {
      id: "cl_motor_somatotopia", nombre: "Motor · mano, pie y labios en una corrida",
      descripcion: "Mapa somatotópico en una sola corrida: mano contralateral, pie y labios alternados con reposo. Ahorra tiempo de mesa.",
      instrucciones: "Verás MANO, PIES o LABIOS. Mueve solo esa parte mientras esté la palabra.\nMANO: abre y cierra. PIES: mueve los dedos. LABIOS: frunce y relaja.\nCon la cruz, quieto.",
      clinico: { dominio: "motor", regiones: ["motor", "motor_medial", "motor_lateral", "ams", "sensitivo"], requiere: [], fuente: "Diseño somatotópico de bloques (15 s) habitual en mapeo prequirúrgico" },
      secuencia: [{ condicion: R, duracion: 15, estimulo: { clase: "fijacion" } },
        { repetir: 4, bloques: [
          { condicion: "mano", duracion: 15, estimulo: { clase: "texto", texto: "MANO", sub: "abre y cierra" } }, { condicion: R, duracion: 15, estimulo: { clase: "fijacion" } },
          { condicion: "pies", duracion: 15, estimulo: { clase: "texto", texto: "PIES", sub: "mueve los dedos" } }, { condicion: R, duracion: 15, estimulo: { clase: "fijacion" } },
          { condicion: "labios", duracion: 15, estimulo: { clase: "texto", texto: "LABIOS", sub: "frunce y relaja" } }, { condicion: R, duracion: 15, estimulo: { clase: "fijacion" } }
        ] }]
    },
    {
      id: "cl_motor_pasivo", nombre: "Motor · pasivo (lo mueve el técnico)",
      descripcion: "Para paresia severa, niños o sedación: el técnico flexiona y extiende la mano del paciente siguiendo la consola. Activa corteza sensitivomotora.",
      instrucciones: "No tienes que hacer nada.\nQuédate quieto y relajado; vamos a mover tu mano.",
      clinico: { dominio: "motor", regiones: ["motor", "sensitivo"], requiere: [], pasivo: true, fuente: "Mapeo sensitivomotor pasivo; útil con paresia o sedación" },
      secuencia: ciclo(6, { condicion: "pasivo_mano", duracion: 20, estimulo: { clase: "fijacion", sub: "TÉCNICO: mover la mano" } })
    },
    {
      id: "cl_leng_oraciones", nombre: "Lenguaje · completar oraciones",
      descripcion: "Cuatro oraciones por bloque de 20 s frente a cadenas de símbolos. Incluye un control inicial y 6 ciclos, 4 min 20 s en total. Explora la red frontotemporal del lenguaje.",
      instrucciones: "Vas a leer oraciones a las que les falta la última palabra.\nPiensa la palabra que falta, sin hablar ni mover la boca.\nCuando veas símbolos #### solo míralos, sin pensar en palabras.",
      clinico: { dominio: "lenguaje", regiones: ["broca", "wernicke"], requiere: ["lee"], nivel_asfnr: 1, fuente: ASFNR_LENG },
      secuencia: [{ condicion: "control_simbolos", duracion: 20, estimulo: { clase: "secuencia", items: SIN_SENTIDO, cada: 5 } },
        { repetir: 6, bloques: [
          { condicion: "oraciones", duracion: 20, estimulo: { clase: "secuencia", items: ORACIONES[0], cada: 5, sub: "piensa la palabra que falta" } },
          { condicion: "control_simbolos", duracion: 20, estimulo: { clase: "secuencia", items: SIN_SENTIDO, cada: 5 } }
        ] }],
      _porRep: ORACIONES
    },
    {
      id: "cl_leng_palabras", nombre: "Lenguaje · generación silenciosa de palabras",
      descripcion: "Pensar palabras que empiecen con la letra indicada (10 s por letra) frente a un símbolo. Un control inicial y 6 ciclos duran 4 min 20 s. Complementar con otra tarea de lenguaje.",
      instrucciones: "Vas a ver una letra.\nPiensa todas las palabras que puedas que empiecen con esa letra, sin hablar y sin mover la boca.\nCuando veas el símbolo #, solo míralo y no pienses en palabras.",
      clinico: { dominio: "lenguaje", regiones: ["broca", "frontal"], requiere: [], nivel_asfnr: 1, fuente: ASFNR_LENG },
      secuencia: [{ condicion: "control_simbolo", duracion: 20, estimulo: { clase: "texto", texto: "#" } },
        { repetir: 6, bloques: [
          { condicion: "palabras", duracion: 20, estimulo: { clase: "secuencia", items: LETRAS[0], cada: 10, estilo: "letra", sub: "piensa palabras, sin hablar" } },
          { condicion: "control_simbolo", duracion: 20, estimulo: { clase: "texto", texto: "#" } }
        ] }],
      _porRep: LETRAS
    },
    {
      id: "cl_leng_rimas", nombre: "Lenguaje · decisión de rima",
      descripcion: "Cinco pares de palabras por bloque de 20 s frente a pares de líneas. Un control inicial y 6 ciclos duran 4 min 20 s. La botonera registra respuestas para revisar el desempeño en ambas condiciones.",
      instrucciones: "Verás dos palabras. Si riman, aprieta el botón 1. Si no riman, el botón 2.\nCuando veas líneas, aprieta el 1 si las dos mitades son iguales y el 2 si son distintas.",
      clinico: { dominio: "lenguaje", regiones: ["broca", "parietal_inf"], requiere: ["lee", "botones"], nivel_asfnr: 2, fuente: ASFNR_LENG },
      secuencia: [{ condicion: "control_lineas", duracion: 20, estimulo: { clase: "secuencia", items: LINEAS, correctas: LINEAS_CLAVE, cada: 4 } },
        { repetir: 6, bloques: [
          { condicion: "rimas", duracion: 20, estimulo: { clase: "secuencia", items: RIMAS[0], cada: 4, sub: "1 = riman · 2 = no" } },
          { condicion: "control_lineas", duracion: 20, estimulo: { clase: "secuencia", items: LINEAS, correctas: LINEAS_CLAVE, cada: 4 } }
        ] }],
      _porRep: RIMAS, _claves: RIMAS_CLAVE
    },
    {
      id: "cl_leng_antonimos", nombre: "Lenguaje · generar antónimos (pediátrico)",
      descripcion: "Pensar el contrario de cada palabra. Diez palabras de 2 s por bloque. El reposo inicial y los 4 ciclos duran 3 min. Adaptación de la tarea pediátrica de la ASFNR.",
      instrucciones: "Verás una palabra. Piensa su contrario, sin hablar.\nPor ejemplo: ALTO → bajo.\nCon la cruz, descansa.",
      clinico: { dominio: "lenguaje", regiones: ["broca", "wernicke"], requiere: ["lee"], nivel_asfnr: 2, fuente: ASFNR_LENG },
      secuencia: ciclo(4, { condicion: "antonimos", duracion: 20, estimulo: { clase: "secuencia", items: ANTONIMOS[0], cada: 2, sub: "piensa el contrario" } }),
      _porRep: ANTONIMOS
    },
    {
      id: "cl_visual_tablero", nombre: "Visual · tablero a 8 inversiones por segundo",
      descripcion: "Tablero radial con cambios de contraste cada 125 ms frente a fijación. Verificar tolerancia y riesgo de fotosensibilidad con el equipo médico antes de usarlo.",
      instrucciones: "Mira siempre el punto rojo del centro.\nVas a ver un tablero que parpadea; no lo sigas con los ojos.",
      clinico: { dominio: "visual", regiones: ["occipital"], requiere: ["vision"], fuente: "Estimulación visual de campo completo estándar" },
      secuencia: ciclo(6, { condicion: "tablero", duracion: 20, estimulo: { clase: "secuencia", items: parpadeo(20, 8), cada: 0.125 } },
        { condicion: R, duracion: 20, estimulo: { clase: "fijacion" } })
    },
    {
      id: "cl_reposo", nombre: "Reposo (resting-state) · 6 min",
      descripcion: "Seis minutos con los ojos abiertos mirando la cruz, antes de las tareas y del contraste. Elocuente estima redes motora y de lenguaje por conectividad con semillas. Uso complementario.",
      instrucciones: "Mira la cruz y quédate quieto.\nNo tienes que hacer nada; deja que tu mente divague, pero no te duermas.",
      clinico: { dominio: "reposo", regiones: [], requiere: [], pasivo: true, fuente: "rs-fMRI como respaldo del mapeo prequirúrgico" },
      secuencia: [{ condicion: R, duracion: 360, estimulo: { clase: "fijacion" } }]
    }
  ];

  // Los paradigmas con material distinto por ciclo: una lista por repetición.
  for (const p of window.PARADIGMAS_CLINICOS) {
    if (!p._porRep) continue;
    const g = p.secuencia.find((b) => b.repetir);
    const tarea = g.bloques.find((b) => b.condicion !== R && !b.condicion.startsWith("control"));
    // La secuencia no admite listas anidadas por repetición, así que se despliega el grupo.
    const reps = [];
    for (let r = 0; r < g.repetir; r++) {
      reps.push({ ...tarea, estimulo: { ...tarea.estimulo, items: p._porRep[r % p._porRep.length], ...(p._claves ? { correctas: p._claves[r % p._claves.length] } : {}) } });
      reps.push(...g.bloques.filter((b) => b !== tarea));
    }
    p.secuencia = [p.secuencia[0], ...reps];
    delete p._porRep; delete p._claves;
  }

  window.PARADIGMAS_BASE = (window.PARADIGMAS_BASE || []).concat(window.PARADIGMAS_CLINICOS);
})();

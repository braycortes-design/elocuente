// Reglas del copiloto: del caso clínico al protocolo completo (fMRI, DTI, perfusión), con parámetros
// de partida para los dos equipos Philips y el plan de procesamiento. Todo por reglas explícitas y
// citables: nada de IA aquí, para que cada recomendación tenga su porqué.
window.Copiloto = (function () {
  const EQUIPOS = {
    ambition15: {
      nombre: "Ingenia Ambition X 1.5T", campo: "1.5", tr: 2.5,
      bold: { sec: "FE-EPI (T2*)", tr: "2500 ms", te: "45 ms", fa: "90°", voxel: "3 × 3 × 4 mm", cortes: "28–30, sin gap", acel: "SENSE 2", extra: "EPIC Brain si está disponible (corrige distorsión)" },
      dti: { sec: "DwiSE single-shot EPI", voxel: "2.5 mm isotrópico", b: "b = 1000 s/mm², 32 direcciones + 1–3 b0", tiempo: "≈ 7 min", extra: "Repetir un b0 con fat shift invertido (A↔P) para corregir distorsión" },
      dsc: { te: "40–50 ms", tr: "1000–1500 ms", fa: "60° con precarga (o 30° sin precarga)", din: "≥ 120 dinámicas, ≥ 30 basales", extra: "Solo por indicación médica y según el protocolo de contraste del centro" },
      asl: { sec: "3D pCASL (GRASE) con supresión de fondo", lab: "1800 ms", pld: "2000 ms adulto · 1500 ms niño", extra: "Adquirir M0 para cuantificar" }
    },
    ingenia3: {
      nombre: "Ingenia 3T", campo: "3", tr: 3,
      // Leído en la consola el 21-dic-2026. La ficha guardada trae 60 dinámicas y la sincronía externa apagada.
      bold: { sec: "FE_EPI_32chSHC (el del hospital)", tr: "3000 ms", te: "30 ms", fa: "90°", voxel: "2 × 2 × 3 mm, matriz 112 × 116", cortes: "45, sin gap, orden FH (ascendente)", acel: "SENSE 3 · bobina dS Head 32ch", extra: "La ficha trae 60 dinámicas y «synch. ext. device» en no: cambie ambas antes de correr. Deje 2 dummies. La potencia estimada usa un tSNR de 125 medido con vóxel de 3.5 mm; con este vóxel, más pequeño, puede ser menor. Falta medirlo." },
      dti: { sec: "DwiSE single-shot EPI", voxel: "2 mm isotrópico", b: "Multicapa: b = 1000 (32 dir) + b = 2000 (60 dir) + b0, para deconvolución esférica", tiempo: "≈ 10–12 min (≈ 6 min con MultiBand)", extra: "b0 con fat shift invertido (A↔P) para corregir distorsión" },
      dsc: { te: "25–35 ms", tr: "1000–1500 ms", fa: "60° con precarga (o 30° sin precarga)", din: "≥ 120 dinámicas, ≥ 30 basales", extra: "Solo por indicación médica y según el protocolo de contraste del centro" },
      asl: { sec: "3D pCASL (GRASE) con supresión de fondo", lab: "1800 ms", pld: "2000 ms adulto · 1500 ms niño", extra: "Adquirir M0 para cuantificar" }
    }
  };

  const REGIONES = {
    motor: "Giro precentral (mano)", motor_medial: "Paracentral (pie)", motor_lateral: "Precentral inferior (cara)",
    ams: "Área motora suplementaria", sensitivo: "Giro poscentral", broca: "Frontal inferior (Broca)",
    frontal: "Frontal dorsolateral / premotor", wernicke: "Temporal superior posterior (Wernicke)",
    parietal_inf: "Parietal inferior (supramarginal / angular)", insula: "Ínsula",
    temporal_mesial: "Temporal mesial (hipocampo)", temporal_lat: "Temporal lateral / anterior", occipital: "Occipital / vía visual"
  };
  const REG_LENGUAJE = ["broca", "frontal", "wernicke", "parietal_inf", "insula", "temporal_lat", "motor_lateral"];
  const REG_MOTOR = ["motor", "motor_medial", "motor_lateral", "ams", "sensitivo"];

  // Haz de sustancia blanca → regiones donde importa (para el plan de tractografía).
  const HACES = [
    { id: "CST", nombre: "Corticoespinal", regiones: ["motor", "motor_medial", "motor_lateral", "ams", "sensitivo", "insula"] },
    { id: "AF", nombre: "Fascículo arqueado", regiones: ["broca", "wernicke", "parietal_inf", "insula", "frontal", "motor_lateral"], lenguaje: true },
    { id: "SLF", nombre: "Fascículo longitudinal superior (II–III)", regiones: ["frontal", "parietal_inf", "motor_lateral"] },
    { id: "FAT", nombre: "Tracto frontal oblicuo (aslant)", regiones: ["ams", "broca", "frontal"], lenguaje: true },
    { id: "IFOF", nombre: "Fronto-occipital inferior", regiones: ["insula", "temporal_lat", "occipital", "frontal"] },
    { id: "UF", nombre: "Fascículo uncinado", regiones: ["insula", "temporal_lat", "temporal_mesial"] },
    { id: "OR", nombre: "Radiación óptica (asa de Meyer)", regiones: ["occipital", "temporal_lat", "temporal_mesial"] },
    { id: "CG", nombre: "Cíngulo", regiones: ["ams", "temporal_mesial"] }
  ];

  const porId = (id) => (window.PARADIGMAS_BASE || []).find((p) => p.id === id);
  const duracion = (p) => PF.total(PF.expandir(p));

  /** caso: {equipo, indicacion, hemisferio, regiones[], mano, edad, colabora, paresia, lee, afasia, contraste, renal, minutos} */
  function planear(caso) {
    const eq = EQUIPOS[caso.equipo] || EQUIPOS.ingenia3;
    const reg = new Set(caso.regiones || []);
    const avisos = [], fmri = [];
    const lado = caso.hemisferio; // izq | der | medial
    const zurdo = caso.mano === "zurdo" || caso.mano === "ambidiestro";
    const ninio = Number(caso.edad) > 0 && Number(caso.edad) < 8;
    const pasivo = caso.colabora === "no";
    const limitado = caso.colabora === "limitada" || caso.afasia === "moderada" || caso.afasia === "severa";
    const lee = caso.lee !== "no" && !ninio;

    const agregar = (id, motivo, prioridad, extra = {}) => {
      const p = porId(id); if (!p || fmri.some((f) => f.id === id)) return;
      fmri.push({ id, par: p, motivo, prioridad, duracion: duracion(p), ...extra });
    };

    // ---- Motor
    const motorReg = REG_MOTOR.filter((r) => reg.has(r));
    if (motorReg.length) {
      const manoContra = lado === "der" ? "cl_motor_mano_izq" : "cl_motor_mano_der";
      if (pasivo || caso.paresia === "severa") {
        agregar("cl_motor_pasivo", caso.paresia === "severa" ? "Paresia severa: el movimiento activo sería pobre o con movimiento en espejo. Mapeo sensitivomotor pasivo." : "Paciente sin colaboración: mapeo sensitivomotor pasivo.", 1);
      } else {
        const medial = reg.has("motor_medial") || reg.has("ams"), lateral = reg.has("motor_lateral");
        if ((medial && lateral) || (medial && reg.has("motor")) || (lateral && reg.has("motor"))) {
          agregar("cl_motor_somatotopia", "La lesión abarca más de un segmento del homúnculo: mano, pie y cara en una sola corrida.", 1);
        } else {
          if (reg.has("motor") || reg.has("sensitivo")) {
            if (lado === "medial") avisos.push({ nivel: "alto", txt: "En línea media o con afectación bilateral, revisa qué mano evaluar. El Copiloto no ha elegido una tarea de mano unilateral." });
            else agregar(manoContra, `La tarea explora el movimiento de la mano contralateral al hemisferio ${lado === "der" ? "derecho" : "izquierdo"} seleccionado. Comprueba la localización en las imágenes individuales.`, 1);
          }
          if (medial) agregar("cl_motor_pie", "Lesión medial (paracentral / AMS): representación del pie.", 1);
          if (lateral) agregar("cl_motor_labios", "Lesión precentral inferior: representación de labios y lengua, vecina a Broca.", 1);
        }
        if (caso.paresia === "leve") avisos.push({ nivel: "medio", txt: "Paresia leve: entrenar el movimiento fuera del resonador y vigilar movimientos en espejo. Si no logra el ritmo, pasar al motor pasivo." });
      }
    }

    // ---- Lenguaje: dominancia y número de tareas
    const lenguajeReg = REG_LENGUAJE.filter((r) => reg.has(r));
    let necesitaLenguaje = false, motivoLeng = "";
    if (lenguajeReg.length && (lado === "izq" || lado === "medial")) { necesitaLenguaje = true; motivoLeng = lado === "medial" ? "Lesión de línea media o bilateral con posible afectación del lenguaje." : "Lesión en áreas del lenguaje del hemisferio izquierdo."; }
    else if (lenguajeReg.length && lado === "der" && zurdo) { necesitaLenguaje = true; motivoLeng = "Zurdo o ambidiestro con lesión derecha en áreas del lenguaje: la dominancia atípica es frecuente."; }
    else if (lenguajeReg.length && lado === "der") { necesitaLenguaje = true; motivoLeng = "Lesión derecha en región homóloga del lenguaje. Evite inferir dominancia a partir de la mano preferida o de una sola tarea."; }
    if (caso.indicacion === "epilepsia" && (reg.has("temporal_mesial") || reg.has("temporal_lat"))) { necesitaLenguaje = true; motivoLeng = "Epilepsia temporal: lateralizar lenguaje antes de la cirugía."; }

    if (necesitaLenguaje) {
      const derechaTipica = lado === "der" && !zurdo && caso.indicacion !== "epilepsia";
      if (pasivo) {
        avisos.push({ nivel: "alto", txt: "Lenguaje sin colaboración: use una escucha pasiva de cuento (requiere grabar el audio en el editor) y el reposo como respaldo. La lateralización será menos confiable." });
      } else if (!lee) {
        agregar("cl_leng_palabras", motivoLeng + " No lee: generación de palabras con la letra dicha por el técnico o con letras muy conocidas.", 1, { adaptacion: "Si no reconoce letras, cambie la letra por una categoría (animales, frutas) en el editor." });
        avisos.push({ nivel: "medio", txt: "No lee o es niño pequeño: agregue una escucha pasiva de cuento (audio propio) como segunda tarea de lenguaje." });
      } else {
        agregar("cl_leng_palabras", motivoLeng + " La generación de palabras explora la fluencia y contribuye al análisis de lateralidad.", 1);
        agregar("cl_leng_oraciones", "Completar oraciones complementa la fluencia con procesamiento a nivel de oración (ASFNR y OHBM).", derechaTipica ? 2 : 1);
        if (!derechaTipica) {
          if (!limitado && (reg.has("parietal_inf") || reg.has("broca") || caso.indicacion === "epilepsia")) agregar("cl_leng_rimas", "La decisión de rima explora fonología. Pruebe la botonera y revise aciertos y omisiones en ambas condiciones.", 2);
          else if (!limitado) agregar("cl_leng_antonimos", "Tercera tarea opcional (semántica) si sobra tiempo.", 3);
        }
      }
      if (caso.afasia === "severa") avisos.push({ nivel: "alto", txt: "Afasia severa: los mapas de lenguaje pueden no mostrar activación aunque el área sea funcional. Interprete la ausencia de señal con cautela." });
    }

    // ---- Visual
    if (reg.has("occipital") || (reg.has("temporal_lat") && !pasivo)) {
      if (caso.vision !== "no") agregar("cl_visual_tablero", reg.has("occipital") ? "Lesión occipital: corteza visual primaria." : "Lesión temporal: referencia de corteza visual para la radiación óptica.", reg.has("occipital") ? 1 : 3);
    }

    // ---- Memoria
    if (reg.has("temporal_mesial")) avisos.push({ nivel: "medio", txt: "Temporal mesial: la fMRI de memoria (codificación de escenas) necesita imágenes propias; no está en la biblioteca todavía. La lateralización de lenguaje sí está incluida." });

    // ---- Reposo de respaldo
    if (pasivo || limitado || caso.indicacion === "tumor") agregar("cl_reposo", "Adquirir antes de las tareas y del contraste. La conectividad por semillas aporta información complementaria. Documente vigilia, fijación y sedación.", pasivo ? 1 : 3);

    // ---- Presupuesto de tiempo
    fmri.sort((a, b) => a.prioridad - b.prioridad);
    const budget = (Number(caso.minutos) || 30) * 60;
    let usado = 0;
    for (const f of fmri) {
      f.preparacion = 60; // instrucciones por intercomunicador y preparar la dinámica
      if (usado + f.duracion + f.preparacion > budget && f.prioridad > 1) { f.omitida = true; continue; }
      usado += f.duracion + f.preparacion;
    }
    if (fmri.some((f) => f.omitida)) avisos.push({ nivel: "bajo", txt: `Con ${caso.minutos} min de fMRI no caben todas: las opcionales quedaron marcadas como omitidas.` });

    if (usado > budget) avisos.push({ nivel: "alto", txt: "Las corridas prioritarias exceden el tiempo disponible. Revise su orden y duración con el equipo." });
    if (fmri.some((f) => !f.omitida && f.id === "cl_reposo") && (eq.tr > 2 || Number(eq.campo) < 3)) {
      avisos.push({ nivel: "medio", txt: "Para reposo, el consenso ASFNR/ASPNR/ASNR de 2024 recomienda ≥ 3 T y TR ≤ 2 s. Este perfil se aparta de la recomendación. Si cambia el TR, recalcule las dinámicas en la consola." });
    }
    if (caso.vision === "no" && fmri.some((f) => !f.omitida)) avisos.push({ nivel: "alto", txt: "Compruebe si se ve la fijación. Adapte y ensaye las señales visuales por otra modalidad antes de adquirir las tareas." });

    // Kumar et al. 2024, tabla 1. La prioridad determina qué cabe, el orden de adquisición se fija después.
    const ordenDom = { reposo: 0, motor: 1, lenguaje: 2, visual: 3, memoria: 4 };
    fmri.sort((a, b) => (ordenDom[a.par.clinico.dominio] - ordenDom[b.par.clinico.dominio]) || (a.prioridad - b.prioridad));

    // ---- DTI
    const haces = HACES.filter((h) => h.regiones.some((r) => reg.has(r)) && (!h.lenguaje || necesitaLenguaje || lado !== "der"));
    if (!haces.find((h) => h.id === "CST") && (caso.indicacion === "tumor" || caso.indicacion === "mav")) haces.unshift(HACES[0]);
    // p3_tractos.py reconstruye estos dos haces bilaterales aunque se indiquen otros de interés.
    const disponibles = HACES.filter((h) => ["CST", "AF"].includes(h.id));
    const externos = haces.filter((h) => !disponibles.includes(h));
    const dti = haces.length || caso.indicacion !== "epilepsia" ? {
      parametros: eq.dti, haces: disponibles, externos,
      metodo: "CSD de una capa y un tejido con tractografía probabilística guiada por el atlas JHU.",
      motivo: "Elocuente intenta reconstruir ambos haces de cada lado. La falta de fibras en el mapa no demuestra ausencia del haz."
    } : null;
    if (externos.length) avisos.push({ nivel: "medio", txt: "Se requiere evaluación fuera de Elocuente para " + externos.map((h) => h.nombre).join(", ") + "." });

    // ---- Perfusión
    let perfusion = null;
    const sinContraste = caso.contraste === "no" || caso.renal === "si" || ninio;
    if (caso.indicacion === "tumor") {
      perfusion = sinContraste
        ? { tipo: "ASL", parametros: eq.asl, motivo: "Tumor sin gadolinio posible: pCASL estima flujo (CBF) sin contraste." }
        : { tipo: "DSC", parametros: eq.dsc, motivo: "Tumor: rCBV con corrección de fuga (Boxerman–Schmainda–Weisskoff) para grado y blanco de biopsia; protocolo del consenso de 2020.", extra_asl: eq.asl };
    } else if (caso.indicacion === "epilepsia") {
      perfusion = { tipo: "ASL", parametros: eq.asl, motivo: "Epilepsia: la hipoperfusión interictal en ASL ayuda a lateralizar el foco, sin contraste." };
    } else if (caso.indicacion === "mav") {
      perfusion = { tipo: "ASL", parametros: eq.asl, motivo: "MAV: la señal venosa en ASL marca cortocircuito y el robo vascular perinidal." };
    }

    if (perfusion) avisos.push({ nivel: "bajo", txt: "La adquisición de perfusión es una propuesta para revisión médica. Su análisis se realiza fuera de Elocuente." });

    // ---- Orden de la sesión completa
    const sesion = [
      { paso: "Localizador y 3D T1 (sin contraste) para registro y neuronavegación", min: 6 },
      ...fmri.filter((f) => !f.omitida).map((f) => ({ paso: `fMRI · ${f.par.nombre}`, min: +(f.duracion / 60 + 1).toFixed(1), fmri: f.id })),
      ...(dti ? [{ paso: "DTI / difusión multidireccional", min: eq.campo === "3" ? 11 : 7 }] : []),
      ...(perfusion && perfusion.tipo === "ASL" ? [{ paso: "ASL (pCASL)", min: 5 }] : []),
      ...(perfusion && perfusion.tipo === "DSC" ? [{ paso: "Precarga de gadolinio + DSC", min: 3 }, { paso: "3D T1 con contraste (neuronavegación)", min: 6 }] : []),
      ...(!sinContraste && perfusion?.tipo !== "DSC" && caso.indicacion !== "epilepsia" ? [{ paso: "3D T1 con contraste si está indicado", min: 6 }] : [])
    ];
    const totalMin = sesion.reduce((a, s) => a + s.min, 0);

    // ---- Plan de procesamiento (manifiesto para el servidor de análisis)
    const procesamiento = {
      version: 1, equipo: eq.nombre, campo_T: Number(eq.campo),
      fmri: fmri.filter((f) => !f.omitida).map((f) => ({
        paradigma: f.id, tarea_bids: f.id.replace(/[^A-Za-z0-9]/g, ""), dominio: f.par.clinico.dominio,
        contrastes: [...new Set(PF.expandir(f.par).map((b) => b.condicion).filter((c) => c !== "reposo" && !c.startsWith("control")))]
          .map((c) => { const ctl = PF.expandir(f.par).find((b) => b.condicion.startsWith("control")); return ctl ? `${c}-${ctl.condicion}` : c; }),
        indice_lateralidad: f.par.clinico.dominio === "lenguaje" ? ["frontal_inferior", "temporal_posterior"] : null,
        distancia_a_lesion: f.par.clinico.dominio === "motor" || f.par.clinico.dominio === "lenguaje"
      })),
      dti: dti ? { haces: dti.haces.map((h) => h.id), haces_externos: externos.map((h) => h.id), metodo: "ssst_csd", semillas_fmri: false, atlas: "JHU" } : null,
      perfusion: perfusion ? { tipo: perfusion.tipo, procesamiento_externo: true } : null,
      salidas: ["DICOM Secondary Capture de demostración", "DICOM MR con superposición de demostración", "reporte HTML en español"]
    };

    return { equipo: eq, fmri, dti, perfusion, sesion, totalMin, avisos, procesamiento };
  }

  // Lo que se programa en la página din/angio del Philips para que la app reciba un pulso por dinámica.
  function sincroniaPhilips(dinamicas) {
    return [
      ["Dinámicas", String(dinamicas)],
      ["dispositivo ext. sincr.", "Sí"],
      ["inicio en din.", "1"],
      ["intervalo (din.)", "1"]
    ];
  }

  return { EQUIPOS, REGIONES, HACES, planear, sincroniaPhilips };
})();

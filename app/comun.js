// Funciones compartidas entre la consola y la pantalla del paciente.
window.PF = (function () {
  const CLASES = ["fijacion", "texto", "letra", "secuencia", "imagen", "audio", "blanco"];
  const NOMBRE_CLASE = {
    fijacion: "Cruz de fijación", texto: "Texto", letra: "Letra grande", secuencia: "Lista que cambia",
    imagen: "Imagen", audio: "Audio", blanco: "Pantalla en negro"
  };
  // Campos que, si son lista, cambian con cada repetición del grupo.
  const POR_REPETICION = ["texto", "sub", "src", "nombre", "correcta"];

  // Convierte la plantilla (con grupos "repetir") en la lista plana de bloques con su inicio.
  function expandir(par) {
    const out = [];
    const tomar = (v, i) => (Array.isArray(v) ? v[i % v.length] : v);
    function resolver(est, i) {
      if (!est) return { clase: "fijacion" };
      const o = {};
      for (const k in est) o[k] = POR_REPETICION.includes(k) ? tomar(est[k], i) : est[k];
      return o;
    }
    function rec(lista, i) {
      for (const b of lista || []) {
        if (b.repetir) {
          for (let r = 0; r < b.repetir; r++) rec(b.bloques, r);
        } else {
          out.push({ condicion: String(b.condicion || "sin_nombre"), duracion: Number(b.duracion), estimulo: resolver(b.estimulo, i) });
        }
      }
    }
    rec(par.secuencia, 0);
    let t = 0;
    for (const b of out) { b.inicio = t; t += b.duracion; }
    return out;
  }

  function validar(par) {
    const errores = [];
    if (!par || typeof par !== "object") return ["No es un objeto JSON."];
    if (!par.nombre) errores.push("Falta el nombre.");
    if (!Array.isArray(par.secuencia) || !par.secuencia.length) errores.push("La secuencia necesita al menos un bloque.");
    (par.secuencia || []).forEach((g, i) => {
      if (g.repetir !== undefined && !(g.repetir >= 1)) errores.push(`Grupo ${i + 1}: las repeticiones deben ser 1 o más.`);
      if (g.repetir !== undefined && !(g.bloques || []).length) errores.push(`Grupo ${i + 1}: no tiene bloques.`);
    });
    let bloques = [];
    try { bloques = expandir(par); } catch (e) { errores.push("No se pudo leer la secuencia: " + e.message); }
    bloques.forEach((b, i) => {
      const n = `Bloque ${i + 1} (${b.condicion})`;
      if (!(b.duracion > 0)) errores.push(`${n}: la duración debe ser mayor que 0.`);
      if (!b.condicion.trim()) errores.push(`${n}: falta la condición.`);
      const e = b.estimulo, c = e.clase;
      if (!CLASES.includes(c)) errores.push(`${n}: tipo de estímulo «${c}» no reconocido.`);
      if (c === "secuencia" && !(Array.isArray(e.items) && e.items.length && e.cada > 0)) errores.push(`${n}: la lista necesita elementos y cada cuántos segundos cambia.`);
      if ((c === "imagen" || c === "audio") && !e.src) errores.push(`${n}: falta el archivo de ${c === "imagen" ? "imagen" : "audio"}.`);
    });
    return [...new Set(errores)];
  }

  function total(bloques) {
    return bloques.length ? bloques[bloques.length - 1].inicio + bloques[bloques.length - 1].duracion : 0;
  }

  function mmss(s) {
    s = Math.max(0, s);
    const m = Math.floor(s / 60), r = Math.floor(s % 60);
    return m + ":" + String(r).padStart(2, "0");
  }

  const esImagen = (it) => it && typeof it === "object" && it.imagen;
  const nombreItem = (it) => (esImagen(it) ? (it.nombre || "imagen") : String(it));

  // Lo que se muestra al paciente en el segundo tb dentro del bloque.
  // tipo: fijacion | letra | texto | imagen | blanco. «etiqueta» es lo que va a la bitácora.
  // «correcta» es el botón esperado (1, 2…), 0 si se espera respuesta pero no se califica, o undefined.
  function contenido(est, tb) {
    const c = loQueSeVe(est, tb);
    const v = est.clase === "secuencia" ? est.correctas && est.correctas[c.item] : est.correcta;
    if (v != null && v !== "") c.correcta = Number(v) || 0;
    return c;
  }
  function loQueSeVe(est, tb) {
    switch (est.clase) {
      case "fijacion": return { grande: "+", sub: est.sub || "", tipo: "fijacion", etiqueta: "+" };
      case "letra": return { grande: est.texto || "", sub: est.sub || "", tipo: "letra", etiqueta: est.texto || "" };
      case "texto": return { grande: est.texto || "", sub: est.sub || "", tipo: "texto", etiqueta: est.texto || "" };
      case "imagen": return { src: est.src, sub: est.sub || "", tipo: "imagen", etiqueta: est.nombre || "imagen" };
      case "audio": return {
        grande: est.texto || "+", sub: est.sub || "", tipo: est.texto ? "texto" : "fijacion",
        audio: est.src, etiqueta: "audio:" + (est.nombre || "audio")
      };
      case "secuencia": {
        const k = Math.max(0, Math.min(est.items.length - 1, Math.floor(Math.max(0, tb) / est.cada + 1e-9)));
        const it = est.items[k];
        return esImagen(it)
          ? { src: it.imagen, sub: est.sub || "", tipo: "imagen", item: k, etiqueta: nombreItem(it) }
          : { grande: String(it), sub: est.sub || "", tipo: est.estilo === "letra" ? "letra" : "texto", item: k, etiqueta: String(it) };
      }
      default: return { grande: "", sub: "", tipo: "blanco", etiqueta: "" };
    }
  }

  // Descripción corta para tablas.
  function resumen(est) {
    switch (est.clase) {
      case "fijacion": return "+" + (est.sub ? ` — ${est.sub}` : "");
      case "letra": case "texto": return (est.texto || "") + (est.sub ? ` — ${est.sub}` : "");
      case "imagen": return "Imagen: " + (est.nombre || "sin nombre");
      case "audio": return "Audio: " + (est.nombre || "sin nombre");
      case "secuencia": return `${est.items.length} elementos cada ${est.cada} s: ` + est.items.slice(0, 6).map(nombreItem).join(" · ") + (est.items.length > 6 ? " …" : "");
      default: return "Pantalla en negro";
    }
  }

  // Todos los archivos (imágenes y audios) que usa un paradigma, para precargarlos.
  function medios(par) {
    const img = new Set(), aud = new Set();
    const ver = (est) => {
      if (!est) return;
      const lista = (v) => (Array.isArray(v) ? v : [v]);
      if (est.clase === "imagen") lista(est.src).forEach((s) => s && img.add(s));
      if (est.clase === "audio") lista(est.src).forEach((s) => s && aud.add(s));
      if (est.clase === "secuencia") (est.items || []).forEach((it) => esImagen(it) && img.add(it.imagen));
    };
    const rec = (l) => (l || []).forEach((b) => (b.repetir ? rec(b.bloques) : ver(b.estimulo)));
    rec(par.secuencia);
    return { imagenes: [...img], audios: [...aud] };
  }

  // La primera condición lleva el color del dominio (el mismo de la lista de tareas); las demás usan colores que no son de otro dominio
  // y sólo con cinco condiciones o más se recurre a los de los otros.
  const COLOR = { motor: ["--d-motor", "#2a6fd6"], lenguaje: ["--d-lenguaje", "#7d4bc9"], visual: ["--d-visual", "#b36a00"] };
  const OTROS = [["--d-5", "#b83a6e"], ["--d-6", "#4f7d1e"], ["--d-4", "#0a7a74"]];
  function colorCondicion(c, lista, dom = "motor") {
    // Los grises de la línea base siguen el tema (oscuro/claro) si la página lo define.
    const css = (n, d) => (typeof window !== "undefined" && window.Tema ? window.Tema.css(n, d) : d);
    if (c === "reposo") return css("--c-reposo", "#c9c4bb");
    if (c.startsWith("control")) return css("--c-control", "#a39d90"); // línea base activa: gris, distinta del reposo
    const i = lista.filter((x) => x !== "reposo" && !x.startsWith("control")).indexOf(c);
    const propio = Object.hasOwn(COLOR, dom) ? dom : "motor";
    const rueda = [COLOR[propio], ...OTROS, ...Object.keys(COLOR).filter((d) => d !== propio).map((d) => COLOR[d])];
    return css(...rueda[Math.max(0, i) % rueda.length]);
  }

  // ---------- equipos de respuesta ----------
  // La Lumina en modo teclado se reconoce por la tecla física (code), no por el carácter:
  // así «^» llega bien aunque la computadora tenga el teclado en español.
  const EQUIPOS = {
    teclado: "Teclado o caja de trigger propia",
    lumina: "Cedrus Lumina · modo teclado, protocolo E-Prime",
    lumina_ascii: "Cedrus Lumina · modo teclado, protocolo ASCII",
    lumina_usb: "Cedrus Lumina · USB directo (modo Standard)"
  };
  const ladoDe = (izq, aj) => ((aj.cambiar_manos ? !izq : izq) ? "izquierda" : "derecha");
  const boton = (izq, n, aj) => ({ tipo: "respuesta", mano: ladoDe(izq, aj), boton: n, tecla: (ladoDe(izq, aj) === "izquierda" ? "I" : "D") + n });
  // Devuelve null, { tipo: "trigger" } o { tipo: "respuesta", tecla, mano?, boton? }.
  function clasificar(ev, aj) {
    const key = String(ev.key ?? ""), code = ev.code || "", may = !!ev.shiftKey;
    const n = /^Digit(\d)$/.exec(code), l = /^Key([A-Z])$/.exec(code);
    if (aj.equipo === "lumina") {
      if (key === "^" || (n && n[1] === "6" && may)) return { tipo: "trigger" };
      const d = n && !may ? n[1] : !code && /^\d$/.test(key) ? key : null;
      if (d === null) return null;
      const k = d === "0" ? 10 : Number(d);
      return boton(k <= 5, k <= 5 ? k : k - 5, aj);
    }
    if (aj.equipo === "lumina_ascii") {
      const letra = l ? l[1] : /^[a-z]$/i.test(key) ? key.toUpperCase() : "";
      if (letra === "T") return { tipo: "trigger" };
      const i = letra ? "ABCDE".indexOf(letra) : -1;
      return i < 0 ? null : boton(!(l ? may : key === key.toUpperCase()), i + 1, aj);
    }
    if (aj.equipo === "lumina_usb") return null; // llega por el puerto serie, ver lumina.js
    if (key.length !== 1) return null;
    const trig = String(aj.tecla_trigger || "s"), resp = String(aj.teclas_respuesta || "");
    if (key === trig) return { tipo: "trigger" };
    if (key !== " " && resp.includes(key)) return { tipo: "respuesta", tecla: key, boton: [...resp].indexOf(key) + 1 };
    // Bloq Mayús: se acepta la otra forma sólo si no puede confundirse con otra tecla.
    const k = key.toLowerCase();
    if (k === trig.toLowerCase()) return { tipo: "trigger" };
    const otra = [...resp].find((c) => c !== " " && c.toLowerCase() === k);
    return otra ? { tipo: "respuesta", tecla: otra, boton: [...resp].indexOf(otra) + 1 } : null;
  }

  // Pulsos perdidos y dobles según el TR. Los inicios manuales no son pulsos del resonador.
  function revisarPulsos(tiempos, tr) {
    const iv = []; for (let i = 1; i < tiempos.length; i++) iv.push(tiempos[i] - tiempos[i - 1]);
    const media = iv.length ? iv.reduce((a, b) => a + b, 0) / iv.length : null;
    const de = iv.length > 1 ? Math.sqrt(iv.reduce((a, b) => a + (b - media) ** 2, 0) / (iv.length - 1)) : null;
    const buenos = tr > 0 ? iv.filter((d) => d > tr * 0.5 && d < tr * 1.5) : iv;
    return { n: tiempos.length, intervalos: iv, media, de,
      tr_medido: buenos.length ? buenos.reduce((a, b) => a + b, 0) / buenos.length : null,
      perdidos: tr > 0 ? iv.reduce((s, d) => s + (d > tr * 1.5 ? Math.round(d / tr) - 1 : 0), 0) : 0,
      dobles: tr > 0 ? iv.filter((d) => d < tr * 0.5).length : 0 };
  }

  // TR que marca el resonador, medido con los triggers que van llegando (basta con tres seguidos).
  //   igual   coincide con el programado
  //   cambio  es otro TR: se puede usar «valor»
  //   duda    es un múltiplo o una fracción del programado: pueden ser pulsos perdidos o de más
  //   null    todavía son pocos o llegan irregulares
  function trEnVivo(tiempos, programado) {
    const nada = { tipo: null, n: tiempos.length, medido: null, valor: null, error: null };
    if (tiempos.length < 3 || !(programado > 0)) return nada;
    const iv = tiempos.slice(1).map((t, i) => t - tiempos[i]), paso = mediana(iv);
    if (!(paso > 0.02)) return nada;
    const margen = Math.max(0.03, paso * 0.015), seguidos = iv.filter((d) => Math.abs(d - paso) <= margen).length;
    if (seguidos < 2 || seguidos < iv.length * 0.8) return nada;
    // Cada pulso recibe su número de dinámica, así un hueco no estira la medida. La pendiente es el TR.
    const x = [0], y = [0]; let k = 0;
    iv.forEach((d, i) => { const v = Math.max(0, Math.round(d / paso)); k += v; if (v) { x.push(k); y.push(tiempos[i + 1] - tiempos[0]); } });
    const n = x.length, mx = x.reduce((a, b) => a + b, 0) / n, my = y.reduce((a, b) => a + b, 0) / n;
    const sxx = x.reduce((a, b) => a + (b - mx) ** 2, 0), medido = x.reduce((a, b, i) => a + (b - mx) * (y[i] - my), 0) / sxx;
    const resto = n > 2 ? Math.sqrt(x.reduce((a, b, i) => a + (y[i] - my - medido * (b - mx)) ** 2, 0) / (n - 2) / sxx) : 0;
    const error = Math.max(0.0005, 3 * resto, 0.015 / k); // 15 ms: lo peor que atrasa a un pulso el teclado USB
    // Se toma el valor más redondo que cabe en el error; con más pulsos el error baja y el valor se afina.
    const redondo = [0.1, 0.05, 0.01, 0.005, 0.001].map((q) => +(Math.round(medido / q) * q).toFixed(3)).find((v) => v > 0 && Math.abs(v - medido) <= error) ?? +medido.toFixed(3);
    const res = (tipo, motivo) => ({ tipo, motivo, n: tiempos.length, medido, valor: tipo === "igual" ? programado : redondo, error });
    if (Math.abs(medido - programado) <= Math.max(0.003, 2 * error)) return res("igual");
    const veces = medido / programado, entero = Math.round(veces);
    if (veces < 0.4) return res("duda", "corte");
    if (Math.abs(veces - 0.5) < 0.01) return res("duda", "mitad");
    if (entero > 1 && Math.abs(veces - entero) < 0.01 * entero) return res("duda", "multiplo");
    return res("cambio");
  }
  // Lo que se le dice al técnico. «usado» es el TR con el que cuenta la corrida en este momento.
  function avisoTr({ tipo, motivo, valor, programado, usado }, duracion) {
    if (tipo !== "cambio" && tipo !== "duda") return "";
    const din = (tr) => Math.ceil(duracion / tr - 1e-9), antes = din(programado), ahora = din(valor);
    const llega = `Llega un trigger cada ${valor} s y el TR estaba en ${programado} s. `;
    if (usado !== valor) {
      if (tipo === "cambio" || usado !== programado) return llega + `La corrida sigue contando con ${usado} s.`;
      return llega + { corte: "Parece un pulso por corte. Debe ser uno por dinámica.", mitad: "Es la mitad: o cambió el TR, o llegan dos pulsos por dinámica. Mira el TR en el Philips.",
        multiplo: `Es ${Math.round(valor / programado) === 2 ? "el doble" : Math.round(valor / programado) + " veces ese valor"}: o cambió el TR, o se están perdiendo pulsos. Mira el TR en el Philips.` }[motivo];
    }
    const base = llega + `Elocuente ya cuenta con ${valor} s: la tarea necesita ${ahora} dinámicas. `;
    return base + (ahora > antes ? `Si en el Philips siguen ${antes}, la secuencia termina en ${mmss(antes * valor)} y la tarea dura ${mmss(duracion)}: detén y pide ${ahora}.` : `Con las ${antes} de antes alcanza.`);
  }

  // Pulsos de una corrida completa frente a las dinámicas programadas. Los tiempos son desde el inicio.
  function compararPulsos(r) {
    const tr = Number(r.ajustes.tr), manual = r.triggers.length && String(r.triggers[0].origen).startsWith("manual_");
    const p = revisarPulsos(r.triggers.filter((x) => !String(x.origen).startsWith("manual_")).map((x) => x.t), tr);
    const esperados = tr > 0 ? Math.ceil(r.duracion_programada / tr - 1e-9) : 0, n = p.n;
    const de = `Llegaron ${n} triggers de ${esperados}. `;
    const res = (bien, texto) => ({ n, esperados, bien, texto });
    if (!n) return res(false, "No llegó ningún trigger. El tiempo cero es el de tu pulsación, así que el inicio puede estar corrido respecto a las imágenes.");
    if (p.media && p.media < tr * 0.9 && n > esperados * 1.1) return res(false, de + `Llega uno cada ${p.media.toFixed(3)} s y el TR está en ${tr} s. Revisa el TR, o si el resonador manda un pulso por corte.`);
    if (p.perdidos || p.dobles) return res(false, de + [p.perdidos && `${p.perdidos === 1 ? "Se perdió 1" : `Se perdieron ${p.perdidos}`} a media corrida.`, p.dobles && `Hubo ${p.dobles} ${p.dobles === 1 ? "doble" : "dobles"}.`].filter(Boolean).join(" ") + " El inicio sigue siendo válido si el primero llegó a tiempo.");
    if (p.tr_medido && Math.abs(p.tr_medido - tr) > 0.02) return res(false, de + `El TR medido es ${p.tr_medido.toFixed(3)} s y el programado ${tr} s.`);
    if (n < esperados - (manual ? 1 : 0)) return res(false, de + `No hay huecos: la secuencia terminó antes o faltó el principio. Si se perdió el primero, la tarea va ${tr} s tarde.`);
    if (n > esperados) return res(false, de + "Sobran pulsos. Revisa el TR y el número de dinámicas.");
    return res(true, de + (manual ? "Iniciaste a mano: el primero pudo caer antes de tu pulsación." : "Compara con las dinámicas que muestra el Philips."));
  }

  // ---------- desempeño ----------
  const botonesQuePide = (par) => [...new Set(expandir(par).flatMap(({ estimulo: e }) => (e.clase === "secuencia" ? e.correctas || [] : [e.correcta])).map(Number).filter((n) => n > 0))].sort();
  const MIN_RT = 0.15; // antes de 150 ms la pulsación es del estímulo anterior, no de éste
  const mediana = (l) => { if (!l.length) return null; const o = [...l].sort((a, b) => a - b), m = o.length >> 1; return o.length % 2 ? o[m] : (o[m - 1] + o[m]) / 2; };
  // ensayos: { onset, fin, condicion, correcta }. Cuenta la primera respuesta de cada uno. «hasta» deja fuera los que siguen abiertos.
  function desempeno(ensayos, respuestas, hasta = Infinity) {
    const lista = ensayos.map((e) => ({ ...e, boton: null, rt: null }));
    for (const r of [...respuestas].sort((a, b) => a.t - b.t)) {
      const e = lista.find((x) => r.t - MIN_RT >= x.onset && r.t - MIN_RT < x.fin);
      if (e && e.rt === null) { e.boton = r.boton ?? null; e.rt = +(r.t - e.onset).toFixed(4); }
    }
    const vistos = lista.filter((e) => e.rt !== null || hasta >= e.fin + MIN_RT);
    for (const e of vistos) e.resultado = e.rt === null ? "omitida" : !e.correcta ? "sin_calificar" : e.boton === e.correcta ? "acierto" : "error";
    const contar = (l) => {
      const c = (x) => l.filter((e) => e.resultado === x).length;
      return { ensayos: l.length, contestados: l.length - c("omitida"), omitidos: c("omitida"), aciertos: c("acierto"), errores: c("error"),
        calificados: c("acierto") + c("error"), rt_mediana: mediana(l.filter((e) => e.rt !== null).map((e) => e.rt)) };
    };
    const res = contar(vistos), cond = {};
    for (const c of new Set(vistos.map((e) => e.condicion))) cond[c] = contar(vistos.filter((e) => e.condicion === c));
    let racha = 0; for (let i = vistos.length - 1; i >= 0 && vistos[i].resultado === "omitida"; i--) racha++;
    const cal = vistos.filter((e) => e.boton && e.correcta), usados = new Set(cal.map((e) => e.boton)), claves = new Set(cal.map((e) => e.correcta));
    let aviso = "";
    if (racha >= 3) aviso = `Lleva ${racha} sin contestar. Revisa si está despierto y si le funciona la botonera.`;
    else if (cal.length >= 8 && usados.size === 1 && claves.size > 1) aviso = "Siempre pulsa el mismo botón. Puede no haber entendido la tarea.";
    else if (res.calificados >= 10 && claves.size === 2 && res.aciertos / res.calificados <= 0.6) aviso = "Acierta casi como si adivinara. Revisa que haya entendido la tarea y qué botón es cuál.";
    return { ...res, por_condicion: cond, aviso, ensayo: vistos.map(({ onset, bloque, condicion, estimulo, correcta, boton, rt, resultado }) => ({ onset, bloque, condicion, estimulo, correcta: correcta || null, boton, rt, resultado })) };
  }
  function resumenDesempeno(d) {
    const s = [];
    if (d.calificados) s.push(`${d.aciertos} de ${d.calificados} aciertos`);
    s.push(d.omitidos ? `${d.omitidos} sin contestar` : `${d.contestados} contestados, ninguno omitido`);
    if (d.rt_mediana != null) s.push(`responde en ${d.rt_mediana.toFixed(2)} s`);
    return s.join(", ");
  }

  // Dominio de la tarea: el que declara el paradigma o, si no lo dice, el que sugiere su nombre.
  const DOMINIOS = { motor: "Motor", lenguaje: "Lenguaje", visual: "Visual", reposo: "Reposo" };
  function dominio(par) {
    const d = par.clinico?.dominio, n = par.nombre || "";
    if (Object.hasOwn(DOMINIOS, d || "")) return d;
    return /leng|palabra|verbo|rima|oraci|ant[oó]nim|fluencia|sem[aá]ntic|fonol/i.test(n) ? "lenguaje" : /reposo|resting/i.test(n) ? "reposo" : /visual|tablero/i.test(n) ? "visual" : "motor";
  }

  /** Hasta dónde va el alambre del rincón de Elo, de 0 a 1. */
  function avance(x) { document.querySelector(".pie")?.style.setProperty("--avance", Math.max(0, Math.min(1, x || 0)).toFixed(3)); }

  return { avance, DOMINIOS, dominio, compararPulsos, botonesQuePide, desempeno, resumenDesempeno, EQUIPOS, clasificar, boton, revisarPulsos, trEnVivo, avisoTr, CLASES, NOMBRE_CLASE, expandir, validar, total, mmss, contenido, resumen, medios, esImagen, nombreItem, colorCondicion };
})();

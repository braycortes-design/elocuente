// Funciones compartidas entre la consola y la pantalla del paciente.
window.PF = (function () {
  const CLASES = ["fijacion", "texto", "letra", "secuencia", "imagen", "audio", "blanco"];
  const NOMBRE_CLASE = {
    fijacion: "Cruz de fijación", texto: "Texto", letra: "Letra grande", secuencia: "Lista que cambia",
    imagen: "Imagen", audio: "Audio", blanco: "Pantalla en negro"
  };
  // Campos que, si son lista, cambian con cada repetición del grupo.
  const POR_REPETICION = ["texto", "sub", "src", "nombre"];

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
  function contenido(est, tb) {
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

  const PALETA = ["#2f6f73", "#a5542d", "#5b5fa8", "#7a8a2e", "#9b3d6b", "#3e7bb6"];
  function colorCondicion(c, lista) {
    // Los grises de la línea base siguen el tema (oscuro/claro) si la página lo define.
    const css = (n, d) => (typeof window !== "undefined" && window.Tema ? window.Tema.css(n, d) : d);
    if (c === "reposo") return css("--c-reposo", "#c9c4bb");
    if (c.startsWith("control")) return css("--c-control", "#a39d90"); // línea base activa: gris, distinta del reposo
    const i = lista.filter((x) => x !== "reposo" && !x.startsWith("control")).indexOf(c);
    return PALETA[(i < 0 ? 0 : i) % PALETA.length];
  }

  return { CLASES, NOMBRE_CLASE, expandir, validar, total, mmss, contenido, resumen, medios, esImagen, nombreItem, colorCondicion };
})();

// Editor visual de paradigmas: bloques, grupos que se repiten y estímulos (texto, letra, lista, imagen, audio).
// Trabaja sobre el mismo formato JSON que usa la pantalla del paciente.
window.Editor = (function () {
  let raiz = null, par = null, op = {}, arrastre = null, seleccion = null;

  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };

  // ---------- rutas: "3" = elemento 3 de la secuencia; "3.1" = bloque 1 dentro del grupo 3 ----------
  const partes = (ruta) => String(ruta).split(".").map(Number);
  function listaDe(ruta) { const p = partes(ruta); return p.length === 1 ? par.secuencia : par.secuencia[p[0]].bloques; }
  function nodo(ruta) { const p = partes(ruta); return p.length === 1 ? par.secuencia[p[0]] : par.secuencia[p[0]].bloques[p[1]]; }
  const padre = (ruta) => partes(ruta).slice(0, -1).join(".");
  const indice = (ruta) => partes(ruta).slice(-1)[0];

  // Ruta de cada bloque de la lista expandida (mismo orden que PF.expandir), para enlazar con la línea de tiempo.
  function mapa() {
    const out = [];
    par.secuencia.forEach((b, i) => {
      if (b.repetir) for (let r = 0; r < b.repetir; r++) (b.bloques || []).forEach((_, j) => out.push(`${i}.${j}`));
      else out.push(String(i));
    });
    return out;
  }

  function cambio(reconstruir) { if (reconstruir) pintar(); op.alCambiar && op.alCambiar(par); }

  // ---------- medios ----------
  function leerComoURL(f) { return new Promise((ok, mal) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = mal; r.readAsDataURL(f); }); }
  async function reducirImagen(f) {
    const url = await leerComoURL(f);
    const im = new Image(); im.src = url; await im.decode();
    const MAX = 1600, k = Math.min(1, MAX / Math.max(im.naturalWidth, im.naturalHeight));
    const c = document.createElement("canvas"); c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
    const g = c.getContext("2d"); g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.9);
  }
  const sinExtension = (n) => n.replace(/\.[^.]+$/, "");
  function duracionAudio(src) {
    return new Promise((ok) => { const a = new Audio(); a.preload = "metadata"; a.onloadedmetadata = () => ok(a.duration); a.onerror = () => ok(null); a.src = src; });
  }
  function elegirArchivos(accept, multiple) {
    return new Promise((ok) => {
      const i = document.createElement("input"); i.type = "file"; i.accept = accept; i.multiple = multiple;
      i.onchange = () => ok([...i.files]); i.click();
    });
  }

  // ---------- pintar ----------
  function pintar() {
    if (!raiz) return;
    const conds = [...new Set(PF.expandir(par).map((b) => b.condicion))];
    raiz.innerHTML = "";
    const meta = h(`<div class="ed-meta">
      <label>Nombre<input type="text" data-k="nombre" value="${esc(par.nombre)}"></label>
      <label>Descripción<input type="text" data-k="descripcion" value="${esc(par.descripcion)}"></label>
      <label>Instrucciones para el paciente <span class="tenue">(se muestran antes de empezar)</span><textarea data-k="instrucciones" rows="3">${esc(par.instrucciones)}</textarea></label>
    </div>`);
    meta.querySelectorAll("[data-k]").forEach((el) => el.addEventListener("input", () => { par[el.dataset.k] = el.value; cambio(false); }));
    raiz.appendChild(meta);
    raiz.appendChild(evalua());

    const dl = h(`<datalist id="ed-conds">${[...new Set(["reposo", ...conds])].map((c) => `<option value="${esc(c)}">`).join("")}</datalist>`);
    raiz.appendChild(dl);

    const sec = h(`<div class="ed-sec"></div>`);
    par.secuencia.forEach((b, i) => sec.appendChild(b.repetir ? grupo(b, String(i), conds) : tarjeta(b, String(i), conds, false)));
    raiz.appendChild(sec);

    const acc = h(`<div class="fila"><button class="b" data-a="bloque">+ Bloque</button><button class="b" data-a="grupo">+ Grupo que se repite</button></div>`);
    acc.querySelector('[data-a="bloque"]').onclick = () => { par.secuencia.push(nuevoBloque("reposo")); cambio(true); };
    acc.querySelector('[data-a="grupo"]').onclick = () => {
      par.secuencia.push({ repetir: 4, bloques: [nuevoBloque("tarea", "texto"), nuevoBloque("reposo")] }); cambio(true);
    };
    raiz.appendChild(acc);
    if (seleccion) marcar(seleccion);
  }

  // Qué evalúa: con esto el paradigma entra solo a la rutina de los casos que tocan sus regiones.
  function evalua() {
    const c = par.clinico || {}, regs = new Set(c.regiones || []), lado = c.hemisferio || (c.lado === "der" ? "izq" : c.lado === "izq" ? "der" : "");
    const op1 = (v, n, sel) => `<option value="${v}" ${v === sel ? "selected" : ""}>${esc(n)}</option>`;
    const el = h(`<div class="ed-eval"><h2>Qué evalúa</h2>
      <div class="fila-e"><label>Tipo de tarea <select data-c="dominio">${Object.entries(PF.DOMINIOS).map(([k, v]) => op1(k, v, PF.dominio(par))).join("")}</select></label>
        <label>Lesión del lado <select data-c="hemisferio">${[["", "cualquiera"], ["izq", "izquierdo"], ["der", "derecho"]].map(([k, v]) => op1(k, v, lado)).join("")}</select></label></div>
      <div class="ed-reg">${Object.entries(Copiloto.REGIONES).map(([k, v]) => `<label><input type="checkbox" value="${k}" ${regs.has(k) ? "checked" : ""}> ${esc(v)}</label>`).join("")}</div>
      <p class="nota">Marca las regiones que explora. Cuando un caso de Planear las toque, este paradigma entra solo a su rutina.</p></div>`);
    el.addEventListener("change", () => {
      const lado = el.querySelector('[data-c="hemisferio"]').value, { lado: _mano, hemisferio: _antes, ...resto } = par.clinico || {};
      par.clinico = { ...resto, dominio: el.querySelector('[data-c="dominio"]').value, regiones: [...el.querySelectorAll(".ed-reg input:checked")].map((i) => i.value), ...(lado ? { hemisferio: lado } : {}) };
      cambio(false);
    });
    return el;
  }

  function nuevoBloque(condicion, clase) {
    const est = clase === "texto" ? { clase: "texto", texto: "TEXTO", sub: "" } : { clase: "fijacion" };
    return { condicion, duracion: 20, estimulo: est };
  }

  function acciones(ruta) {
    const el = h(`<span class="acc">
      <button class="ico" title="Subir" data-a="sub">↑</button><button class="ico" title="Bajar" data-a="baj">↓</button>
      <button class="ico" title="Duplicar" data-a="dup">⧉</button><button class="ico peligro" title="Eliminar" data-a="del">✕</button></span>`);
    el.querySelector('[data-a="sub"]').onclick = (e) => { e.stopPropagation(); mover(ruta, indice(ruta) - 1); };
    el.querySelector('[data-a="baj"]').onclick = (e) => { e.stopPropagation(); mover(ruta, indice(ruta) + 1); };
    el.querySelector('[data-a="dup"]').onclick = (e) => { e.stopPropagation(); const l = listaDe(ruta); l.splice(indice(ruta) + 1, 0, JSON.parse(JSON.stringify(nodo(ruta)))); cambio(true); };
    el.querySelector('[data-a="del"]').onclick = (e) => {
      e.stopPropagation(); const l = listaDe(ruta);
      if (l === par.secuencia && l.length === 1) return alert("El paradigma necesita al menos un bloque.");
      l.splice(indice(ruta), 1); seleccion = null; cambio(true);
    };
    return el;
  }

  function mover(ruta, destino) {
    const l = listaDe(ruta), i = indice(ruta);
    if (destino < 0 || destino >= l.length) return;
    const [x] = l.splice(i, 1); l.splice(destino, 0, x); seleccion = null; cambio(true);
  }

  // Arrastrar para reordenar dentro de la misma lista.
  function arrastrable(el, ruta) {
    el.draggable = true;
    el.addEventListener("dragstart", (e) => { arrastre = ruta; e.dataTransfer.effectAllowed = "move"; e.stopPropagation(); el.classList.add("arrastrando"); });
    el.addEventListener("dragend", () => { arrastre = null; el.classList.remove("arrastrando"); raiz.querySelectorAll(".antes,.despues").forEach((n) => n.classList.remove("antes", "despues")); });
    el.addEventListener("dragover", (e) => {
      if (arrastre === null || padre(arrastre) !== padre(ruta) || arrastre === ruta) return;
      e.preventDefault(); e.stopPropagation();
      const r = el.getBoundingClientRect(), antes = e.clientY < r.top + r.height / 2;
      el.classList.toggle("antes", antes); el.classList.toggle("despues", !antes);
    });
    el.addEventListener("dragleave", () => el.classList.remove("antes", "despues"));
    el.addEventListener("drop", (e) => {
      if (arrastre === null || padre(arrastre) !== padre(ruta)) return;
      e.preventDefault(); e.stopPropagation();
      const r = el.getBoundingClientRect(), antes = e.clientY < r.top + r.height / 2;
      const l = listaDe(ruta), de = indice(arrastre);
      let a = indice(ruta) + (antes ? 0 : 1); if (de < a) a--;
      const [x] = l.splice(de, 1); l.splice(a, 0, x); arrastre = null; seleccion = null; cambio(true);
    });
  }

  function grupo(g, ruta, conds) {
    const ciclo = (g.bloques || []).reduce((s, b) => s + Number(b.duracion || 0), 0);
    const el = h(`<div class="grupo" data-ruta="${ruta}">
      <div class="g-cab"><span class="asa" title="Arrastra para mover">⋮⋮</span>
        <span>Repetir <input type="number" min="1" max="200" class="rep" value="${g.repetir}"> veces</span>
        <span class="tenue">ciclo de ${ciclo} s · total ${PF.mmss(ciclo * g.repetir)}</span></div>
      <div class="g-cuerpo"></div></div>`);
    el.querySelector(".g-cab").appendChild(acciones(ruta));
    el.querySelector(".rep").addEventListener("change", (e) => { g.repetir = Math.max(1, parseInt(e.target.value) || 1); cambio(true); });
    const cuerpo = el.querySelector(".g-cuerpo");
    (g.bloques || []).forEach((b, j) => cuerpo.appendChild(tarjeta(b, `${ruta}.${j}`, conds, true, g.repetir)));
    const mas = h(`<button class="b chico">+ Bloque en el grupo</button>`);
    mas.onclick = () => { g.bloques.push(nuevoBloque("reposo")); cambio(true); };
    cuerpo.appendChild(mas);
    arrastrable(el, ruta);
    return el;
  }

  function tarjeta(b, ruta, conds, enGrupo, reps) {
    const est = b.estimulo || (b.estimulo = { clase: "fijacion" });
    const el = h(`<div class="tarjeta" data-ruta="${ruta}">
      <div class="t-cab">
        <span class="asa" title="Arrastra para mover">⋮⋮</span>
        <span class="chip" style="background:${PF.colorCondicion(b.condicion, conds, PF.dominio(par))}"></span>
        <input type="text" class="cond" list="ed-conds" value="${esc(b.condicion)}" title="Condición (reposo = línea base)">
        <span class="dur"><input type="number" min="0.1" step="0.1" value="${b.duracion}"> s</span>
        <select class="clase">${PF.CLASES.map((c) => `<option value="${c}" ${c === est.clase ? "selected" : ""}>${PF.NOMBRE_CLASE[c]}</option>`).join("")}</select>
      </div>
      <div class="t-cuerpo"></div></div>`);
    el.querySelector(".t-cab").appendChild(acciones(ruta));
    el.querySelector(".cond").addEventListener("input", (e) => { b.condicion = e.target.value.trim().replace(/\s+/g, "_"); cambio(false); });
    el.querySelector(".cond").addEventListener("change", () => cambio(true));
    el.querySelector(".dur input").addEventListener("input", (e) => { const v = parseFloat(e.target.value); if (v > 0) { b.duracion = v; cambio(false); } });
    el.querySelector(".dur input").addEventListener("change", () => cambio(true));
    el.querySelector(".clase").addEventListener("change", (e) => { b.estimulo = estimuloNuevo(e.target.value, est); cambio(true); });
    cuerpoEstimulo(el.querySelector(".t-cuerpo"), b, enGrupo, reps);
    el.addEventListener("click", (e) => { if (e.target.closest("input,select,textarea,button")) return; seleccionar(ruta); });
    el.addEventListener("focusin", () => seleccionar(ruta, true));
    arrastrable(el, ruta);
    return el;
  }

  function estimuloNuevo(clase, viejo) {
    const texto = typeof viejo.texto === "string" ? viejo.texto : "";
    switch (clase) {
      case "texto": return { clase, texto: texto || "TEXTO", sub: viejo.sub || "" };
      case "letra": return { clase, texto: (texto || "A").slice(0, 3), sub: viejo.sub || "" };
      case "secuencia": return { clase, items: [], cada: 3, sub: "" };
      case "imagen": return { clase, src: "", nombre: "", sub: "" };
      case "audio": return { clase, src: "", nombre: "", texto: "" };
      default: return { clase };
    }
  }

  // Campo de texto que puede ser fijo o cambiar en cada repetición (lista, una línea por repetición).
  function campoTexto(cont, est, k, etiqueta, enGrupo, reps, opciones = {}) {
    const varia = Array.isArray(est[k]);
    const w = h(`<div class="campo"><label>${etiqueta}</label></div>`);
    if (varia) {
      const ta = h(`<textarea rows="${Math.min(8, Math.max(2, est[k].length))}" placeholder="una línea por repetición">${esc(est[k].join("\n"))}</textarea>`);
      ta.addEventListener("input", () => { est[k] = ta.value.split("\n").map((s) => s.trim()).filter((s) => s.length); cambio(false); });
      w.appendChild(ta);
      const n = est[k].length;
      if (reps && n && n < reps) w.appendChild(h(`<div class="tenue chico">Hay ${n} para ${reps} repeticiones: después de la ${n}.ª se vuelve a empezar.</div>`));
    } else {
      const inp = h(`<input type="text" value="${esc(est[k] || "")}" ${opciones.max ? `maxlength="${opciones.max}"` : ""}>`);
      inp.addEventListener("input", () => { est[k] = inp.value; cambio(false); });
      w.appendChild(inp);
    }
    if (enGrupo && opciones.puedeVariar) {
      const chk = h(`<label class="chk chico"><input type="checkbox" ${varia ? "checked" : ""}> Cambia en cada repetición</label>`);
      chk.querySelector("input").addEventListener("change", (e) => {
        if (e.target.checked) est[k] = est[k] ? [String(est[k])] : [];
        else est[k] = Array.isArray(est[k]) ? (est[k][0] || "") : est[k];
        cambio(true);
      });
      w.appendChild(chk);
    }
    cont.appendChild(w);
  }

  function cuerpoEstimulo(cont, b, enGrupo, reps) {
    const est = b.estimulo;
    switch (est.clase) {
      case "fijacion":
        campoTexto(cont, est, "sub", "Texto pequeño debajo (opcional)", enGrupo, reps);
        break;
      case "texto":
        campoTexto(cont, est, "texto", "Texto grande", enGrupo, reps, { puedeVariar: true });
        campoTexto(cont, est, "sub", "Texto pequeño debajo (opcional)", enGrupo, reps);
        break;
      case "letra":
        campoTexto(cont, est, "texto", "Letra", enGrupo, reps, { puedeVariar: true, max: 3 });
        campoTexto(cont, est, "sub", "Texto pequeño debajo (opcional)", enGrupo, reps);
        break;
      case "secuencia": cuerpoLista(cont, b); break;
      case "imagen": cuerpoMedio(cont, b, "imagen", enGrupo, reps); break;
      case "audio": cuerpoMedio(cont, b, "audio", enGrupo, reps); break;
      default: cont.appendChild(h(`<div class="tenue chico">La pantalla queda en negro durante este bloque.</div>`));
    }
  }

  function cuerpoLista(cont, b) {
    const est = b.estimulo;
    const ocupa = est.items.length * est.cada;
    const w = h(`<div class="lista-ed">
      <div class="campo fila-c"><label>Cambia cada</label><input type="number" min="0.2" step="0.1" class="cada" value="${est.cada}"> <span>s</span>
        <span class="tenue chico">${est.items.length} elementos · ocupan ${+ocupa.toFixed(2)} s de ${b.duracion} s${ocupa > b.duracion + 1e-6 ? " (los últimos no alcanzan a salir)" : ocupa < b.duracion - 1e-6 && est.items.length ? " (el último se queda hasta el final)" : ""}</span></div>
      <div class="items"></div>
      <div class="fila"><textarea class="nuevo" rows="1" placeholder="Escribe o pega textos (uno por línea)"></textarea>
        <button class="b chico" data-a="txt">Agregar texto</button><button class="b chico" data-a="img">Agregar imágenes</button></div>
    </div>`);
    const items = w.querySelector(".items");
    est.items.forEach((it, k) => {
      const chip = h(PF.esImagen(it)
        ? `<span class="item img" title="${esc(it.nombre)}"><img src="${it.imagen}" alt=""><span>${esc(it.nombre)}</span><button class="ico" title="Quitar">✕</button></span>`
        : `<span class="item">${esc(it)}<button class="ico" title="Quitar">✕</button></span>`);
      chip.querySelector("button").onclick = () => { est.items.splice(k, 1); if (est.correctas) est.correctas.splice(k, 1); cambio(true); };
      if (est.correctas) {
        const s = h(`<select title="Botón correcto" aria-label="Botón correcto de ${esc(PF.nombreItem(it))}">${[0, 1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${n === (est.correctas[k] || 0) ? "selected" : ""}>${n || "sin calificar"}</option>`).join("")}</select>`);
        s.addEventListener("change", () => { est.correctas = est.items.map((_, j) => est.correctas[j] || 0); est.correctas[k] = Number(s.value); cambio(false); });
        chip.insertBefore(s, chip.querySelector("button"));
      }
      items.appendChild(chip);
    });
    w.querySelector(".cada").addEventListener("change", (e) => { const v = parseFloat(e.target.value); if (v > 0) { est.cada = v; cambio(true); } });
    w.querySelector('[data-a="txt"]').onclick = () => {
      const nuevos = w.querySelector(".nuevo").value.split("\n").map((s) => s.trim()).filter(Boolean);
      if (nuevos.length) { est.items.push(...nuevos); cambio(true); }
    };
    w.querySelector('[data-a="img"]').onclick = async () => {
      const fs = await elegirArchivos("image/*", true);
      for (const f of fs) est.items.push({ imagen: await reducirImagen(f), nombre: sinExtension(f.name) });
      if (fs.length) cambio(true);
    };
    const pide = h(`<label class="chk chico"><input type="checkbox" ${est.correctas ? "checked" : ""}> El paciente contesta con un botón</label>`);
    pide.querySelector("input").addEventListener("change", (e) => { if (e.target.checked) est.correctas = est.items.map(() => 0); else delete est.correctas; cambio(true); });
    w.appendChild(pide);
    cont.appendChild(w);
    campoTexto(cont, est, "sub", "Texto pequeño debajo (opcional)", false, 0);
  }

  function cuerpoMedio(cont, b, tipo, enGrupo, reps) {
    const est = b.estimulo;
    const srcs = Array.isArray(est.src) ? est.src : (est.src ? [est.src] : []);
    const noms = Array.isArray(est.nombre) ? est.nombre : (est.nombre ? [est.nombre] : []);
    const w = h(`<div class="medio-ed"><div class="medios"></div><div class="fila"></div></div>`);
    const lista = w.querySelector(".medios");
    srcs.forEach((s, k) => {
      const nom = noms[k] || `${tipo} ${k + 1}`;
      const m = h(tipo === "imagen"
        ? `<span class="item img"><img src="${s}" alt=""><span>${esc(nom)}</span></span>`
        : `<span class="item aud"><button class="ico" title="Escuchar">▶</button><span>${esc(nom)}</span><span class="tenue dur-a"></span></span>`);
      if (tipo === "audio") {
        let a = null;
        m.querySelector("button").onclick = () => { if (a && !a.paused) { a.pause(); return; } a = new Audio(s); a.play(); };
        duracionAudio(s).then((d) => {
          if (d == null) return;
          const sp = m.querySelector(".dur-a"); sp.textContent = `${d.toFixed(1)} s`;
          if (d > b.duracion + 0.05) sp.textContent += ` · se corta a los ${b.duracion} s`;
          else if (d < b.duracion - 0.5) sp.textContent += ` · termina antes que el bloque`;
        });
      }
      lista.appendChild(m);
    });
    if (srcs.length > 1 && reps && srcs.length < reps) lista.appendChild(h(`<div class="tenue chico">Hay ${srcs.length} para ${reps} repeticiones: se vuelve a empezar.</div>`));
    const multiple = enGrupo;
    const btn = h(`<button class="b chico">${srcs.length ? "Cambiar" : "Elegir"} ${tipo === "imagen" ? "imagen" : "audio"}${multiple ? " (puedes elegir una por repetición)" : ""}</button>`);
    btn.onclick = async () => {
      const fs = await elegirArchivos(tipo === "imagen" ? "image/*" : "audio/*", multiple);
      if (!fs.length) return;
      const nuevos = [];
      for (const f of fs) {
        if (tipo === "audio" && f.size > 25e6 && !confirm(`«${f.name}» pesa ${(f.size / 1e6).toFixed(0)} MB. ¿Usarlo de todos modos?`)) continue;
        nuevos.push({ src: tipo === "imagen" ? await reducirImagen(f) : await leerComoURL(f), nombre: sinExtension(f.name) });
      }
      if (!nuevos.length) return;
      est.src = nuevos.length === 1 ? nuevos[0].src : nuevos.map((n) => n.src);
      est.nombre = nuevos.length === 1 ? nuevos[0].nombre : nuevos.map((n) => n.nombre);
      cambio(true);
    };
    w.querySelector(".fila").appendChild(btn);
    cont.appendChild(w);
    if (tipo === "audio") campoTexto(cont, est, "texto", "Texto en pantalla mientras suena (vacío = cruz)", false, 0);
    campoTexto(cont, est, "sub", "Texto pequeño debajo (opcional)", false, 0);
  }

  // ---------- selección (enlaza tarjeta ↔ línea de tiempo ↔ vista previa) ----------
  function seleccionar(ruta, silencioso) {
    if (seleccion === ruta && silencioso) return;
    seleccion = ruta; marcar(ruta);
    op.alSeleccionar && op.alSeleccionar(ruta, mapa());
  }
  function marcar(ruta) {
    raiz.querySelectorAll(".tarjeta.sel").forEach((n) => n.classList.remove("sel"));
    const t = raiz.querySelector(`.tarjeta[data-ruta="${ruta}"]`);
    if (t) t.classList.add("sel");
    return t;
  }
  function irA(ruta) {
    seleccion = ruta; const t = marcar(ruta);
    if (t) t.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function montar(contenedor, paradigma, opciones) {
    raiz = contenedor; par = paradigma; op = opciones || {}; seleccion = null;
    if (!Array.isArray(par.secuencia)) par.secuencia = [];
    pintar();
  }

  return { montar, irA, mapa: () => mapa() };
})();

// Puente entre la anatomía de referencia, el formulario y el plan existente.
window.iniciarAtlas = function(abrirConsola) {
  "use strict";
  const $ = id => document.getElementById(id), datos = window.AtlasDatos;
  // Orden de la tabla de aparc.a2009s de fsaverage6, compartido por lh y rh.
  const nombres = [
    "Sin etiqueta cortical", "Región frontomarginal", "Occipital inferior", "Lobulillo paracentral",
    "Región subcentral", "Polo frontal transversal", "Cíngulo anterior", "Cíngulo medio anterior",
    "Cíngulo medio posterior", "Cíngulo posterior dorsal", "Cíngulo posterior ventral", "Cuña",
    "Frontal inferior · porción opercular", "Frontal inferior · porción orbitaria",
    "Frontal inferior · porción triangular", "Giro frontal medio", "Giro frontal superior",
    "Ínsula · giro largo y surco central", "Ínsula · giros cortos", "Giro occipital medio",
    "Giro occipital superior", "Giro fusiforme", "Giro lingual", "Giro parahipocampal",
    "Giros orbitarios", "Giro angular", "Giro supramarginal", "Lobulillo parietal superior",
    "Giro poscentral", "Giro precentral", "Precúneo", "Giro recto", "Giro subcalloso",
    "Giro temporal transverso", "Giro temporal superior · cara lateral", "Plano polar", "Plano temporal",
    "Giro temporal inferior", "Giro temporal medio", "Cisura lateral · rama horizontal",
    "Cisura lateral · rama ascendente", "Cisura lateral · rama posterior", "Pared medial",
    "Polo occipital", "Polo temporal", "Surco calcarino", "Surco central", "Surco marginal del cíngulo",
    "Surco circular anterior de la ínsula", "Surco circular inferior de la ínsula",
    "Surco circular superior de la ínsula", "Surco colateral transversal anterior",
    "Surco colateral transversal posterior", "Surco frontal inferior", "Surco frontal medio",
    "Surco frontal superior", "Surco intermedio de Jensen", "Surco intraparietal y parietal transverso",
    "Surcos occipital medio y semilunar", "Surcos occipital superior y transverso",
    "Surco occipital anterior", "Surco occipitotemporal lateral", "Surco occipitotemporal medial",
    "Surco orbitario lateral", "Surco olfatorio", "Surco orbitario en H", "Surco parietooccipital",
    "Surco pericalloso", "Surco poscentral", "Surco precentral inferior", "Surco precentral superior",
    "Surco suborbitario", "Surco subparietal", "Surco temporal inferior", "Surco temporal superior",
    "Surco temporal transverso"
  ];
  if (datos.id !== "fsaverage6-a2009s-v1" || datos.nombres.length !== nombres.length ||
      datos.nombres[29] !== "G_precentral") throw new Error("Versión de atlas incompatible");

  // Reglas de interfaz, sin estimar somatotopía, dominancia, coordenadas ni distancias.
  // En regiones amplias o surcos limítrofes el usuario debe precisar la topografía.
  const directas = {
    occipital:[2,11,19,20,22,43,45,58,59], broca:[12,14], frontal:[15],
    insula:[17,18], parietal_inf:[25,26,56], sensitivo:[28], temporal_lat:[37,38,44]
  };
  const opciones = {
    3:["motor_medial","sensitivo"], 4:["motor_lateral","sensitivo"],
    16:["frontal","ams"], 23:["temporal_mesial"], 29:["motor","motor_lateral"],
    34:["temporal_lat","wernicke"], 36:["wernicke","temporal_lat"],
    46:["motor","motor_lateral","sensitivo"], 48:["insula"], 49:["insula"], 50:["insula"],
    53:["frontal","broca"], 54:["frontal"], 55:["frontal","ams"],
    68:["sensitivo"], 69:["motor_lateral","frontal"], 70:["motor","frontal","ams"],
    73:["temporal_lat"], 74:["temporal_lat","wernicke"]
  };
  for (const [region, etiquetas] of Object.entries(directas))
    for (const etiqueta of etiquetas) opciones[etiqueta] = [region];
  const breves = { motor:"Mano", motor_lateral:"Cara", motor_medial:"Pie", ams:"Área motora suplementaria",
    temporal_lat:"Temporal lateral", wernicke:"Temporal superior posterior", temporal_mesial:"Temporal mesial",
    sensitivo:"Poscentral", frontal:"Dorsolateral / premotor", broca:"Frontal inferior", insula:"Ínsula" };
  const casillas = new Map([...document.querySelectorAll("#regiones input")].map(el => [el.value,el]));
  const lado = $("atlasLado"), hemisferio = $("hemisferio"), zona = $("atlasZona"), pista = $("atlasPista");
  // El lado visible ya no modifica ni limita la topografía del caso.
  lado.querySelector('option[value="medial"]')?.remove();
  lado.setAttribute("aria-label", "Hemisferio visible en el atlas");
  lado.title = "Hemisferio visible; el lado del caso se elige en el formulario";
  const visor = window.crearVisorAtlas(datos, etiqueta => {
    $("atlasHover").textContent = nombres[etiqueta] || "";
  }, seleccionar);
  let puntos = [], activo = null, manuales = new Set(), historial = [];
  let ladoAutomatico = false, hemisferioAntes = hemisferio.value;
  const copia = valor => JSON.parse(JSON.stringify(valor));
  const puntoActivo = () => puntos.find(p => p.id === activo) || null;
  const nombre = p => nombres[visor.etiqueta(p.vertice, p.lado)];
  const nombreLado = valor => valor === "izq" ? "Izquierdo" : "Derecho";

  const barra = document.createElement("div");
  barra.className = "atlasGestion";
  barra.innerHTML = '<span id="atlasCuenta" role="status"></span><div>' +
    '<button id="atlasAnterior" type="button" aria-label="Punto anterior">Anterior</button>' +
    '<button id="atlasSiguiente" type="button" aria-label="Punto siguiente">Siguiente</button>' +
    '<button id="atlasDeshacer" type="button">Deshacer</button>' +
    '<button id="atlasVaciar" type="button">Quitar todos</button></div>';
  const lista = document.createElement("ul");
  lista.id = "atlasPuntos";
  lista.setAttribute("aria-label", "Puntos del atlas");
  const avisoLado = document.createElement("p");
  avisoLado.id = "atlasAvisoLado";
  avisoLado.className = "nota";
  avisoLado.setAttribute("role", "status");
  $("atlasElegir").after(avisoLado, barra, lista);
  $("atlasBorrar").textContent = "Quitar punto";

  function comprobarLado() {
    const lados = new Set(puntos.map(p => p.lado));
    if (lados.size === 2 && hemisferio.value !== "medial") {
      hemisferioAntes = hemisferio.value;
      hemisferio.value = "medial";
      ladoAutomatico = true;
    } else if (lados.size < 2 && ladoAutomatico) {
      hemisferio.value = lados.size ? [...lados][0] : hemisferioAntes;
      ladoAutomatico = false;
    }
    const discrepancia = lados.size === 1 && hemisferio.value !== "medial" && !lados.has(hemisferio.value);
    avisoLado.textContent = lados.size === 2 && ladoAutomatico ?
      "Hay puntos en ambos hemisferios. El caso se ha ajustado a bilateral para no presuponer una mano unilateral." :
      discrepancia ? "El hemisferio del caso no coincide con los puntos del atlas. Revisa el formulario o las marcas antes de usar la propuesta." : "";
    avisoLado.hidden = !avisoLado.textContent;
  }

  function texto() {
    const punto = puntoActivo();
    $("atlasElegir").replaceChildren();
    $("atlasBorrar").hidden = !punto;
    $("atlas").classList.remove("bilateral");
    $("atlasCuenta").textContent = puntos.length ? puntos.length + (puntos.length === 1 ? " punto" : " puntos") : "Sin puntos";
    for (const id of ["atlasAnterior", "atlasSiguiente", "atlasVaciar"]) $(id).disabled = !puntos.length;
    $("atlasDeshacer").disabled = !historial.length;
    lista.replaceChildren();
    lista.hidden = !puntos.length;
    for (const p of puntos) {
      const fila = document.createElement("li"), elegir = document.createElement("button"), quitar = document.createElement("button");
      elegir.type = quitar.type = "button";
      elegir.dataset.punto = p.id;
      elegir.textContent = nombre(p) + " · " + nombreLado(p.lado);
      elegir.setAttribute("aria-pressed", String(p.id === activo));
      elegir.onclick = () => activar(p.id);
      quitar.dataset.quitar = p.id;
      quitar.textContent = "Quitar";
      quitar.setAttribute("aria-label", "Quitar " + elegir.textContent);
      quitar.onclick = () => eliminar(p.id);
      fila.append(elegir, quitar); lista.append(fila);
    }
    if (!punto) {
      zona.textContent = puntos.length ? "Selecciona un punto de la lista" : "Señala la localización de la lesión";
      pista.textContent = "Cada clic añade un punto. Arrastra para girar; cambia el hemisferio visible para añadir puntos al otro lado.";
      return;
    }
    const etiqueta = visor.etiqueta(punto.vertice, punto.lado);
    zona.textContent = nombre(punto) + " · H. " + (punto.lado === "izq" ? "izquierdo" : "derecho");
    pista.textContent = punto.region ? "Región del plan · " + Copiloto.REGIONES[punto.region] :
      opciones[etiqueta] ? "Precisa la región de este punto para incluirla en el plan." :
      "Sin regla directa para esta parcela. Si corresponde, añade una región en el formulario.";
    if (!opciones[etiqueta] || directas[punto.region]?.includes(etiqueta)) return;
    for (const region of opciones[etiqueta]) {
      const boton = document.createElement("button");
      boton.type = "button";
      boton.textContent = breves[region] || Copiloto.REGIONES[region];
      boton.dataset.region = region;
      boton.setAttribute("aria-pressed", String(punto.region === region));
      boton.onclick = () => {
        if (punto.region === region) return;
        recordar(); punto.region = region; actualizar();
      };
      $("atlasElegir").append(boton);
    }
  }
  function sincronizarCasillas() {
    const regiones = new Set([...manuales, ...puntos.map(p => p.region).filter(Boolean)]);
    for (const [region, casilla] of casillas) casilla.checked = regiones.has(region);
  }
  function estado() {
    if (!puntos.length) return null;
    return copia({ version:2, plantilla:datos.id, puntos, activo, manuales:[...manuales], ladoAutomatico, hemisferioAntes,
      ladoVisor:lado.value, vista:visor.vista() });
  }
  function recordar() {
    historial.push(copia({ puntos, activo, manuales:[...manuales], hemisferio:hemisferio.value, ladoAutomatico, hemisferioAntes,
      ladoVisor:lado.value, vista:visor.vista() }));
    if (historial.length > 40) historial.shift();
  }
  function actualizar(notificar = true) {
    comprobarLado();
    sincronizarCasillas();
    visor.marcarPuntos(puntos, activo);
    texto();
    if (notificar) $("caso").dispatchEvent(new Event("change", {bubbles:true}));
    $("derecha").scrollTop = 0;
  }
  function activar(id) {
    const punto = puntos.find(p => p.id === id);
    if (!punto) return;
    activo = id;
    if (lado.value !== punto.lado) { lado.value = punto.lado; visor.cambiarLado(punto.lado); }
    visor.restaurar(punto.vista);
    actualizar();
  }
  function seleccionar(vertice) {
    const id = lado.value + "-" + vertice;
    if (puntos.some(p => p.id === id)) { activar(id); return; }
    const etiqueta = visor.etiqueta(vertice, lado.value);
    if (!nombres[etiqueta]) return;
    recordar();
    const region = Object.keys(directas).find(k => directas[k].includes(etiqueta)) || null;
    puntos.push({ id, lado:lado.value, vertice, parcela:datos.nombres[etiqueta], region, vista:visor.vista() });
    activo = id;
    actualizar();
  }
  function eliminar(id) {
    if (!puntos.some(p => p.id === id)) return;
    recordar();
    const posicion = puntos.findIndex(p => p.id === id);
    puntos = puntos.filter(p => p.id !== id);
    if (activo === id) activo = puntos[Math.min(posicion,puntos.length-1)]?.id || null;
    if (activo) activar(activo); else actualizar();
  }
  function validar(p) {
    if (!p || !["izq","der"].includes(p.lado) || !Number.isInteger(p.vertice) || p.vertice < 0) return null;
    const et = visor.etiqueta(p.vertice,p.lado), r = p.region ?? null;
    if (!nombres[et] || p.parcela !== datos.nombres[et] || (r !== null && !opciones[et]?.includes(r))) return null;
    return { id:p.lado + "-" + p.vertice, lado:p.lado, vertice:p.vertice, parcela:p.parcela,
      region:r, vista:p.vista ? copia(p.vista) : null };
  }
  function cargar(guardada) {
    const elegidas = [...casillas].filter(([,el]) => el.checked).map(([r]) => r);
    puntos = []; activo = null; historial = [];
    manuales = new Set(elegidas);
    ladoAutomatico = guardada?.version === 2 && guardada.ladoAutomatico === true;
    hemisferioAntes = ["izq","der","medial"].includes(guardada?.hemisferioAntes) ? guardada.hemisferioAntes : hemisferio.value;
    const version2 = guardada?.version === 2 && guardada.plantilla === datos.id && Array.isArray(guardada.puntos);
    if (version2) {
      for (const raw of guardada.puntos) {
        const p = validar(raw);
        if (p && !puntos.some(x => x.id === p.id)) puntos.push(p);
      }
      const automaticas = new Set(puntos.map(p => p.region));
      manuales = new Set(Array.isArray(guardada.manuales) ? guardada.manuales.filter(r => casillas.has(r) && elegidas.includes(r)) :
        elegidas.filter(r => !automaticas.has(r)));
      activo = puntos.some(p => p.id === guardada.activo) ? guardada.activo : puntos.at(-1)?.id || null;
    } else if (guardada?.plantilla === datos.id) {
      // Migración de la marca individual de v0.3: conserva su procedencia manual.
      const p = validar(guardada);
      if (p) {
        puntos = [p]; activo = p.id;
        if (p.region && guardada.automatica === true) manuales.delete(p.region);
      }
    }
    lado.value = version2 && ["izq","der"].includes(guardada.ladoVisor) ? guardada.ladoVisor :
      puntoActivo()?.lado || (hemisferio.value === "der" ? "der" : "izq");
    visor.cambiarLado(lado.value);
    visor.restaurar(version2 ? guardada.vista : puntoActivo()?.vista);
    actualizar(false);
  }
  $("atlasBorrar").onclick = () => eliminar(activo);
  $("atlasVaciar").onclick = () => {
    if (!puntos.length) return;
    recordar(); puntos = []; activo = null; actualizar();
  };
  $("atlasDeshacer").onclick = () => {
    const anterior = historial.pop();
    if (!anterior) return;
    puntos = anterior.puntos; activo = anterior.activo; manuales = new Set(anterior.manuales);
    ladoAutomatico = anterior.ladoAutomatico; hemisferioAntes = anterior.hemisferioAntes;
    hemisferio.value = anterior.hemisferio; lado.value = anterior.ladoVisor;
    visor.cambiarLado(lado.value); visor.restaurar(anterior.vista); actualizar();
  };
  for (const [id,paso] of [["atlasAnterior",-1],["atlasSiguiente",1]]) $(id).onclick = () => {
    if (!puntos.length) return;
    const indice = puntos.findIndex(p => p.id === activo);
    activar(puntos[(indice + paso + puntos.length) % puntos.length].id);
  };
  lado.onchange = () => { activo = null; visor.cambiarLado(lado.value); actualizar(); };
  hemisferio.addEventListener("change", () => {
    // Una elección explícita de bilateral debe sobrevivir al borrado de puntos.
    historial = []; ladoAutomatico = false; hemisferioAntes = hemisferio.value;
    comprobarLado(); texto();
  });
  $("regiones").addEventListener("change", e => {
    const region = e.target.value;
    if (!casillas.has(region)) return;
    // No deshacer después una edición manual del formulario al retirar un punto.
    historial = [];
    if (e.target.checked) manuales.add(region);
    else {
      manuales.delete(region);
      for (const p of puntos) if (p.region === region) p.region = null;
    }
    actualizar(false);
  });
  function fila(titulo, detalle, tipo = "div") {
    const el = document.createElement(tipo);
    const nombre = document.createElement("span"), nota = document.createElement("small");
    nombre.textContent = titulo; nota.textContent = detalle;
    el.append(nombre, nota);
    return el;
  }
  function resumir(caso, plan) {
    const tareas = $("atlasTareas"), haces = $("atlasHaces");
    tareas.replaceChildren(); haces.replaceChildren();
    if (!caso.regiones.length) {
      tareas.textContent = "Marca un punto en el atlas o selecciona las regiones que toca la lesión.";
      haces.textContent = "Aquí verás qué vías revisar y cuáles requieren otra herramienta.";
      $("atlasNota").textContent = "Las sugerencias también dependen de los datos del caso y del tiempo disponible.";
      return;
    }
    for (const f of plan.fmri) {
      const contenido = document.createElement("details"), titulo = document.createElement("summary");
      titulo.textContent = f.par.nombre;
      const motivo = document.createElement("p");
      motivo.textContent = [f.motivo, f.adaptacion].filter(Boolean).join(" ");
      contenido.append(titulo, motivo);
      const abrir = document.createElement("button");
      abrir.dataset.tarea = f.id;
      abrir.textContent = f.omitida ? "Omitida" : "Abrir ↗";
      abrir.title = f.omitida ? "Omitida por tiempo" : "Abrir en la consola";
      abrir.setAttribute("aria-label", abrir.title + " · " + f.par.nombre);
      abrir.disabled = !!f.omitida;
      abrir.onclick = () => abrirConsola(f.id);
      const filaTarea = document.createElement("div");
      filaTarea.append(contenido, abrir);
      tareas.append(filaTarea);
    }
    if (!tareas.childElementCount) tareas.textContent = "Sin tareas propuestas. Revisa los avisos del caso.";
    for (const h of [...(plan.dti?.haces || []), ...(plan.dti?.externos || [])]) {
      // La etapa de DTI incluye CST y AF de rutina. Aquí sólo se muestran los vinculados a la topografía.
      const zonas = h.regiones.filter(r => caso.regiones.includes(r));
      if (!zonas.length) continue;
      const externa = plan.dti.externos.includes(h);
      const el = fila(h.nombre, externa ? "Evaluación externa" : "Disponible en Elocuente");
      el.dataset.haz = h.id;
      const codigo = document.createElement("b");
      codigo.textContent = h.id;
      el.prepend(codigo);
      el.title = "Por topografía · " + zonas.map(r => Copiloto.REGIONES[r]).join(" · ");
      haces.append(el);
    }
    if (!haces.childElementCount) haces.textContent = "Sin tractos asociados por las reglas actuales.";
    $("atlasNota").textContent = "Pulsa el nombre de cada tarea para ver el motivo. El Copiloto sugiere vías por topografía, sin reconstruir fibras.";
  }
  const ampliar = $("atlasAmpliar");
  function tamano(grande) {
    $("atlas").classList.toggle("ampliado", grande);
    ampliar.setAttribute("aria-pressed", String(grande));
    ampliar.title = grande ? "Volver al formulario" : "Ampliar atlas";
    ampliar.setAttribute("aria-label", ampliar.title);
  }
  ampliar.onclick = () => tamano(ampliar.getAttribute("aria-pressed") !== "true");
  document.addEventListener("keydown", e => { if (e.key === "Escape") tamano(false); });
  $("atlasRevisar").onclick = () => {
    tamano(false);
    document.querySelector(".cifras").scrollIntoView({block:"start"});
  };
  $("atlas").hidden = $("atlasPlan").hidden = false;
  return { cargar, resumir, estado, marca:puntoActivo };
};

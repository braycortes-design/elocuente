// Se integra al Copiloto en su propio documento. El formulario y el plan se conservan al cambiar de sección.
async function abrirConsola(id) {
  try {
    if (!await parent.cargarDesdeProtocolo(id, plan.equipo.tr)) {
      alert("Comprueba que la consola está libre antes de cargar el paradigma.");
    }
  } catch { alert("No se pudo cargar el paradigma en la consola."); }
}
window.alOcultar = () => { if (escuchando) $("bEscuchar").click(); };
window.estadoPersonal = estado => {
  const texto = $("sparkPersonal");
  texto.hidden = !estado;
  texto.className = estado?.salud ? "ok" : "tenue";
  texto.textContent = estado?.salud ? "Spark conectada" : "Spark sin conexión";
};
parent.estadoSpark.then(window.estadoPersonal);
window.apiTopografia = async (ruta, { method, body } = {}) => {
  const estado = await parent.estadoSpark;
  if (!estado?.personal || !estado.salud)
    throw new Error("Revisa Tailscale y conecta la Spark personal desde Resultados.");
  const r = await fetch(ruta, {method, body, cache:"no-store", headers:{"X-Bytes": String(body?.size || 0)}});
  const datos = await r.json().catch(() => null);
  if (!r.ok || !datos) throw new Error(datos?.error || "No se recibió respuesta de la Spark.");
  return datos;
};
window.aplicarTopografia = async ({hemisferio, regiones, procedencia}) => {
  if (!procedencia?.revision_humana || !["izq","der","medial"].includes(hemisferio) ||
      !regiones?.length || !regiones.every(id => Object.hasOwn(Copiloto.REGIONES, id))) return false;
  const anterior = leerCaso();
  if ((anterior.regiones.length || anterior.atlas) &&
      !confirm("¿Reemplazar las marcas y regiones actuales por la selección revisada? Los protocolos guardados se conservarán.")) return false;
  const topografia = { tipo:"T1 y FLAIR", metodo:(procedencia.metodo || "Revisión anatómica")+" y Harvard-Oxford", revision_humana:true,
    regiones_revisadas:[...regiones], hemisferio_revisado:hemisferio };
  ponerCaso({hemisferio, regiones, topografia});
  $("misProtocolos").value = "";
  $("borrarPlan").disabled = true;
  sessionStorage.removeItem("copiloto_lista");
  document.querySelectorAll("#lista input").forEach(c => { c.checked = false; });
  $("caso").dispatchEvent(new Event("change", {bubbles:true}));
  $("derecha").scrollTop = 0;
  return true;
};

(() => {
  const clave = "elocuente_protocolos";
  const selector = $("misProtocolos"), dialogo = $("dialogoPlan"), titulo = $("tituloPlan");
  let planes = JSON.parse(localStorage.getItem(clave) || "[]");
  function listar(id = "") {
    selector.replaceChildren(new Option("Mis protocolos", "")); selector.hidden = !planes.length;
    for (const p of planes) selector.add(new Option(p.nombre, p.id));
    selector.value = id;
    $("borrarPlan").disabled = !id;
  }
  function cargar(caso) {
    window.limpiarTopografia?.();
    ponerCaso(caso);
    localStorage.setItem(CLAVE, JSON.stringify(leerCaso()));
    sessionStorage.removeItem("copiloto_lista");
    document.querySelectorAll("#lista input").forEach(c => { c.checked = false; });
    $("centro").scrollTop = 0;
    pintar();
  }
  function guardar(lista, id) {
    try {
      localStorage.setItem(clave, JSON.stringify(lista));
      planes = lista;
      listar(id);
    } catch { alert("No se pudo guardar el protocolo en este equipo."); }
  }
  selector.onchange = () => {
    const p = planes.find(item => item.id === selector.value);
    $("borrarPlan").disabled = !p;
    if (p) cargar(p.caso);
  };
  $("nuevoPlan").onclick = () => {
    const caso = { regiones: [] };
    for (const id of CAMPOS) {
      const campo = $(id);
      caso[id] = campo.options ? campo.options[0].value : campo.defaultValue;
    }
    listar();
    cargar(caso);
  };
  $("guardarPlan").onclick = () => {
    titulo.value = "";
    dialogo.showModal();
    titulo.focus();
  };
  $("cancelarPlan").onclick = () => dialogo.close();
  $("confirmarPlan").onclick = () => {
    const nombre = titulo.value.trim();
    if (!nombre) { titulo.focus(); return; }
    const previo = planes.find(p => p.nombre.toLowerCase() === nombre.toLowerCase());
    if (previo && !confirm("Ya existe ese protocolo. ¿Reemplazarlo con estos ajustes?")) return;
    const nuevo = { nombre, id: previo?.id || crypto.randomUUID(), caso: leerCaso() };
    cambiosRutina.vistos = propios.map(p => p.id);
    nuevo.caso.rutina = structuredClone(cambiosRutina);
    localStorage.setItem(CLAVE, JSON.stringify(leerCaso()));
    guardar([nuevo, ...planes.filter(p => p.id !== nuevo.id)], nuevo.id);
    dialogo.close();
  };
  titulo.onkeydown = e => { if (e.key === "Enter") $("confirmarPlan").click(); };
  $("borrarPlan").onclick = () => {
    if (selector.value && confirm("¿Eliminar el protocolo guardado? Se conservarán los ajustes que ves en pantalla."))
      guardar(planes.filter(p => p.id !== selector.value), "");
  };
  listar();
})();

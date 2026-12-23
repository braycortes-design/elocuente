// Adaptación local de la pantalla de análisis. El destino se fija al conectar.
let salud = null, conectando = false, actualizarAlTerminar = false;
const puente = parent.proyeccion;
$("srvUrl").value = localStorage.getItem("direccion_analisis") || "";
function controlesServidor() {
  $("srvUrl").readOnly = !!salud || conectando || ocupado;
  $("srvClave").closest("label").hidden = !!salud;
  $("srvClave").disabled = conectando;
  $("bConectar").hidden = !!salud;
  $("bConectar").disabled = conectando || ocupado;
  $("bPersonal").disabled = conectando || ocupado;
  $("servidor").classList.toggle("conectado", !!salud);
  $("bDesconectar").hidden = !salud;
  $("bDesconectar").disabled = ocupado;
  $("bDemo").hidden = !salud?.demo;
  $("bDemo").disabled = ocupado;
  $("bLimpiar").disabled = ocupado;
  $("bAbrir").disabled = $("bZip").disabled = !salud;
  $("revision").hidden = ocupado || !$("fin").hidden;
  if (!ocupado) resumen();
  if (!ocupado && actualizarAlTerminar) {
    actualizarAlTerminar = false;
    queueMicrotask(actualizarCorridas);
  }
}
function nombreCorrida(r) {
  return (r.sujeto ? r.sujeto + " · " : "") + r.nombre + " · " + (r.run || 1);
}
function resumen() {
  const cont = $("resumenSeries");
  cont.replaceChildren();
  function fila(nombre, archivos, vacio) {
    const linea = document.createElement("div"), estado = document.createElement("span");
    linea.textContent = nombre;
    estado.className = "estado" + (archivos?.length ? " elegida" : "");
    estado.textContent = archivos?.length ? archivos.length + (archivos.length === 1 ? " archivo" : " archivos") : vacio;
    linea.append(estado);
    cont.append(linea);
  }
  fila("T1 3D", elegidos.t1, "Pendiente");
  if (!corridas.length) fila("BOLD", null, "Sin corridas");
  corridas.forEach((r, i) => {
    const estado = r.usar !== false ? "BOLD pendiente" : r.simulada ? "Simulación excluida" : "Excluida";
    fila(nombreCorrida(r), r.usar === false ? null : elegidos["bold" + i], estado);
  });
  for (const [rol, nombre] of Object.entries({ dwi: "Difusión", lesion: "Lesión", flair: "FLAIR", bold_inverso: "Fase invertida" }))
    if (elegidos[rol]?.length) fila(nombre, elegidos[rol]);
}
$("volverParadigmas").onclick = () => parent.document.getElementById("irParadigmas").click();
async function api(ruta, opt = {}) {
  if (!salud) throw new Error("Conecta el servidor para continuar.");
  const bytes = opt.body instanceof Blob ? opt.body.size : new Blob([opt.body || ""]).size;
  const r = await fetch(ruta, { ...opt, cache: "no-store", headers: { "X-Bytes": String(bytes) } });
  if (!r.ok) {
    const info = await r.json().catch(() => ({}));
    throw new Error(info.error || "Error del servidor.");
  }
  return r;
}
$("bConectar").onclick = async () => {
  if (ocupado || conectando || salud) return;
  conectando = true;
  controlesServidor();
  $("srvNota").textContent = "Conectando…";
  try {
    const estado = await puente.conectar($("srvUrl").value, $("srvClave").value);
    if (estado.error) { $("srvNota").textContent = estado.error; return; }
    salud = estado.salud;
    $("bPersonal").hidden = true;
    $("srvUrl").value = estado.origen;
    localStorage.setItem("direccion_analisis", estado.origen);
    $("srvEstado").className = "ok";
    $("srvEstado").textContent = "Servidor conectado"; $("servidor").open = false;
    $("srvNota").textContent = salud.ocupado ? "Servidor ocupado" : "Disponible";
  } catch { $("srvNota").textContent = "No se pudo conectar."; }
  finally { $("srvClave").value = ""; conectando = false; revisar(); }
};
$("bDesconectar").onclick = async () => {
  if (ocupado) return;
  await puente.desconectar();
  if (await parent.estadoSpark) {
    const estado = { error:"Spark desconectada" };
    parent.estadoSpark = Promise.resolve(estado);
    parent.document.getElementById("protocolo").contentWindow?.estadoPersonal?.(estado);
    $("bPersonal").hidden = false;
    $("srvUrl").value = localStorage.getItem("direccion_analisis") || "";
  }
  salud = null;
  $("srvEstado").className = "no";
  $("srvEstado").textContent = "Sin conexión";
  $("srvNota").textContent = "";
  $("fin").hidden = true;
  caso = null; $("servidor").open = true;
  revisar();
};
$("srvClave").addEventListener("keydown", e => { if (e.key === "Enter") $("bConectar").click(); });

async function estadoInicial(promesa) {
  conectando = true;
  controlesServidor();
  try {
    const estado = await promesa;
    if (!estado) return;
    $("bPersonal").hidden = !!estado.salud;
    $("srvAyuda").textContent = "La Spark reconoce este equipo por Tailscale. También puedes usar otro servidor con su clave.";
    if (estado.error) {
      $("srvNota").textContent = "No responde. Revisa que Tailscale esté encendido y que este equipo ya esté vinculado.";
      return;
    }
    salud = estado.salud;
    $("srvUrl").value = estado.origen;
    $("srvEstado").className = "ok";
    $("srvEstado").textContent = "Spark conectada";
    $("srvNota").textContent = salud.ocupado ? "Servidor ocupado" : "Equipo vinculado";
  } finally { conectando = false; $("servidor").open = !salud; revisar(); }
}
$("bPersonal").onclick = () => estadoInicial(parent.conectarSpark());
window.addEventListener("load", () => estadoInicial(parent.estadoSpark));

// La consola coloca las nuevas corridas delante de las anteriores. Conservar por fecha
// la asociación de cada BOLD y cada registro fisiológico con su corrida original.
function actualizarCorridas() {
  if (ocupado) { actualizarAlTerminar = true; return; }
  const nuevas = JSON.parse(localStorage.getItem(CLAVE_CORRIDAS) || "[]");
  if (!corridas.length && !$("etiqueta").value && nuevas[0]?.sujeto)
    $("etiqueta").value = nuevas[0].sujeto.replace(/[^A-Za-z0-9-]/g, "").slice(0, 24);
  const anteriores = new Map(corridas.map((r, i) => [r.fecha, i]));
  const archivos = { ...elegidos };
  for (const k of Object.keys(elegidos)) if (/^(bold|physlog)\d+$/.test(k)) delete elegidos[k];
  nuevas.forEach((r, i) => {
    const j = anteriores.get(r.fecha);
    for (const tipo of ["bold", "physlog"])
      if (j !== undefined && archivos[tipo + j]) elegidos[tipo + i] = archivos[tipo + j];
    if (r.usar === undefined && (r.simulada || r.abortado || r.paradigma?.startsWith("ensayo_") ||
        r.paradigma?.startsWith("propio_ensayo_") || (r.sujeto && r.sujeto !== $("etiqueta").value))) r.usar = false;
  });
  corridas.splice(0, corridas.length, ...nuevas);
  pintarCorridas();
}
function limpiarCorridas() {
  const quedan = corridas.filter(r => r.usar !== false);
  if (ocupado || quedan.length === corridas.length || !confirm("¿Quitar los registros no seleccionados de la lista de este equipo?")) return;
  localStorage.setItem(CLAVE_CORRIDAS, JSON.stringify(quedan));
  actualizarCorridas();
}
window.alMostrar = actualizarCorridas;
window.addEventListener("storage", e => { if (e.key === CLAVE_CORRIDAS) actualizarCorridas(); });
window.addEventListener("load", actualizarCorridas);

// Botón «Actualizar» de la consola. Aparece sólo si la Spark tiene una versión más nueva; nada se instala sin pulsarlo.
(() => {
  const p = window.proyeccion, b = $("bActualizar"), linea = $("versionApp"), buscar = $("bBuscarVersion");
  let e = null;
  const enCorrida = () => corriendo || (conectada && ultimoEstado?.estado === "armado");
  function pintar(nuevo) {
    e = nuevo;
    b.hidden = !["nueva", "bajando", "lista", "error", "reinstalar"].includes(e.fase);
    b.disabled = e.fase === "bajando";
    b.textContent = { bajando: `Descargando ${e.avance} %`, lista: "Reiniciar y actualizar", error: "Reintentar la actualización" }[e.fase] || "Actualizar";
    b.title = e.nueva ? `Versión ${e.nueva}. ${e.notas}` : "";
    linea.textContent = `Versión ${e.version}. ` + ({ nueva: `Hay una nueva, la ${e.nueva}: ${e.notas}`, bajando: `Bajando la ${e.nueva}.`, lista: `La ${e.nueva} está lista.`,
      error: "La descarga no se completó. La app sigue igual que antes.", "sin-respuesta": "La Spark no respondió. Revisa Tailscale.",
      reinstalar: `La ${e.nueva} necesita que instales la app otra vez.` }[e.fase] || (e.vinculada ? "Es la más reciente." : ""));
    buscar.hidden = !e.vinculada;
  }
  async function impedimento() {
    if (enCorrida()) return "Termina o detén la corrida antes de actualizar.";
    if (await p.pacienteAbierto()) return "Cierra la pantalla del paciente antes de actualizar.";
    if ($("postproceso").contentWindow?.analisisEnCurso?.()) return "Espera a que termine el análisis antes de actualizar.";
    return "";
  }
  async function actualizar() {
    if (!e || b.disabled) return;
    let no = await impedimento();
    if (no) return alert(no);
    if (e.fase === "reinstalar") return alert(`La versión ${e.nueva} cambia el arranque de la app. Descárgala e instálala otra vez; tus paradigmas y protocolos se conservan.`);
    if (!await p.bajarVersion()) return;
    // Mientras bajaba se pudo seguir trabajando: se vuelve a revisar antes de cerrar.
    no = await impedimento();
    if (no) return alert("La actualización ya está lista. " + no);
    if ($("protocolo").contentWindow?.revisionAbierta?.() && !confirm("La app se va a reiniciar y se cierra la revisión de la RM previa que tienes abierta. ¿Actualizar ahora?")) return;
    await guardarPendiente();
    b.disabled = true; b.textContent = "Reiniciando…";
    p.reiniciar();
  }
  b.onclick = () => { b.blur(); actualizar(); };
  buscar.onclick = async () => { buscar.disabled = true; linea.textContent = "Buscando…"; pintar(await p.buscarVersion()); buscar.disabled = false; };
  p.alVersion(pintar);
  p.alPedirActualizar(actualizar);
  // Esta consulta también le confirma al arranque que la versión abrió bien.
  p.version().then(estado => {
    pintar(estado);
    if (!estado.estrenada) return;
    linea.textContent = `Versión ${estado.version}. ${estado.estrenada}`;
    const aviso = $("guardado"), texto = `Actualizada a la ${estado.version}`;
    aviso.textContent = texto; setTimeout(() => { if (aviso.textContent === texto) aviso.textContent = ""; }, 12000);
  });
})();

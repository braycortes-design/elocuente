// Adaptador de la ventana de paciente para la consola de escritorio.
(() => {
  const api = window.proyeccion;
  document.documentElement.classList.toggle("mac", api.mac);
  const destino = $("destino");
  const aviso = mensaje => { $("infoPantalla").textContent = mensaje; };
  async function actualizar() {
    const monitores = await api.pantallas();
    const externos = monitores.filter(m => !m.mia).sort((a, b) => a.interna - b.interna);
    const elegido = destino.value;
    destino.replaceChildren();
    for (const m of externos) {
      const nombre = m.nombre || "Pantalla " + (destino.length + 1);
      destino.add(new Option(nombre + " · " + m.ancho + " × " + m.alto, String(m.id)));
    }
    if (externos.some(m => String(m.id) === elegido)) destino.value = elegido;
    $("seleccion").hidden = !externos.length;
    $("bProyectar").disabled = !externos.length;
    $("bProyectar").hidden = !externos.length;
    aviso(externos.length ? "" : "Para proyectar, conecta el segundo monitor y extiende el escritorio.");
    pintarConexion();
  }
  hayProyector = () => !!destino.options.length;
  // La pantalla completa la pone el sistema, no la página: hay que decírselo a la ventana del paciente.
  let activa = false;
  const contar = () => enviar({ t: "proyectada", valor: activa });
  api.alProyectar(e => {
    activa = e.activa; contar();
    if (e.motivo === "desconectado") aviso("Se desconectó el proyector. La tarea sigue en una ventana de este monitor. Reconéctalo y pulsa «Proyectar».");
  });
  addEventListener("message", e => { if (e.source === pac && e.data?.t === "lista") contar(); });
  api.alCambiar(actualizar);
  actualizar();

  function ventana() {
    if (!pac || pac.closed) {
      pac = window.open("paciente.html", "pf_paciente", "popup,width=1024,height=640");
    }
    if (!pac) { aviso("No se pudo abrir la pantalla del paciente."); return false; }
    pac.focus();
    return true;
  }

  async function proyectar(id) {
    const ok = await api.proyectar(id);
    if (!ok) aviso("Comprueba el monitor elegido. Sal de pantalla completa con Esc y vuelve a proyectar o arrastra la ventana al proyector.");
    else aviso("");
  }
  $("bAbrir").onclick = ventana;
  $("bCompleta").onclick = () => proyectar(null);
  $("bProyectar").onclick = () => {
    if (!destino.value) return;
    const id = Number(destino.value);
    if (pac && !pac.closed) return proyectar(id);
    if (!ventana()) return;
    const abierta = pac;
    // La ventana hija anuncia que ya instaló su receptor de mensajes.
    function lista(e) {
      if (e.source !== abierta || e.data?.t !== "lista") return;
      removeEventListener("message", lista);
      proyectar(id);
    }
    addEventListener("message", lista);
    setTimeout(() => removeEventListener("message", lista), 10000);
  };
})();

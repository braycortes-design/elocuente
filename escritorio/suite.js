// Mantiene activa la consola y el vínculo con el paciente al consultar los otros módulos.
(() => {
  // Ninguna serie se transmite al arrancar. Sólo se pide el estado del nodo emparejado.
  window.conectarSpark = () => {
    window.estadoSpark = window.proyeccion.personal().catch(() => ({ error:"Comprueba Tailscale." }));
    window.estadoSpark.then(estado => {
      if (estado) $("protocolo").contentWindow?.estadoPersonal?.(estado);
    });
    return window.estadoSpark;
  };
  window.conectarSpark();
  const modulos = { protocolo: "copiloto.html", postproceso: "analisis.html" };
  const navegacion = document.querySelector("header nav");
  const enCurso = () => corriendo || (conectada && ultimoEstado?.estado === "armado");
  function mostrar(nombre) {
    if (nombre !== "paradigmas" && enCurso()) {
      alert("Termina o detén la corrida antes de cambiar de sección.");
      return;
    }
    const guardado = guardarPendiente(); // Planear lee los paradigmas propios del disco
    for (const [id, archivo] of Object.entries(modulos)) {
      const marco = $(id);
      marco.hidden = nombre !== id;
      if (!marco.hidden) {
        if (!marco.hasAttribute("src")) marco.src = archivo;
        else guardado.then(() => marco.contentWindow.alMostrar?.());
      } else if (marco.hasAttribute("src")) marco.contentWindow.alOcultar?.();
    }
    $("paradigmas").hidden = nombre !== "paradigmas";
    for (const b of navegacion.querySelectorAll("button")) {
      if (b.dataset.vista === nombre) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
    if (nombre === "paradigmas") window.focus();
  }
  navegacion.addEventListener("click", e => {
    const b = e.target.closest("[data-vista]");
    if (b) { mostrar(b.dataset.vista); if (b.dataset.vista === "paradigmas") irModo("sesion"); if (e.detail) b.blur(); }
  });
  // «Paradigmas» y «Ajustes» son de la sesión: desde otra sección primero se vuelve a ella.
  for (const id of ["irEditor", "irAjustes"]) $(id).addEventListener("click", e => {
    if (!$("paradigmas").hidden) return;
    e.stopImmediatePropagation(); mostrar("paradigmas"); irModo(id === "irEditor" ? "editor" : "ajustes");
  }, true);
  $("descargas").addEventListener("click", e => {
    if (e.target.id === "abrirPost") mostrar("postproceso");
  });
  // Sin teclas de control de la consola cuando se edita el protocolo o el caso.
  window.addEventListener("keydown", e => {
    if ($("paradigmas").hidden) e.stopImmediatePropagation();
  }, true);

  window.cargarDesdeProtocolo = async (id, tr) => {
    if ($("protocolo").hidden || enCurso()) return false;
    if (!Number.isFinite(tr) || tr <= 0) return false;
    const guardados = await Almacen.todos();
    if (enCurso() || $("protocolo").hidden) return false;
    const par = base().find(p => p.id === id) || guardados.find(p => p.id === id);
    if (!par) return false;
    // Un ensayo o una rutina pueden traer varios paradigmas guardados desde Planear.
    for (const g of guardados) if (!propios.some(p => p.id === g.id)) propios.push(g);
    clearTimeout(tCargar);
    ponerAjustes({ tr });
    localStorage.setItem(CLAVE_AJUSTES, JSON.stringify(leerAjustes()));
    seleccionarParadigma(id);
    cambiarPestana("tabla");
    mostrar("paradigmas"); irModo("sesion");
    for (const panel of $("paradigmas").children) panel.scrollTop = 0;
    return true;
  };
})();

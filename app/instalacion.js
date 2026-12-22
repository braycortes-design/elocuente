// Instalación opcional. No almacena páginas, series ni paradigmas en un service worker.
(() => {
  "use strict";
  const boton = document.getElementById("bInstalarApp");
  const estado = document.getElementById("estadoInstalacion");
  if (!boton || !estado) return;
  const standalone = window.matchMedia("(display-mode: standalone)");
  let solicitud = null;

  function actualizar() {
    const instalada = standalone.matches || navigator.standalone === true;
    boton.hidden = instalada || !solicitud;
    if (instalada) estado.textContent = "Elocuente está abierta como aplicación.";
    else if (!window.isSecureContext) estado.textContent = "Abre la consola por HTTPS o desde localhost para instalarla.";
  }

  window.addEventListener("beforeinstallprompt", (evento) => {
    evento.preventDefault();
    solicitud = evento;
    actualizar();
  });
  boton.addEventListener("click", async () => {
    if (!solicitud) return;
    const evento = solicitud;
    solicitud = null;
    boton.hidden = true;
    try {
      await evento.prompt();
      const eleccion = await evento.userChoice;
      estado.textContent = eleccion.outcome === "accepted"
        ? "Solicitud aceptada. Completa la instalación en el navegador."
        : "Puedes seguir usando la consola en el navegador.";
    } catch (_) {
      estado.textContent = "Usa la opción de instalar del menú del navegador.";
    }
  });
  window.addEventListener("appinstalled", () => {
    solicitud = null;
    boton.hidden = true;
    estado.textContent = "Elocuente instalada. Ábrela desde el escritorio o el menú de aplicaciones.";
  });
  standalone.addEventListener("change", actualizar);
  const color = document.querySelector('meta[name="theme-color"]');
  const actualizarColor = () => { if (color && window.Tema) color.content = Tema.css("--panel", "#101417"); };
  if (window.Tema) Tema.alCambiar(actualizarColor);
  actualizarColor();
  actualizar();
})();

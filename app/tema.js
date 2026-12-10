// Tema oscuro/claro compartido. Se carga en <head> para que la página no destelle en claro al abrir.
window.Tema = (function () {
  const CLAVE = "pf_tema";
  let tema = "oscuro";
  try { tema = localStorage.getItem(CLAVE) || "oscuro"; } catch (e) { /* sin almacenamiento */ }
  const aplicar = () => { if (tema === "claro") document.documentElement.dataset.tema = "claro"; else delete document.documentElement.dataset.tema; };
  aplicar();
  const oyentes = [];
  function alternar() {
    tema = tema === "claro" ? "oscuro" : "claro";
    try { localStorage.setItem(CLAVE, tema); } catch (e) { /* nada */ }
    aplicar(); oyentes.forEach((f) => f(tema));
  }
  // Un botón con class="tema" alterna; su texto dice a qué tema pasa.
  function boton(b) {
    const pintar = () => (b.textContent = tema === "claro" ? "Modo oscuro" : "Modo claro");
    pintar(); b.addEventListener("click", () => { alternar(); pintar(); });
  }
  // Otras pestañas de la app cambian a la vez.
  window.addEventListener("storage", (e) => { if (e.key === CLAVE && e.newValue) { tema = e.newValue; aplicar(); oyentes.forEach((f) => f(tema)); } });
  const css = (nombre, defecto) => (getComputedStyle(document.documentElement).getPropertyValue(nombre).trim() || defecto);
  return { actual: () => tema, alternar, boton, alCambiar: (f) => oyentes.push(f), css };
})();

// Sólo en la consola de escritorio. El reloj de los estímulos vive en otra ventana.
(() => {
  const portada = document.getElementById("splash");
  if (!portada) return;
  try {
    if (sessionStorage.getItem("pf_splash")) { portada.remove(); return; }
    sessionStorage.setItem("pf_splash", "1");
  } catch { /* El arranque también funciona sin almacenamiento. */ }

  const quitar = () => {
    clearTimeout(limite);
    removeEventListener("keydown", omitir, true);
    portada.remove();
  };
  function omitir(e) {
    if (!portada.isConnected) return quitar(); // sin portada a la vista no se gasta ninguna tecla
    if (e.metaKey || e.altKey || e.ctrlKey || e.repeat) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    quitar();
  }
  const limite = setTimeout(quitar, 3850);
  portada.addEventListener("animationend", e => { if (e.target === portada) quitar(); });
  portada.addEventListener("click", quitar);
  addEventListener("keydown", omitir, true);

  // Dos haces dibujados con curvas cúbicas. El pulso sigue las mismas fibras.
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 1440 900");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.classList.add("fibras");
  for (let i = 0; i < 58; i++) {
    const t = i / 57, u = Math.sin(t * Math.PI);
    const d = "M -80 " + (570 + t * 385) +
      " C " + (240 + t * 180) + " " + (620 + t * 320) +
      " " + (240 - u * 95) + " " + (1030 - t * 730) +
      " " + (725 - t * 215) + " 1030" +
      " M " + (820 + 490 * t) + " -130" +
      " C " + (1320 + t * 75) + " " + (125 + 120 * u) +
      " " + (900 + 360 * t) + " " + (345 - t * 340) +
      " 1570 " + (370 - t * 275);
    const linea = document.createElementNS(svg.namespaceURI, "path");
    linea.setAttribute("d", d);
    linea.setAttribute("stroke-opacity", (0.12 + 0.33 * u).toFixed(3));
    svg.append(linea);
    if (i === 19 || i === 36) {
      const pulso = linea.cloneNode();
      pulso.classList.add("impulso");
      pulso.style.animationDelay = i === 19 ? "0s" : ".38s";
      svg.append(pulso);
    }
  }
  portada.prepend(svg);
  const firma = portada.querySelector(".sp-firma");
  firma.querySelector("span").textContent = "by RadCortex";
  firma.prepend(firma.querySelector(".rc"));
})();

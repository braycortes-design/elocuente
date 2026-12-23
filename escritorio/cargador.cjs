"use strict";
// Arranque fijo de la app instalada: abre la versión más nueva que haya bajado de la Spark, o la que vino con la app.
const { app } = require("electron");
const path = require("node:path");
const paquetes = require("./paquetes.cjs");

// Antes de elegir: una segunda apertura no debe contar como otro intento de arranque.
if (!app.requestSingleInstanceLock()) app.quit();
else {
  const dir = path.join(app.getPath("userData"), "actualizaciones");
  globalThis.elocuenteCargador = paquetes.CARGADOR;
  let nueva = null;
  try { nueva = paquetes.elegir(dir, require("./package.json").version); } catch { /* sin certificado o sin permisos: la incluida */ }
  if (!nueva) require("./principal.cjs");
  else {
    try { require(path.join(nueva.ruta, "principal.cjs")); }
    catch (error) {
      console.error(error);
      paquetes.descartar(dir, nueva.version);
      app.relaunch(); app.exit(1);
    }
  }
}

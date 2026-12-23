"use strict";
// Versiones de Elocuente que llegan después de instalar la app. Cada una es un solo archivo .asar en la carpeta de datos
// del usuario, con una ficha firmada por la Spark. La app instalada nunca se modifica: así macOS y Windows no la bloquean,
// y siempre hay una versión a la cual volver.
const fs = require("original-fs"); // el de Electron trata los .asar como carpetas
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { createHash, verify, X509Certificate } = require("node:crypto");

// Sube sólo si una versión nueva necesita otro arranque u otro Electron: entonces hay que instalar la app otra vez.
const CARGADOR = 1;
const PREFIJO = "elocuente-paquete-1\n";
const INTENTOS = 2, TOPE = 200e6;
const VERSION = /^\d{1,4}\.\d{1,4}\.\d{1,4}$/;

function mayor(a, b) {
  const x = a.split(".").map(Number), y = b.split(".").map(Number);
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] > y[i];
  return false;
}
const archivo = (dir, v) => path.join(dir, `elocuente-${v}.asar`);
const ficha = (dir, v) => path.join(dir, `elocuente-${v}.json`);

/** Los datos de la ficha si la firmó la Spark de este equipo; si no, null. */
function abrirFicha(texto, pem = readFileSync(path.join(__dirname, "servidor.pem"))) {
  try {
    const { datos, firma } = JSON.parse(texto);
    if (!verify("sha256", Buffer.from(PREFIJO + datos), new X509Certificate(pem).publicKey, Buffer.from(firma, "base64"))) return null;
    const m = JSON.parse(datos);
    return VERSION.test(m.version) && /^[0-9a-f]{64}$/.test(m.sha256) && Number.isSafeInteger(m.bytes) && m.bytes > 0 && m.bytes < TOPE &&
      Number.isSafeInteger(m.cargador) && typeof m.notas === "string" ? m : null;
  } catch { return null; }
}
const huella = ruta => createHash("sha256").update(fs.readFileSync(ruta)).digest("hex");

function leerEstado(dir) {
  let e = {};
  try { e = JSON.parse(fs.readFileSync(path.join(dir, "estado.json"), "utf8")) || {}; } catch { /* primera vez */ }
  return { buenas: Array.isArray(e.buenas) ? e.buenas : [], malas: Array.isArray(e.malas) ? e.malas : [], intentos: Object(e.intentos) };
}
function escribir(ruta, texto) {
  fs.writeFileSync(ruta + ".nuevo", texto, { mode: 0o600 });
  fs.renameSync(ruta + ".nuevo", ruta);
}
const guardarEstado = (dir, e) => escribir(path.join(dir, "estado.json"), JSON.stringify(e));
function instaladas(dir) {
  try { return fs.readdirSync(dir).map(n => /^elocuente-([\d.]+)\.json$/.exec(n)?.[1]).filter(v => v && VERSION.test(v)); }
  catch { return []; }
}

/** La versión más nueva que se puede abrir, o null si toca la que vino con la app. */
function elegir(dir, propia) {
  const e = leerEstado(dir);
  for (const v of instaladas(dir).filter(x => mayor(x, propia) && !e.malas.includes(x)).sort((a, b) => mayor(a, b) ? -1 : 1)) {
    let m = null;
    try {
      m = abrirFicha(fs.readFileSync(ficha(dir, v), "utf8"));
      if (m && (m.version !== v || m.cargador > CARGADOR || huella(archivo(dir, v)) !== m.sha256)) m = null;
    } catch { m = null; }
    if (!m) continue;
    if (!e.buenas.includes(v)) {
      // Todavía no se comprueba que abra. Si se quedó a medias dos veces, se vuelve a la anterior.
      const n = Number(e.intentos[v]) || 0;
      if (n >= INTENTOS) { descartar(dir, v); continue; }
      e.intentos[v] = n + 1; guardarEstado(dir, e);
    }
    return { version: v, ruta: archivo(dir, v) };
  }
  return null;
}

function descartar(dir, v) {
  const e = leerEstado(dir);
  if (!e.malas.includes(v)) e.malas.push(v);
  delete e.intentos[v]; guardarEstado(dir, e);
}

/** La consola ya abrió con esta versión: se borran las anteriores. Devuelve true la primera vez que abre una bajada. */
function confirmar(dir, v) {
  for (const otra of instaladas(dir)) if (mayor(v, otra)) for (const r of [ficha(dir, otra), archivo(dir, otra)]) fs.rmSync(r, { force: true });
  const e = leerEstado(dir);
  if (e.buenas.includes(v) || !fs.existsSync(ficha(dir, v))) return false;
  e.buenas = [v]; delete e.intentos[v]; guardarEstado(dir, e);
  return true;
}

/** Guarda el paquete ya descargado y su ficha. La ficha va al final: sin ella, el archivo no cuenta. */
function instalar(dir, m, texto, parcial) {
  if (fs.statSync(parcial).size !== m.bytes || huella(parcial) !== m.sha256) throw new Error("Paquete incompleto");
  fs.renameSync(parcial, archivo(dir, m.version));
  escribir(ficha(dir, m.version), texto);
}

module.exports = { CARGADOR, mayor, abrirFicha, leerEstado, elegir, descartar, confirmar, instalar };

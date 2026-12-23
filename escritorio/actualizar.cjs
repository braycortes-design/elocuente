"use strict";
// Pregunta a la Spark vinculada si hay una versión nueva y la baja cuando el usuario lo pide. Nada se instala solo.
const fs = require("original-fs");
const path = require("node:path");
const paquetes = require("./paquetes.cjs");
const { deLaSpark } = require("./analisis.cjs");

const CADA = 5 * 60e3, MINIMO = 60e3;

function crear({ dir, version, ocupada, avisar }) {
  let estado = { version, fase: "al-dia", nueva: null, notas: "", avance: 0 }, ficha = null, ultima = 0, buscando = null;
  const poner = cambios => { estado = { ...estado, ...cambios }; avisar(estado); return estado; };

  /** Consulta la versión publicada. Con la pantalla del paciente abierta no se usa la red. */
  function buscar(manual = false) {
    if (!deLaSpark || ["bajando", "lista"].includes(estado.fase) || ocupada() || (!manual && Date.now() - ultima < MINIMO)) return Promise.resolve(estado);
    return buscando ??= (async () => {
      try {
        const r = await deLaSpark("/api/version");
        if (r.status === 404) { ultima = Date.now(); await r.body?.cancel(); return poner({ fase: "al-dia", nueva: null }); }
        if (!r.ok) throw new Error();
        const texto = await r.text(), m = paquetes.abrirFicha(texto);
        if (!m) throw new Error();
        ultima = Date.now();
        if (!paquetes.mayor(m.version, version) || paquetes.leerEstado(dir).malas.includes(m.version)) return poner({ fase: "al-dia", nueva: null });
        ficha = { m, texto };
        return poner({ fase: m.cargador > (globalThis.elocuenteCargador || 0) ? "reinstalar" : "nueva", nueva: m.version, notas: m.notas });
      } catch {
        if (manual) poner({ fase: estado.nueva ? estado.fase : "sin-respuesta" });
        return estado;
      } finally { buscando = null; }
    })();
  }

  /** Baja y comprueba el paquete. Devuelve true cuando sólo falta reiniciar. */
  async function bajar() {
    if (estado.fase === "lista") return true;
    if (!ficha || !["nueva", "error"].includes(estado.fase) || ocupada()) return false;
    const { m, texto } = ficha, parcial = path.join(dir, "descarga.parcial");
    poner({ fase: "bajando", avance: 0 });
    let salida = null;
    try {
      fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
      const r = await deLaSpark("/api/version/" + m.version);
      if (!r.ok) throw new Error();
      salida = fs.createWriteStream(parcial, { mode: 0o600 });
      let van = 0, dicho = 0;
      for await (const trozo of r.body) {
        van += trozo.length;
        if (van > m.bytes) throw new Error("De más");
        if (!salida.write(trozo)) await new Promise((ok, mal) => { salida.once("drain", ok); salida.once("error", mal); });
        const avance = Math.floor(van / m.bytes * 100);
        if (avance >= dicho + 2) { dicho = avance; poner({ avance }); }
      }
      await new Promise((ok, mal) => { salida.once("error", mal); salida.end(ok); });
      paquetes.instalar(dir, m, texto, parcial);
      poner({ fase: "lista", avance: 100 });
      return true;
    } catch {
      salida?.destroy(); fs.rmSync(parcial, { force: true });
      poner({ fase: "error" });
      return false;
    }
  }

  const reloj = deLaSpark && setInterval(() => buscar(), CADA);
  return { buscar, bajar, estado: () => estado, parar: () => clearInterval(reloj) };
}
module.exports = { crear };

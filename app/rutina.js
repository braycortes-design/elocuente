// La rutina: las tareas de un caso, en orden, para correrlas una tras otra en Paradigmas.
// Se guarda sólo la lista; los paradigmas viven en la biblioteca o en «Mis paradigmas».
window.Rutina = (function () {
  const CLAVE = "pf_rutina", FORMATO = "elocuente-rutina-1";
  function leer() {
    try { const r = JSON.parse(localStorage.getItem(CLAVE)); return r && Array.isArray(r.tareas) && r.tareas.length ? r : null; } catch (e) { return null; }
  }
  const guardar = (r) => localStorage.setItem(CLAVE, JSON.stringify(r));
  const cerrar = () => localStorage.removeItem(CLAVE);

  function desdePlan(plan, nombre) {
    return { nombre: nombre || "Rutina del caso", equipo: plan.equipo.nombre, tr: plan.equipo.tr, avance: {},
      tareas: plan.fmri.filter((f) => !f.omitida).map((f) => ({ id: f.id, nombre: f.par.nombre, corridas: f.corridas })) };
  }

  // ---------- avance, por participante ----------
  const llave = (sujeto) => String(sujeto || "");
  const hechas = (r, id, sujeto) => r.avance?.[llave(sujeto)]?.[id] || 0;
  const siguiente = (r, sujeto) => r.tareas.find((t) => hechas(r, t.id, sujeto) < t.corridas) || null;
  const ensayada = (r, id, sujeto) => !!r.ensayos?.[llave(sujeto)]?.[id];
  // Anota la corrida que terminó y devuelve la tarea que sigue. Una corrida simulada no cuenta como hecha.
  function anotar(id, sujeto, simulada) {
    const r = leer(), i = r ? r.tareas.findIndex((t) => t.id === id) : -1; if (i < 0) return null;
    const campo = simulada ? "ensayos" : "avance", a = ((r[campo] ||= {})[llave(sujeto)] ||= {}); a[id] = (a[id] || 0) + 1;
    guardar(r); return { sigue: simulada ? r.tareas[i + 1] || null : siguiente(r, sujeto) };
  }
  function reiniciar(sujeto) {
    const r = leer(); if (!r) return;
    for (const c of ["avance", "ensayos"]) delete (r[c] || {})[llave(sujeto)];
    guardar(r);
  }
  // Antes de cambiar de rutina: avisa si la actual va a medias con este participante.
  function cambiable(sujeto) {
    const r = leer(); if (!r) return true;
    const n = r.tareas.filter((t) => hechas(r, t.id, sujeto) > 0).length;
    return !n || !siguiente(r, sujeto) || confirm(`«${r.nombre}» va a medias. ¿Cambiarla por otra rutina?`);
  }

  // ---------- archivos ----------
  // Un archivo ajeno no puede meter regiones que no existen ni listas que no lo sean.
  function sanear(p) {
    if (p.clinico === undefined) return p;
    const c = p.clinico && typeof p.clinico === "object" ? p.clinico : {}, lista = (v) => (Array.isArray(v) ? v.filter((x) => typeof x === "string") : []);
    return { ...p, clinico: { ...c, regiones: lista(c.regiones).filter((r) => Object.hasOwn(Copiloto.REGIONES, r)), ...(c.requiere === undefined ? {} : { requiere: lista(c.requiere) }) } };
  }
  // Dos paradigmas son el mismo si coinciden en todo menos en su identificador, sin importar el orden de los campos.
  const sinId = (p) => { const { id, creado, base, ...x } = p; return JSON.stringify(x, (k, v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v)); };
  /** Lee un archivo de paradigma, de rutina o un plan de Prequirúrgico. Lanza un Error con lo que falta. */
  function abrir(texto, biblioteca, propios, nuevoId) {
    let o; try { o = JSON.parse(texto); } catch (e) { throw new Error("El archivo está dañado o no es de Elocuente."); }
    if (Array.isArray(o?.secuencia)) {
      const mal = PF.validar(o); if (mal.length) throw new Error(mal.join("\n"));
      return { paradigma: sanear(o) };
    }
    if (!Array.isArray(o?.fmri)) throw new Error("Aquí se abren paradigmas y rutinas de Elocuente. Este archivo no es ninguno de los dos.");
    if (!o.fmri.length) throw new Error("La rutina no tiene ninguna tarea de fMRI. Marca regiones en Prequirúrgico y vuelve a guardarla.");
    const nuevos = [], tareas = [], fallas = [];
    for (const f of o.fmri) {
      const nombre = String(f?.nombre || f?.id || "Tarea");
      let p = biblioteca.find((x) => x.id === f?.id);
      if (!p && f?.paradigma) {
        const mal = PF.validar(f.paradigma);
        if (mal.length) { fallas.push(`«${nombre}»: ${mal[0]}`); continue; }
        const nuevo = sanear(f.paradigma);
        p = [...propios, ...nuevos].find((x) => sinId(x) === sinId(nuevo)); // ya lo tenías
        if (!p) { p = { ...nuevo, id: nuevoId(), creado: Date.now() + nuevos.length }; nuevos.push(p); }
      }
      if (!p) p = propios.find((x) => x.id === f?.id);
      if (!p) { fallas.push(`«${nombre}» no viene en el archivo ni está en este equipo.`); continue; }
      if (tareas.some((t) => t.id === p.id)) continue;
      tareas.push({ id: p.id, nombre: p.nombre, corridas: Math.min(4, Math.max(1, Math.round(f.corridas) || 1)) });
    }
    if (fallas.length) throw new Error(fallas.join("\n"));
    const tr = Number(o.tr ?? o.fmri[0].tr);
    return { nuevos, rutina: { nombre: String(o.nombre || "Rutina importada").slice(0, 80), equipo: String(o.equipo || o.procesamiento?.equipo || ""), tr: tr > 0 ? tr : null, avance: {}, tareas } };
  }

  return { FORMATO, leer, guardar, cerrar, desdePlan, hechas, ensayada, siguiente, anotar, reiniciar, cambiable, abrir };
})();

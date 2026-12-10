// Guardado de los paradigmas propios en IndexedDB (aguanta imágenes y audios; localStorage se queda corto).
window.Almacen = (function () {
  const DB = "paradigmas_fmri", TIENDA = "propios";
  let db = null;

  function abrir() {
    if (db) return Promise.resolve(db);
    return new Promise((ok, mal) => {
      const r = indexedDB.open(DB, 1);
      r.onupgradeneeded = () => r.result.createObjectStore(TIENDA, { keyPath: "id" });
      r.onsuccess = () => { db = r.result; ok(db); };
      r.onerror = () => mal(r.error);
    });
  }
  function tx(modo, fn) {
    return abrir().then((d) => new Promise((ok, mal) => {
      const t = d.transaction(TIENDA, modo), st = t.objectStore(TIENDA);
      const res = fn(st);
      t.oncomplete = () => ok(res && res.result !== undefined ? res.result : undefined);
      t.onerror = () => mal(t.error);
    }));
  }

  async function todos() {
    // Migra lo que hubiera quedado en localStorage de la versión anterior.
    const viejo = localStorage.getItem("pf_paradigmas_propios");
    if (viejo) {
      try { for (const p of JSON.parse(viejo)) await guardar(p); } catch (e) { /* nada */ }
      localStorage.removeItem("pf_paradigmas_propios");
    }
    const lista = await tx("readonly", (st) => st.getAll());
    return (lista || []).sort((a, b) => (a.creado || 0) - (b.creado || 0));
  }
  const guardar = (p) => tx("readwrite", (st) => st.put(p));
  const borrar = (id) => tx("readwrite", (st) => st.delete(id));

  return { todos, guardar, borrar };
})();

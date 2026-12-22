// Tiempos y parámetros del resonador, con su procedencia. Elocuente no se conecta al Philips: cada valor
// es un estimado, lo que se leyó en la consola, lo que escribió el usuario o lo que dice un DICOM o una ExamCard suya.
window.Equipo = (function () {
  const CLAVE = "pf_equipos";
  const FILAS = [
    ["tr", "TR del BOLD", "s"], ["arranque", "Arranque del BOLD", "s"], ["preparacion", "Pausa antes de cada corrida", "mmss"],
    ["localizador", "Localizador", "mmss"], ["t1", "T1 3D", "mmss"], ["dti", "Difusión", "mmss"], ["asl", "ASL", "mmss"], ["dsc", "Perfusión DSC", "mmss"], ["t1c", "T1 3D con contraste", "mmss"]
  ];
  const LIMITES = { tr: [0.3, 20], arranque: [0, 120], preparacion: [0, 1800] };
  const enRango = (k, v) => { const [a, b] = LIMITES[k] || [5, 3600]; return Number.isFinite(v) && v >= a && v <= b; };
  const todo = () => { try { return JSON.parse(localStorage.getItem(CLAVE)) || {}; } catch (e) { return {}; } };

  // El perfil de fábrica con lo que el usuario haya corregido encima.
  function perfil(id) {
    const f = Copiloto.EQUIPOS[id] || Copiloto.EQUIPOS.ingenia3, mio = todo()[id] || {};
    const eq = { ...f, bold: { ...f.bold }, tiempos: {} };
    for (const [k] of FILAS) {
      const m = mio[k];
      eq.tiempos[k] = m && enRango(k, m.valor) ? m : { ...(f.tiempos[k] || {}) };
    }
    eq.tr = eq.tiempos.tr.valor;
    if (eq.tr !== f.tr) eq.bold.tr = Math.round(eq.tr * 1000) + " ms";
    if (mio.bold) {
      Object.assign(eq.bold, mio.bold);
      if (!mio.bold.extra) eq.bold.extra = "Leído de un DICOM tuyo. El vóxel es el reconstruido y el número de dinámicas lo pone cada paradigma. Falta confirmar en la consola que «synch. ext. device» esté en sí.";
    }
    return eq;
  }
  function guardar(id, cambios) {
    const t = todo(); t[id] = { ...(t[id] || {}), ...cambios };
    localStorage.setItem(CLAVE, JSON.stringify(t));
  }
  function restablecer(id) { const t = todo(); delete t[id]; localStorage.setItem(CLAVE, JSON.stringify(t)); }
  const modificado = (id) => !!Object.keys(todo()[id] || {}).length;

  const origen = (x) => ({ estimado: "Estimado", consola: "Leído en la consola" + (x.nota ? ", " + x.nota : ""), manual: "Lo pusiste tú", dicom: "DICOM" + (x.nota ? ", " + x.nota : ""), examcard: "ExamCard" + (x.nota ? ", " + x.nota : "") }[x.origen] || "Estimado");
  // «4:30», «270» o «4.5 min» → segundos.
  function aSegundos(txt) {
    const s = String(txt).trim().replace(",", "."), m = /^(\d+):([0-5]?\d(?:\.\d+)?)$/.exec(s), n = /^(\d+(?:\.\d+)?)\s*min$/i.exec(s);
    return m ? +m[1] * 60 + +m[2] : n ? +n[1] * 60 : /^\d+(\.\d+)?$/.test(s) ? +s : NaN;
  }

  // ---------- cabeceras DICOM ----------
  // Sólo se buscan estas etiquetas. Ni nombre, ni expediente, ni fecha: lo demás se salta sin leerlo.
  const QUIERO = {
    "0002,0010": ["ts", "txt"], "0008,0008": ["imagen", "txt"], "0008,0060": ["modalidad", "txt"], "0008,1090": ["modelo", "txt"], "0008,103e": ["serie", "txt"],
    "0018,0010": ["contraste", "txt"], "0018,0020": ["tecnica", "txt"], "0018,0023": ["dimension", "txt"], "0018,0050": ["grosor", "num"], "0018,0080": ["tr", "num"], "0018,0081": ["te", "num"],
    "0018,0087": ["campo", "num"], "0018,1030": ["protocolo", "txt"], "0018,1314": ["angulo", "num"], "0018,9073": ["duracion", "fd"], "0018,9087": ["b", "fd"],
    "0020,000e": ["uid", "txt"], "0020,0105": ["temporales", "num"], "0028,0030": ["pixel", "txt"],
    "2001,1003": ["b2", "fl"], "2001,1018": ["cortes", "sl"], "2001,1081": ["dinamicas", "num"]
  };
  const LARGOS = new Set(["OB", "OD", "OF", "OL", "OV", "OW", "SQ", "SV", "UC", "UN", "UR", "UT", "UV"]);
  function cabecera(buf) {
    const v = new DataView(buf), N = buf.byteLength, lat = new TextDecoder("latin1");
    if (N < 140 || lat.decode(new Uint8Array(buf, 128, 4)) !== "DICM") return null;
    const d = {}, hondo = {}, pila = []; let p = 132, implicito = false, meta = true, completo = false;
    const hex = (n) => n.toString(16).padStart(4, "0");
    while (p + 8 <= N) {
      while (pila.length && pila[pila.length - 1].fin <= p) pila.pop();
      const g = v.getUint16(p, true), e = v.getUint16(p + 2, true);
      if (meta && g !== 2) { // el resto usa la sintaxis que declaró el grupo 2
        meta = false; const ts = (d.ts || "").replace(/\0/g, "").trim();
        if (ts === "1.2.840.10008.1.2") implicito = true;
        if (ts === "1.2.840.10008.1.2.2" || ts === "1.2.840.10008.1.2.1.99") return null; // big endian o comprimido entero
      }
      if (g === 0xfffe) { if (e === 0xe0dd) pila.pop(); p += 8; continue; }
      if (g === 0x7fe0) { completo = true; break; }
      const imp = !meta && (pila.length ? pila[pila.length - 1].implicito : implicito);
      let vr = "", n, c;
      if (imp) { n = v.getUint32(p + 4, true); c = p + 8; }
      else {
        vr = String.fromCharCode(v.getUint8(p + 4), v.getUint8(p + 5));
        if (!/^[A-Z]{2}$/.test(vr)) break;
        if (LARGOS.has(vr)) { if (p + 12 > N) break; n = v.getUint32(p + 8, true); c = p + 12; } else { n = v.getUint16(p + 6, true); c = p + 8; }
      }
      if (n === 0xffffffff) { pila.push({ fin: Infinity, implicito: imp || vr === "UN" }); p = c; continue; }
      if (vr === "SQ") { pila.push({ fin: c + n, implicito: imp }); p = c; continue; }
      const q = QUIERO[hex(g) + "," + hex(e)];
      if (q && c + n <= N && n) {
        const donde = pila.length ? hondo : d; let x;
        if (q[1] === "fd") x = n >= 8 ? v.getFloat64(c, true) : undefined;
        else if (q[1] === "fl") x = n >= 4 ? v.getFloat32(c, true) : undefined;
        else if (q[1] === "sl") x = n >= 4 ? v.getInt32(c, true) : undefined;
        else { x = lat.decode(new Uint8Array(buf, c, n)).replace(/\0/g, "").trim(); if (q[1] === "num") x = x === "" ? undefined : Number(x.split("\\")[0]); }
        if (x !== undefined && !(typeof x === "number" && !Number.isFinite(x)) && donde[q[0]] === undefined) donde[q[0]] = x;
      }
      if (g > 0x2005) { completo = true; break; }
      p = c + n;
    }
    return { ...hondo, ...d, completo: completo || p >= N && N < 32768 };
  }
  async function leerArchivo(f) {
    for (const tam of [32768, 262144, 2097152]) {
      const h = cabecera(await f.slice(0, tam).arrayBuffer());
      if (!h) return null;
      if (h.completo || f.size <= tam) return h;
    }
    return null;
  }
  // Una entrada por serie de RM adquirida. Las derivadas (mapas, capturas) no dicen nada de tiempos.
  async function leerDicom(archivos, avance = () => {}) {
    const lista = [...archivos].filter((f) => f.size > 140 && !/\.(nii|gz|json|txt|html?|png|jpe?g|zip|pdf|csv|tsv|exe|js|css)$/i.test(f.name));
    const series = new Map(); let i = 0, hechos = 0;
    async function trabajador() {
      while (i < lista.length) {
        const f = lista[i++]; let h = null;
        try { h = await leerArchivo(f); } catch (e) { /* archivo ilegible */ }
        if (++hechos % 50 === 0 || hechos === lista.length) avance(hechos, lista.length);
        if (!h || h.modalidad !== "MR" || !h.uid || !(h.tr > 0) || /^DERIVED/i.test(h.imagen || "")) continue;
        const s = series.get(h.uid);
        if (!s) series.set(h.uid, { ...h, archivos: 1, bmax: Math.max(h.b || 0, h.b2 || 0) });
        else { s.archivos++; s.bmax = Math.max(s.bmax, h.b || 0, h.b2 || 0); }
      }
    }
    await Promise.all(Array.from({ length: 8 }, trabajador));
    return [...series.values()].map((s) => ({
      nombre: s.serie || s.protocolo || "Sin nombre", modelo: s.modelo || "", campo: s.campo || null, tr: s.tr / 1000, te: s.te, angulo: s.angulo,
      pixel: (s.pixel || "").split("\\").map(Number).filter((n) => n > 0), grosor: s.grosor, cortes: s.cortes || null, din: s.dinamicas || s.temporales || 1,
      duracion: s.duracion > 0 ? s.duracion : null, tresD: s.dimension === "3D", contraste: !!s.contraste, gradiente: /GR/.test(s.tecnica || ""), bmax: s.bmax
    })).map((s) => ({ ...s, uso: proponer(s) })).sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
  }
  // ---------- ExamCard de Philips ----------
  // Es un SOAP. Cada secuencia lleva sus parámetros en un bloque binario: una tabla con nombre, tipo, cuántos
  // valores y dónde están, y después los valores. Los apuntadores se cuentan desde donde está escrito cada uno.
  function parametrosFicha(b64) {
    const bin = atob(b64.replace(/\s/g, "")), b = Uint8Array.from(bin, (c) => c.charCodeAt(0)), v = new DataView(b.buffer), lat = new TextDecoder("latin1");
    const texto = (o) => { let f = o; while (f < b.length && b[f]) f++; return lat.decode(b.subarray(o, f)); };
    const base = 24 + v.getInt32(24, true), n = v.getInt32(28, true), P = {};
    if (n < 1 || n > 5000 || base < 32 || base + n * 50 > b.length) throw new Error("bloque de parámetros desconocido");
    for (let i = 0; i < n; i++) {
      const o = base + 50 * i, tipo = v.getInt32(o + 34, true), cuantos = v.getInt32(o + 38, true), q = o + 46 + v.getInt32(o + 46, true);
      if (cuantos < 1 || q < 0 || q + (tipo === 2 ? 1 : 4) > b.length) continue;
      P[texto(o).slice(0, 34)] = tipo === 2 ? texto(q).trim() : tipo === 0 ? v.getFloat32(q, true) : v.getInt32(q, true); // con el primer valor basta
    }
    return P;
  }
  function leerFicha(xml) {
    const doc = new DOMParser().parseFromString(xml, "text/xml"), porId = new Map();
    for (const e of doc.querySelectorAll("[id]")) porId.set("#" + e.getAttribute("id"), e);
    const hijo = (e, k) => { const c = [...e.children].find((x) => x.localName === k); return c && c.hasAttribute("href") ? porId.get(c.getAttribute("href")) : c; };
    const dice = (e, k) => (hijo(e, k)?.textContent || "").trim(), todos = [...doc.getElementsByTagName("*")];
    const ficha = todos.find((e) => e.localName === "ExamCard");
    if (!ficha) throw new Error("no es una ExamCard");
    const seg = (t) => { const p = String(t || "").split(":").map(Number); return t && p.every(Number.isFinite) ? p.reduce((a, x) => a * 60 + x, 0) : null; };
    const campo = { 15: 1.5, 30: 3 }[(/(\d\d)$/.exec(dice(ficha, "mainSystemType")) || [])[1]] || null, series = new Map();
    for (const e of todos) {
      const caja = e.localName === "ScanProcedure" && hijo(e, "parameterData"); if (!caja) continue;
      const P = parametrosFicha(caja.textContent), metodo = dice(e, "methodDescription"), nombre = dice(e, "name") || "Sin nombre";
      const real = String(P.IF_act_rep_time_echo_time || "").split("/").map((x) => parseFloat(x)), din = P.EX_DYN_study ? P.EX_DYN_nr_scans : 1;
      const s = {
        ficha: true, nombre, modelo: "", campo, tr: real[0] / 1000, te: real[1] || P.EX_ACQ_first_echo_time, angulo: P.EX_ACQ_flip_angle,
        pixel: [P.EX_GEO_voxel_size_m, P.EX_GEO_voxel_size_p].filter((x) => x > 0), grosor: P.EX_GEO_voxel_size_s, matriz: P.IF_meas_matrix_size, cortes: P.EX_STACKS_0__slices || null, din,
        separacion: P.EX_STACKS_0__slice_gap || 0, sense: P.EX_GEO_sense_p_red_factor, dummies: P.EX_DYN_nr_dummy_dynamic_scans, sincronia: P.EX_DYN_synch_ext_dev, minimo: parseFloat(P.IF_min_rep_time_echo_time) || null,
        duracion: seg(P.IF_str_total_scan_time), tresD: /3D/i.test(nombre), contraste: false, gradiente: /FEEPI|FFE|TFE/i.test(metodo), bmax: P.EX_DIFF_b_factor || 0
      };
      if (/prescan|refscan/i.test(nombre) || !(s.tr > 0)) continue;
      const igual = JSON.stringify(s); if (series.has(igual)) series.get(igual).veces++; else series.set(igual, { ...s, veces: 1 });
    }
    return { nombre: dice(ficha, "name"), campo, series: [...series.values()].map((s) => ({ ...s, uso: proponer(s) })) };
  }
  // Lo que hay que cambiar en la secuencia BOLD de la ficha antes de correr una tarea con trigger.
  function avisosFicha(s) {
    const l = [], alto = s.cortes * s.grosor + (s.cortes - 1) * s.separacion;
    if (s.sincronia === 0) l.push("«synch. ext. device» está en no: enciéndalo o no habrá trigger.");
    if (alto < 110) {
      const caben = s.minimo > 0 ? Math.floor(s.tr * 1000 / (s.minimo / s.cortes)) : 0;
      l.push(`Sus ${s.cortes} cortes cubren ${Math.round(alto)} mm y no alcanzan todo el cerebro.` + (caben > s.cortes ? ` Por el TR mínimo de la ficha caben unos ${caben} en este TR; confírmelo en la consola.` : ""));
    }
    if (s.dummies === 0) l.push("No tiene dummies.");
    l.push(`Trae ${s.din} dinámicas: ponga las que pide cada tarea.`);
    return l;
  }

  // Una sugerencia que el usuario confirma o cambia.
  function proponer(s) {
    const n = s.nombre;
    if (/asl/i.test(n)) return s.duracion ? "asl" : "";
    if (s.gradiente && !s.tresD && s.din >= 40 && s.tr >= 0.5 && s.tr <= 6 && s.te >= 15 && s.te <= 70 && !/perf|dsc/i.test(n)) return "bold";
    if (!s.duracion) return "";
    if (/perf|dsc|presto/i.test(n) && s.din >= 20) return "dsc";
    if (/dti|hardi|dki/i.test(n)) return "dti";
    if (/loc|scout|survey|pilot/i.test(n)) return "localizador";
    if (s.tresD && /t1|mprage|tfe|spgr|bravo/i.test(n)) return s.contraste || /gd|gad|contr|post|c\+|\+c/i.test(n) ? "t1c" : "t1";
    return "";
  }
  // Lo que se guarda de una serie. En el BOLD, lo que dura de más respecto a las dinámicas es el arranque.
  function deSerie(s, uso) {
    const dato = (valor) => ({ valor, origen: s.ficha ? "examcard" : "dicom", nota: "«" + s.nombre.slice(0, 40) + "»" });
    if (uso !== "bold") return s.duracion ? { [uso]: dato(Math.round(s.duracion)) } : {};
    const r = (x, d = 0) => +Number(x).toFixed(d), o = { tr: dato(r(s.tr, 3)) }, extra = s.duracion ? s.duracion - s.din * s.tr : NaN;
    if (enRango("arranque", extra)) o.arranque = dato(r(extra, 1));
    o.bold = { sec: s.nombre, tr: r(s.tr * 1000) + " ms", te: s.te ? r(s.te) + " ms" : "—", fa: s.angulo ? r(s.angulo) + "°" : "—",
      voxel: s.pixel.length === 2 && s.grosor ? `${r(s.pixel[0], 2)} × ${r(s.pixel[1], 2)} × ${r(s.grosor, 2)} mm` : "—", cortes: s.cortes ? String(s.cortes) : "—", acel: s.ficha ? (s.sense > 1 ? "SENSE " + r(s.sense, 1) : "Sin SENSE") : "No viene en el DICOM" };
    if (s.ficha) { if (s.matriz) o.bold.voxel += ", matriz " + s.matriz.replace("x", "×"); o.bold.extra = avisosFicha(s).join(" "); }
    return o;
  }
  // Lo que tarda el resonador en una corrida: dinámicas completas más el arranque.
  const corrida = (eq, segundos) => Math.ceil(segundos / eq.tr - 1e-9) * eq.tr + eq.tiempos.arranque.valor;

  return { FILAS, perfil, guardar, restablecer, modificado, origen, enRango, aSegundos, cabecera, leerDicom, leerFicha, avisosFicha, deSerie, corrida };
})();

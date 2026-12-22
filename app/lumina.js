// Cedrus Lumina 3G por USB (modo Standard, protocolo XID), con Web Serial en Chrome, Edge o la app.
// Referencia: https://cedrus.com/support/xid/commands.htm
// Cada pulsación trae la hora del reloj de la Lumina (ms). Para pasarla a la hora de esta computadora se
// acota la diferencia entre ambos relojes: la Lumina contesta después de recibir la pregunta y antes de que
// llegue la respuesta, así que cada ida y vuelta da un mínimo y un máximo.
window.Lumina = (() => {
  const FTDI = 0x0403, VELOCIDADES = [115200, 19200, 9600, 57600], VENTANA = 40, JUNTAR_MS = 200;
  const ahora = () => performance.timeOrigin + performance.now();
  const espera = (ms) => new Promise((ok) => setTimeout(ok, ms));
  let puerto = null, lector = null, escritor = null, buf = [], leyendo = null, latido = null, preguntas = [];
  let cotas = [], ultimoEquipo = null, ultimoTrigger = -Infinity, crudo = null;
  let info = { conectada: false, texto: "Sin conectar." };
  const oyentes = { cambio: [], pulso: [] };
  const avisar = (c) => { info = { ...info, ...c }; oyentes.cambio.forEach((f) => f(info)); };

  // Separa los paquetes completos del flujo. Devuelve los bytes que faltan por completar.
  function separar(b) {
    const out = []; let i = 0;
    const u32 = (k) => (b[k] | (b[k + 1] << 8) | (b[k + 2] << 16) | (b[k + 3] << 24)) >>> 0;
    while (i < b.length) {
      if (b[i] === 0x6b) { // "k" + byte de tecla + hora de 4 bytes
        if (b.length - i < 6) break;
        const p = b[i + 1];
        if (p & 0x0c) { i++; continue; } // puerto imposible: se busca el siguiente inicio
        out.push({ clase: "k", puerto: p & 0x0f, pulsado: !!(p & 0x10), tecla: (p >> 5) & 7, ms: u32(i + 2) }); i += 6;
      } else if (b[i] === 0x5f) { // "_e5" + reloj
        if (b.length - i < 3) break;
        if (b[i + 1] !== 0x65 || b[i + 2] !== 0x35) { i++; continue; }
        if (b.length - i < 7) break;
        out.push({ clase: "reloj", ms: u32(i + 3) }); i += 7;
      } else i++;
    }
    return { paquetes: out, resto: b.slice(i) };
  }

  function acotar(ms, min, max) {
    if (ultimoEquipo !== null && ms < ultimoEquipo - 1000) cotas = []; // el sensor de luz o alguien reinició el reloj
    ultimoEquipo = ms;
    cotas.push({ min: min == null ? -Infinity : min - ms - 1, max: max - ms }); // el reloj cuenta ms enteros
    if (cotas.length > VENTANA) cotas.shift();
  }
  function desfase() {
    const lo = Math.max(...cotas.map((c) => c.min)), hi = Math.min(...cotas.map((c) => c.max));
    if (!Number.isFinite(lo)) return { valor: hi, error: null };
    // Con deriva o ruido las cotas pueden cruzarse: el máximo manda porque un paquete nunca llega antes de salir.
    return { valor: lo <= hi ? (lo + hi) / 2 : hi, error: Math.abs(hi - lo) / 2 };
  }

  function atender(p, llegada) {
    if (p.clase === "reloj") {
      const envio = preguntas.shift(); if (envio != null) acotar(p.ms, envio, llegada);
      const d = desfase(); if (d.error != null) avisar({ error_ms: d.error, texto: textoListo(d.error) });
      return;
    }
    acotar(p.ms, null, llegada);
    const epoca = Math.min(llegada, p.ms + desfase().valor);
    if (p.puerto === 2) {
      if (p.tecla !== 4) { if (p.pulsado) pulso({ tipo: "luz", epoca, ms: p.ms }); return; }
      // La polaridad del pulso cambia según el equipo: cuenta el primer flanco, sea de subida o de bajada.
      if (Math.abs(p.ms - ultimoTrigger) < JUNTAR_MS) return;
      ultimoTrigger = p.ms; pulso({ tipo: "trigger", epoca, ms: p.ms });
    } else if (p.pulsado) pulso({ tipo: "boton", puerto: p.puerto, boton: p.tecla || 8, epoca, ms: p.ms });
  }
  const pulso = (e) => oyentes.pulso.forEach((f) => f(e));

  async function leer() {
    try {
      for (;;) {
        const { value, done } = await lector.read(); if (done) break;
        const llegada = ahora();
        if (crudo) { crudo.push(...value); continue; }
        buf.push(...value);
        const r = separar(buf); buf = r.resto; r.paquetes.forEach((p) => atender(p, llegada));
      }
    } catch (e) { /* cable desconectado */ }
  }
  const mandar = (s) => escritor.write(Uint8Array.from(s, (c) => c.charCodeAt(0)));
  async function preguntar(cmd, ms = 140) { // sólo al conectar, antes de escuchar pulsaciones
    crudo = []; await mandar(cmd); await espera(ms);
    const r = String.fromCharCode(...crudo); crudo = null; return r;
  }
  async function reloj() { if (!escritor) return; if (preguntas.length > 8) preguntas = []; preguntas.push(ahora()); try { await mandar("_e5"); } catch (e) { /* se cerró */ } }

  let datos = {};
  const textoListo = (err) => `${datos.nombre} conectada, firmware ${datos.firmware}${datos.aislada == null ? "" : datos.aislada ? ", aislamiento óptico activado" : ", aislamiento óptico desactivado"}. ` +
    `Hora de cada pulso con ±${Math.max(1, err || 0).toFixed(0)} ms.` + (datos.menor < 30 ? " Si no ve el trigger, actualiza el firmware: Cedrus mejoró cómo lo detecta en la 2.3.0." : "");

  async function abrir(p) {
    puerto = p;
    for (const baudRate of VELOCIDADES) {
      await p.open({ baudRate });
      lector = p.readable.getReader(); escritor = p.writable.getWriter(); buf = []; preguntas = []; cotas = []; ultimoEquipo = null; ultimoTrigger = -Infinity;
      leyendo = leer();
      const r = await preguntar("_c1");
      if (r.includes("_xid")) {
        if (!r.includes("_xid0")) await preguntar("c10");
        return true;
      }
      await soltar(); puerto = p;
    }
    puerto = null; return false;
  }
  async function soltar() {
    clearInterval(latido); latido = null;
    try { await lector?.cancel(); } catch (e) { /* ya cerrado */ }
    await leyendo; lector?.releaseLock?.();
    try { escritor?.releaseLock(); } catch (e) { /* nada */ }
    try { await puerto?.close(); } catch (e) { /* ya cerrado */ }
    lector = escritor = puerto = null;
  }

  async function usar(p) {
    avisar({ conectada: false, texto: "Conectando…" });
    try {
      if (!(await abrir(p))) return avisar({ texto: "El dispositivo no contestó como una Lumina. En su panel elige Standard y vuelve a conectar." });
      const producto = await preguntar("_d2"), mayor = await preguntar("_d4"), menor = await preguntar("_d5"), aisl = await preguntar("_fo");
      if (mayor.slice(-1) !== "2") { await soltar(); return avisar({ texto: "Es un modelo anterior (XID 1) y la conexión por USB directo sólo admite la Lumina 3G." }); }
      datos = { nombre: producto.slice(-1) === "0" ? "Lumina 3G" : "Botonera Cedrus", menor: menor ? menor.charCodeAt(menor.length - 1) - 48 : null, firmware: "2." + (menor ? firmwareMenor(menor.slice(-1)) : "?"),
        aislada: /[01]$/.test(aisl) ? aisl.slice(-1) === "1" : null };
      for (let i = 0; i < 12; i++) { await reloj(); await espera(23); } // 23 ms: recorre las fases del temporizador USB
      latido = setInterval(reloj, 1500);
      const d = desfase(); avisar({ conectada: true, ...datos, error_ms: d.error, texto: textoListo(d.error) });
    } catch (e) {
      await soltar().catch(() => {});
      avisar({ conectada: false, texto: /open/i.test(e.message) ? "Otro programa tiene abierta la Lumina (SuperLab, Xidon o PsychoPy). Ciérralo y vuelve a conectar." : "No se pudo conectar: " + e.message });
    }
  }
  // _d5 devuelve un carácter. Cedrus documenta «5» = 2.0.5, «Z» = 2.4.2 y «b» = 2.5.0.
  const firmwareMenor = (c) => { const n = c.charCodeAt(0) - 48; return n < 0 ? "?" : Math.floor(n / 10) + "." + (n % 10); };

  const hay = () => "serial" in navigator;
  async function conectar() {
    if (!hay()) return avisar({ texto: "Este navegador no tiene USB serie. Usa la app de Elocuente, Chrome o Edge, o la Lumina en modo teclado." });
    let p; try { p = await navigator.serial.requestPort({ filters: [{ usbVendorId: FTDI }] }); }
    catch (e) { return avisar({ texto: "No se eligió ninguna Lumina. Revisa el cable USB, que esté encendida y en modo Standard." }); }
    await usar(p);
  }
  async function reconectar() {
    if (!hay() || puerto) return;
    const p = (await navigator.serial.getPorts().catch(() => [])).find((x) => x.getInfo().usbVendorId === FTDI);
    if (p) await usar(p);
  }
  async function desconectar(texto = "Sin conectar.") { await soltar(); avisar({ conectada: false, texto }); }
  if (hay()) {
    navigator.serial.addEventListener("disconnect", (e) => { if (puerto && (e.target === puerto || e.port === puerto)) desconectar("Se desconectó la Lumina. Revisa el cable USB."); });
  }
  return { conectar, reconectar, desconectar, usar, separar, conectada: () => info.conectada, info: () => info,
    alCambiar: (f) => { oyentes.cambio.push(f); f(info); }, alPulsar: (f) => oyentes.pulso.push(f) };
})();

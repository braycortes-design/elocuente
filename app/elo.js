// Elo, el ayudante de Elocuente. Dice qué sigue, contesta dudas y lleva al lugar correcto; los botones los pulsa la persona.
// Con la Spark contesta el modelo local (pipeline/asistente.py). Sin ella busca en guia_elo.js. Nada sale a internet.
// Durante una corrida no se mueve, no se abre y no toma el teclado: ahí llegan el trigger y los botones.
(() => {
  "use strict";
  const pie = document.querySelector(".pie"), guia = window.GuiaElo;
  if (!pie || !guia) return;
  const ARCHIVO = { planear: "copiloto.html", sesion: "index.html", resultados: "analisis.html" };
  const SECCION = Object.keys(ARCHIVO).find((k) => location.pathname.endsWith("/" + ARCHIVO[k])) || "sesion";
  const NOMBRE = { planear: "Planear", sesion: "Sesión", resultados: "Resultados" };
  const $ = (id) => document.getElementById(id);
  const crear = (tag, clase, texto) => { const e = document.createElement(tag); if (clase) e.className = clase; if (texto) e.textContent = texto; return e; };
  const boton = (texto, haz, clase = "b") => { const b = crear("button", clase, texto); b.type = "button"; b.onclick = haz; return b; };
  const leer = (almacen, k, si) => { try { return JSON.parse(almacen.getItem(k)) ?? si; } catch { return si; } };
  const poner = (almacen, k, v) => { try { almacen.setItem(k, JSON.stringify(v)); } catch { /* sin espacio: sólo se pierde la memoria de Elo */ } };
  const calma = matchMedia("(prefers-reduced-motion: reduce)");
  let marco = window; try { if (parent.document) marco = parent; } catch { /* otra página lo incrusta */ }
  /** Con la tarea preparada o corriendo, Elo no existe para el teclado ni para la pantalla. */
  const enCorrida = () => ["espera", "corriendo"].includes(marco.document.body.dataset.fase) || ["espera", "corriendo"].includes(document.body.dataset.fase);

  // ---------- la voz: frases grabadas, ligadas al texto que se ve ----------
  const voces = window.VozElo || {}, PAC = "elo_paciente", CADA = 40; // un dato de volumen cada 40 ms
  if (!Object.keys(voces).length) { delete guia.acciones.voz; guia.temas = guia.temas.filter((t) => t.id !== "voz"); } // sin grabaciones no la ofrece
  const claveVoz = (t) => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  const buscaVoz = (t) => voces[claveVoz(t)] || voces[claveVoz(t.match(/^[^.:!?…]+/)?.[0])];
  const conVoz = () => leer(localStorage, "elo_voz", false) === true, salida = () => leer(localStorage, "elo_salida", "");
  /** El paciente puede oír lo mismo que la computadora: con su pantalla abierta sólo se habla por una bocina elegida aparte. */
  const conPaciente = () => Date.now() - leer(localStorage, PAC, 0) < 65000;
  let aparte = false;
  const puedeHablar = () => conVoz() && !enCorrida() && !document.hidden && (!conPaciente() || aparte);
  const bocinas = async () => { try { return (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audiooutput" && d.label); } catch { return []; } };
  /** La pantalla del paciente suena por la bocina predeterminada: elegir ésa misma no cuenta como otra. Si no se puede saber, tampoco. */
  async function verBocinas() {
    const l = await bocinas(), d = l.find((x) => x.deviceId === "default"), s = l.find((x) => x.deviceId === salida());
    aparte = !!d && !!s && !d.label.endsWith(s.label) && (d.label.includes(" - ") || d.groupId !== s.groupId);
  }
  let son = null, boca = 0;
  function callar() { habla.turno = (habla.turno || 0) + 1; if (son) { son.a.pause(); son = null; animar(); } }
  async function habla(texto) {
    callar(); const v = buscaVoz(texto); if (!v || !conVoz() || enCorrida()) return false;
    const turno = habla.turno, a = new Audio("voz/" + v[0] + ".mp3");
    await verBocinas(); if (turno !== habla.turno || !puedeHablar()) return false;
    try {
      if (salida()) await a.setSinkId(salida());
    } catch { if (conPaciente()) return false; } // la bocina elegida ya no está: antes callado que por los audífonos
    if (turno !== habla.turno || !puedeHablar()) return false;
    son = { a, v: v[1] }; a.onended = () => { if (son?.a === a) { son = null; animar(); } };
    try { await a.play(); } catch { if (son?.a === a) son = null; return false; }
    animar(); return true;
  }

  // ---------- el dibujo: un alambre de 72 puntos que cambia de forma ----------
  const SVG = "http://www.w3.org/2000/svg", N = 72, molde = document.createElementNS(SVG, "path");
  const trazo = (d) => { molde.setAttribute("d", d); const L = molde.getTotalLength(); return Array.from({ length: N }, (_, i) => { const p = molde.getPointAtLength((L * i) / (N - 1)); return [p.x, p.y]; }); };
  const E = "M-25 4H29.8A30 30 0 1 0 ";
  const FORMA = {
    e: { d: E + "20 22.4C24 19 28 16 32 15", ojos: [0, -17], cejas: [-37, 0] },
    der: { d: E + "3 29.8C22 28 42 24 62 6", ojos: [0, -17], cejas: [-39, 0] },
    izq: { d: E + "-27.5 12C-22 27-40 34-62 20", ojos: [0, -17], cejas: [-39, 0] },
    arriba: { d: E + "10 28.3C34 20 46 2 44-46", ojos: [-2, -17], cejas: [-39, 0] },
    abajo: { d: E + "-14 26.5C0 36 14 40 16 64", ojos: [0, -17], cejas: [-39, 0] },
    saluda: { d: E + "10 28.3C30 21 45 10 47-14", ojos: [0, -17], cejas: [-41, 0], vivo: (P, t) => P.map(([x, y], i) => { const k = Math.max(0, (i - 46) / 25), g = Math.sin(t * 9) * .34 * k; return [22 + (x - 22) * Math.cos(g) - (y - 20) * Math.sin(g), 20 + (x - 22) * Math.sin(g) + (y - 20) * Math.cos(g)]; }) },
    duda: { d: "M-23-10C-25-38 25-40 24-12C23 6 1 4 0 21", ojos: [0, -13], cejas: [-40, .28], nodo: [0, 38], g: 7 },
    listo: { d: "M-32 6L-9 29C-7 31-5 31-3 28L36-24", ojos: [-7, -9], cejas: [-36, 0], mira: () => [.7, -.75] },
    // Pensar es una señal que corre por el alambre.
    piensa: { d: "M-38 14H38", ojos: [0, -17], cejas: [-38, -.12], g: -3, mira: (t) => [.55 * Math.sin(t * 1.3), -1], vivo: (P, t) => P.map(([x]) => [x, 16 + 12 * Math.sin(x * .125 - t * 7) * Math.cos((x / 38) * 1.35)]) }
  };
  for (const f of Object.values(FORMA)) f.P = trazo(f.d);
  const HACIA = { der: [1, -.2], izq: [-1, .1], arriba: [0, -1], abajo: [0, 1] };
  const figura = document.createElementNS(SVG, "svg");
  figura.setAttribute("class", "elo-figura"); figura.setAttribute("viewBox", "-40 -48 80 88"); figura.setAttribute("aria-hidden", "true");
  figura.innerHTML = '<g class="cuerpo"><path class="orilla"/><path class="alambre"/><path class="brillo" transform="translate(-1.4 -1.8)"/><circle class="nodo" r="7"/><g class="cara">'
    + '<path class="ceja"/><path class="ceja"/>' + '<g class="o"><ellipse class="ojo" rx="10.5" ry="12.5"/><g class="p"><circle class="pupila" r="5.4"/><circle class="luz" cx="-1.8" cy="-2" r="1.7"/></g></g>'.repeat(2) + "</g></g>";
  const Q = (s) => [...figura.querySelectorAll(s)];
  const [orilla, alambre, brillo] = Q(".orilla,.alambre,.brillo"), [nodo] = Q(".nodo"), [cuerpo] = Q(".cuerpo"), cejas = Q(".ceja"), ojos = Q(".o"), pupilas = Q(".p");

  let forma = "e", vuelta = 0, P = FORMA.e.P.map((p) => [...p]), V = P.map(() => [0, 0]);
  const S0 = { ox: 0, oy: -17, cy: -37, cg: 0, mx: 0, my: 0, par: 1, nx: 32, ny: 15, gi: 0, hy: 0, q: 0 };
  const S = { ...S0 }, SV = {}; // ojos, cejas, mirada, párpado, nodo, inclinación, brinco y aplastado
  const en = { x: 0, y: 0, e: 1, sx: 1, sy: 1, g: 0 }; // dónde está la figura en la ventana
  let mira = [0, 0], alza = 0, ladeo = 0, rastro = [0, 0], antesEn = null, parpadeo = 0, viaje = null, fuera = null, girando = false, previo = 0;
  /** Un empujón: el resorte hace el resto. */
  const empujar = (k, v) => { if (!calma.matches) { SV[k] = (SV[k] || 0) + v; animar(); } };
  const suelto = (k, meta, dt, K = 190, D = 21) => { const v = (SV[k] = (SV[k] || 0) + ((meta - S[k]) * K - (SV[k] || 0) * D) * dt); S[k] += v * dt; return Math.abs(v) + Math.abs(meta - S[k]) * 4; };

  function pintar() {
    const d = "M" + P.map((p) => p[0].toFixed(1) + " " + p[1].toFixed(1)).join("L");
    for (const x of [orilla, alambre, brillo]) x.setAttribute("d", d);
    nodo.setAttribute("cx", S.nx.toFixed(1)); nodo.setAttribute("cy", S.ny.toFixed(1));
    [-1, 1].forEach((lado, i) => {
      const x = S.ox + lado * 11.2;
      ojos[i].setAttribute("transform", `translate(${x.toFixed(2)} ${S.oy.toFixed(2)}) scale(1 ${Math.max(.08, S.par).toFixed(3)})`);
      pupilas[i].setAttribute("transform", `translate(${(S.mx * 4.2).toFixed(2)} ${(S.my * 5.4).toFixed(2)})`);
      // Con giro positivo sube una ceja y baja la otra: duda.
      const y = S.cy + (lado > 0 ? -S.cg * 14 : S.cg * 6);
      cejas[i].setAttribute("d", `M${(x - 7).toFixed(1)} ${(y + 1.5 - lado * S.cg * 5).toFixed(1)}Q${x.toFixed(1)} ${(y - 3).toFixed(1)} ${(x + 7).toFixed(1)} ${(y + 1.5 + lado * S.cg * 5).toFixed(1)}`);
    });
    const sy = en.sy - S.q, sx = en.sx + S.q * .65;
    cuerpo.setAttribute("transform", `rotate(${(en.g + S.gi).toFixed(2)} 0 30) translate(0 ${(38 * (1 - sy)).toFixed(2)}) scale(${sx.toFixed(3)} ${sy.toFixed(3)})`);
    figura.style.transform = `translate(${en.x.toFixed(1)}px,${(en.y + S.hy).toFixed(1)}px) scale(${en.e.toFixed(3)})`;
  }
  function cuadro(ahora) {
    const t = ahora / 1000, dt = Math.min(.034, previo ? t - previo : .016) / 2; previo = t;
    const f = FORMA[forma], par = parpadeo > t ? 0 : f.par || 1, ve = f.mira && !calma.matches ? f.mira(t) : mira;
    let meta = f.vivo && !calma.matches ? f.vivo(f.P, t) : f.P, mov = 0;
    // La punta arrastra detrás del cuerpo cuando salta, y da dos toquecitos cuando señala.
    const vel = antesEn ? [(en.x - antesEn[0]) / dt / 2, (en.y - antesEn[1]) / dt / 2] : [0, 0]; antesEn = [en.x, en.y];
    for (let j = 0; j < 2; j++) rastro[j] += (Math.max(-20, Math.min(20, -vel[j] * .022)) - rastro[j]) * Math.min(1, dt * 28);
    const golpe = fuera && !calma.matches && (ahora - fuera.desde) % 3000 < 560 ? 7 * Math.abs(Math.sin(((ahora - fuera.desde) % 3000) / 560 * Math.PI * 2)) : 0;
    const tira = golpe ? [rastro[0] + HACIA[forma]?.[0] * golpe || 0, rastro[1] + HACIA[forma]?.[1] * golpe || 0] : viaje ? rastro : [0, 0];
    if (tira[0] || tira[1]) meta = meta.map(([x, y], i) => { const k = (i / (N - 1)) ** 2.4; return [x + tira[0] * k, y + tira[1] * k]; });
    // Al hablar, la barra de la «e» es el labio de arriba y la panza la quijada.
    const abre = son ? parseInt(son.v[Math.floor(son.a.currentTime * 1000 / CADA)] || "0", 36) / 35 : 0; boca += (abre - boca) * Math.min(1, dt * 60);
    if (boca > .02 && !calma.matches && !f.nodo && forma !== "listo" && forma !== "piensa") {
      const quijada = forma === "e" || forma === "saluda";
      meta = meta.map(([x, y], i) => (i < 18 && y < 6 && Math.abs(x) < 31 ? [x, y + (quijada ? -4 : 9) * boca * (1 - (x / 31) ** 2)] : quijada && y > 8 && i < 66 ? [x, y + 6 * boca * (1 - (x / 34) ** 2)] : [x, y]));
    }
    const fin = f.nodo || meta[N - 1];
    if (calma.matches) {
      P = meta.map((p) => [...p]); V = P.map(() => [0, 0]);
      Object.assign(S, { ox: f.ojos[0], oy: f.ojos[1], cy: f.cejas[0], cg: f.cejas[1], mx: mira[0], my: mira[1], par: f.par || 1, nx: fin[0], ny: fin[1], gi: f.g || 0, hy: 0, q: 0 });
    } else for (let paso = 0; paso < 2; paso++) {
      for (let i = 0; i < N; i++) { // la punta responde más tarde que el resto: se siente como alambre
        const K = 330 - i * 2.6, D = 25 - i * .08;
        for (let j = 0; j < 2; j++) { V[i][j] += ((meta[i][j] - P[i][j]) * K - V[i][j] * D) * dt; P[i][j] += V[i][j] * dt; mov = Math.max(mov, Math.abs(V[i][j]), Math.abs(meta[i][j] - P[i][j]) * 4); }
      }
      mov = Math.max(mov, suelto("ox", f.ojos[0], dt), suelto("oy", f.ojos[1], dt), suelto("cy", f.cejas[0] - alza, dt, 260, 20), 20 * suelto("cg", f.cejas[1], dt), 6 * suelto("mx", ve[0], dt, 420, 36), 6 * suelto("my", ve[1], dt, 420, 36), 8 * suelto("par", par, dt, 2600, 90), 2 * suelto("gi", (f.g || 0) + ladeo, dt, 150, 15), suelto("hy", 0, dt, 260, 17), 30 * suelto("q", 0, dt, 420, 19));
      if (f.nodo) mov = Math.max(mov, suelto("nx", fin[0], dt, 150, 15), suelto("ny", fin[1], dt, 150, 15));
      else { S.nx += (P[N - 1][0] - S.nx) * Math.min(1, dt * 60); S.ny += (P[N - 1][1] - S.ny) * Math.min(1, dt * 60); }
    }
    if (viaje) viajar(ahora); else if (fuera) seguir(); else enCasa();
    pintar();
    if (mov > .35 || viaje || fuera || son || boca > .02 || (f.vivo && !calma.matches) || parpadeo > t) requestAnimationFrame(cuadro);
    else { girando = false; previo = 0; antesEn = null; }
  }
  const cerrarOjos = () => { if (calma.matches) return; parpadeo = performance.now() / 1000 + .09; animar(); };
  const animar = () => { if (!girando) { girando = true; previo = 0; requestAnimationFrame(cuadro); } };
  function pose(nombre, ms) {
    if (nombre === "listo") { empujar("hy", -230); setTimeout(() => forma === "listo" && empujar("hy", -170), 420); }
    forma = nombre; const n = ++vuelta; animar();
    if (ms) setTimeout(() => { if (n === vuelta) pose("e"); }, ms);
  }

  // ---------- su lugar en la barra, los saltos y la marca sobre el botón ----------
  const casa = crear("button", "elo-casa"); casa.type = "button"; casa.id = "elo"; casa.setAttribute("aria-label", "Elo, el ayudante"); casa.setAttribute("aria-expanded", "false"); casa.title = "Pregúntale a Elo (F1)";
  pie.prepend(casa);
  const marca = crear("div", "elo-marca"); marca.hidden = true;
  const globo = crear("div", "elo-globo"); globo.hidden = true; globo.setAttribute("role", "dialog"); globo.setAttribute("aria-label", "Elo, el ayudante");
  document.body.append(marca, globo, figura);
  const centro = (el) => { const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 + 3 }; };
  const visible = (el) => { const r = el?.getBoundingClientRect(); return !!r && r.width > 1 && r.height > 1 && getComputedStyle(el).visibility !== "hidden"; };
  // En Paradigmas no hay barra: si lo llaman con F1 se asoma en la esquina de abajo.
  const puesto = () => (visible(casa) ? centro(casa) : { x: 50, y: innerHeight - 44 });
  // En la app de escritorio cada sección trae el suyo; el de una sección tapada no debe quedar pintado encima.
  const tapada = () => (marco !== window ? !visible(window.frameElement) : [...document.querySelectorAll("#protocolo, #postproceso")].some(visible));
  function enCasa() { const c = puesto(); Object.assign(en, { x: c.x, y: c.y, e: .82, sx: 1, sy: 1, g: 0 }); }
  const suave = (x) => (x < .5 ? 2 * x * x : 1 - (2 - 2 * x) ** 2 / 2);
  function saltar(destino, escala) {
    return new Promise((listo) => {
      if (calma.matches) { const d = destino(); Object.assign(en, { x: d.x, y: d.y, e: escala, sx: 1, sy: 1, g: 0 }); listo(); animar(); return; }
      const d = destino(), largo = Math.hypot(d.x - en.x, d.y - en.y);
      mira = largo > 1 ? [(d.x - en.x) / largo, (d.y - en.y) / largo] : [0, 0]; cerrarOjos();
      viaje = { a: { ...en }, destino, escala, desde: performance.now(), ms: 420 + Math.min(420, largo * .55), alto: 36 + Math.min(120, largo * .2), listo };
      animar();
    });
  }
  function viajar(ahora) {
    const v = viaje, t = ahora - v.desde, agacha = 190, cae = 190;
    if (t < agacha) { const k = Math.sin((t / agacha) * Math.PI / 2); en.sy = 1 - .24 * k; en.sx = 1 + .16 * k; return; }
    const d = v.destino(), u = Math.min(1, (t - agacha) / v.ms), k = suave(u), lado = Math.sign(d.x - v.a.x) || 1;
    en.x = v.a.x + (d.x - v.a.x) * k; en.y = v.a.y + (d.y - v.a.y) * k - Math.sin(u * Math.PI) * v.alto; en.e = v.a.e + (v.escala - v.a.e) * k;
    if (u < 1) { const estira = Math.sin(u * Math.PI); en.sy = 1 + .14 * estira; en.sx = 1 - .1 * estira; en.g = lado * 16 * Math.sin(u * Math.PI * 2) * .6 + lado * 6 * estira; return; }
    const w = Math.min(1, (t - agacha - v.ms) / cae), golpe = Math.sin(w * Math.PI) * (1 - w * .4);
    en.sy = 1 - .2 * golpe; en.sx = 1 + .13 * golpe; en.g = 0;
    if (w >= 1) { viaje = null; en.sx = en.sy = 1; cerrarOjos(); v.listo(); }
  }
  function seguir() { // lo señalado puede moverse o desaparecer
    const r = fuera.el.getBoundingClientRect(), d = fuera.lugar();
    if (!visible(fuera.el)) { volver(); return; }
    en.x = d.x; en.y = d.y + (calma.matches ? 0 : Math.sin(performance.now() / 520) * 1.6);
    // El mismo aire por los cuatro lados: 4 px libres más los 3 del borde.
    marca.style.transform = `translate(${r.left - 7}px,${r.top - 7}px)`; marca.style.width = r.width + 14 + "px"; marca.style.height = r.height + 14 + "px";
    if (!globo.hidden) acomodar(fuera.caja());
  }

  /** De los cuatro lados del control, el que tape menos y no se salga de la ventana. */
  function mejorLado(el, ancho, alto) {
    const r = el.getBoundingClientRect(), W = innerWidth, H = innerHeight, B = 78, M = 46, sep = 14;
    const alto0 = Math.max(r.top, 0), bajo0 = Math.min(r.bottom, H), my = (alto0 + bajo0) / 2, mx = (Math.max(r.left, 0) + Math.min(r.right, W)) / 2;
    const tapa = (c) => { const a = Math.min(c.x + c.w, r.right) - Math.max(c.x, r.left), b = Math.min(c.y + c.h, r.bottom) - Math.max(c.y, r.top); return a > 0 && b > 0 ? a * b : 0; };
    const limita = (c) => { const x = Math.min(Math.max(12, c.x), W - c.w - 12), y = Math.min(Math.max(12, c.y), H - c.h - 12); return { ...c, x, y, fuga: (Math.abs(x - c.x) + Math.abs(y - c.y)) * 60 }; };
    const op = [
      { dir: "izq", elo: { x: r.right + B, y: Math.min(my, alto0 + 60) - 14 }, globo: (e) => ({ x: e.x + M, y: e.y - alto / 2, pico: "izq" }) },
      { dir: "der", elo: { x: r.left - B, y: Math.min(my, alto0 + 60) }, globo: (e) => ({ x: e.x - M - ancho, y: e.y - alto / 2, pico: "der" }) },
      { dir: "abajo", elo: { x: Math.min(mx, r.left + 160), y: r.top - B }, globo: (e) => ({ x: e.x + M, y: e.y - alto / 2 - 10, pico: "izq" }) },
      { dir: "abajo", elo: { x: Math.max(mx, r.right - 160), y: r.top - B }, globo: (e) => ({ x: e.x - M - ancho, y: e.y - alto / 2 - 10, pico: "der" }) },
      { dir: "arriba", elo: { x: Math.min(mx, r.left + 160), y: r.bottom + B - 14 }, globo: (e) => ({ x: e.x + M + sep, y: e.y - alto / 2 + 14, pico: "izq" }) }
    ].map((o) => {
      const c = limita({ x: o.elo.x - 44, y: o.elo.y - 46, w: 88, h: 92 }), elo = { x: c.x + 44, y: c.y + 46 }, g = o.globo(elo), G = limita({ x: g.x, y: g.y, w: ancho, h: alto });
      const encima = Math.max(0, Math.min(G.x + G.w, c.x + c.w - 6) - Math.max(G.x, c.x + 6)) * Math.max(0, Math.min(G.y + G.h, c.y + c.h) - Math.max(G.y, c.y));
      return { dir: o.dir, elo, globo: { ...G, pico: g.pico, punta: elo.y }, costo: c.fuga * 3 + G.fuga + tapa(c) * 4 + tapa(G) * 3 + encima * 5 };
    });
    return op.reduce((a, b) => (b.costo < a.costo - 1 ? b : a));
  }
  function acomodar(c) {
    globo.style.transform = `translate(${c.x.toFixed(1)}px,${c.y.toFixed(1)}px)`; globo.dataset.pico = c.pico;
    globo.style.setProperty("--pico", Math.max(10, Math.min((c.pico === "abajo" ? globo.offsetWidth : globo.offsetHeight) - 26, (c.pico === "abajo" ? c.punta - c.x : c.punta - c.y) - 7)) + "px");
  }
  const sobreLaBarra = () => { const c = puesto(), arriba = visible(casa) ? pie.getBoundingClientRect().top : c.y - 36, x = Math.max(12, Math.min(c.x - 40, innerWidth - globo.offsetWidth - 12)); return { x, y: Math.max(12, arriba - globo.offsetHeight - 12), pico: "abajo", punta: c.x }; };

  let regreso = 0;
  async function senalar(el, texto, botones = [], ms = 16000) {
    clearTimeout(regreso); cerrar(false); poner(localStorage, "elo_visto", true); // ya se conocen: el saludo sobra
    for (let d = el.parentElement?.closest("details"); d; d = d.parentElement?.closest("details")) d.open = true;
    const r = el.getBoundingClientRect(), barra = pie.contains(el) ? innerHeight : pie.getBoundingClientRect().top;
    if (r.top < 60 || r.bottom > barra - 8) el.scrollIntoView({ block: r.height > innerHeight * .6 ? "start" : "center", behavior: "instant" });
    globo.className = "elo-globo nota"; globo.replaceChildren(crear("p", "", texto));
    if (botones.length) { const f = crear("div", "fila"); f.append(...botones); globo.append(f); }
    globo.style.visibility = "hidden"; globo.hidden = false;
    let lado = mejorLado(el, globo.offsetWidth, globo.offsetHeight); globo.hidden = true;
    const turno = (senalar.turno = (senalar.turno || 0) + 1);
    figura.classList.add("fuera"); fuera = null; pose("e"); mira = [0, 0];
    await saltar(() => lado.elo, 1.12);
    if (turno !== senalar.turno || enCorrida()) return;
    globo.hidden = false; globo.style.visibility = ""; marca.hidden = false; habla(texto);
    let foto = "";
    fuera = { el, desde: performance.now() - 2500, lugar: () => { const q = el.getBoundingClientRect(), f = [q.left, q.top, q.width, q.height, innerWidth, innerHeight].map(Math.round).join(); if (f !== foto) { foto = f; lado = mejorLado(el, globo.offsetWidth, globo.offsetHeight); if (forma !== lado.dir) pose(lado.dir); } return lado.elo; }, caja: () => lado.globo };
    seguir(); pose(lado.dir); mira = { der: [1, .2], izq: [-1, .2], arriba: [.4, -1], abajo: [.3, 1] }[lado.dir]; animar();
    if (ms) regreso = setTimeout(volver, ms);
  }
  function volver() {
    clearTimeout(regreso); callar(); senalar.turno = (senalar.turno || 0) + 1;
    if (!figura.classList.contains("fuera")) return;
    fuera = null; marca.hidden = true; if (globo.classList.contains("nota")) globo.hidden = true;
    pose("e"); mira = [0, 0];
    if (!visible(casa)) { viaje = null; figura.classList.remove("fuera"); reubicar(); return; }
    const t = senalar.turno;
    saltar(puesto, .82).then(() => { if (t === senalar.turno) { figura.classList.remove("fuera"); animar(); } });
  }

  // ---------- a dónde lleva ----------
  const PEND = "elo_pendiente";
  const busca = (a) => { for (const s of a.el) { const el = document.querySelector(s); if (!el || el.closest("[hidden]")) continue; for (let d = el.closest("details"); d; d = d.parentElement?.closest("details")) d.open = true; if (visible(el)) return el; } return null; };
  function cambiarSeccion(seccion) {
    const vista = { planear: "protocolo", sesion: "paradigmas", resultados: "postproceso" }[seccion];
    const b = marco.document.querySelector(`header nav [data-vista=${vista}]`) || document.querySelector(`header nav a[href="${ARCHIVO[seccion]}"]`);
    if (b) b.click(); else location.href = ARCHIVO[seccion];
  }
  function mandar(seccion, encargo) { poner(localStorage, PEND, { ...encargo, seccion, fecha: Date.now() }); cerrar(false); volver(); cambiarSeccion(seccion); }
  function encargo(intentos = 25) {
    const p = leer(localStorage, PEND, null);
    if (!p || p.seccion !== SECCION) return;
    if (Date.now() - p.fecha > 20000) { localStorage.removeItem(PEND); return; }
    if (document.hidden || !visible(casa)) { if (intentos) setTimeout(encargo, 120, intentos - 1); return; }
    localStorage.removeItem(PEND); enCasa(); pintar();
    if (p.lesion) marcarLesion(p.lesion); else llevar(p.accion, p.paso);
  }
  /** Qué hacer ahora en esta pantalla. */
  function siguiente(texto) {
    if (SECCION === "planear") return document.querySelector("#regiones input:checked") ? llevar("usar_rutina") : llevar("region");
    if (SECCION === "resultados") {
      const t = $("estadoAnalisis").textContent;
      return llevar(/servidor/i.test(t) ? "servidor" : /T1/.test(t) ? "t1" : /corrida|BOLD/.test(t) ? "corridas" : "analizar");
    }
    window.irModo?.("sesion");
    const b = [...pie.querySelectorAll("button.b.prim")].find(visible) || [...pie.querySelectorAll("button.b")].find(visible);
    if (!b) return decir("Contesta lo que ves en la pantalla y seguimos.");
    return senalar(b, texto || [$("estadoTxt").textContent, $("estadoSub").textContent].filter(Boolean).map((x) => x.replace(/[.\s]*$/, ".")).join(" "));
  }
  async function llevar(id, paso = 0) {
    if (enCorrida()) return;
    if (id === "siguiente") return siguiente();
    if (id === "recorrido") return recorrido(paso);
    const a = guia.acciones[id]; if (!a) return;
    if (a.seccion !== SECCION) return mandar(a.seccion, { accion: id });
    preparar(a);
    // Con la pantalla cerrada, el botón de la barra ya sabe si toca proyectar o abrir una ventana.
    if (a.pantalla && window.pasoSiguiente?.()?.id === "pantalla") return siguiente(id === "pantalla" ? "" : "Primero abre la pantalla del paciente. Después te enseño lo demás.");
    // Al abrir la app la Spark tarda un momento en contestar, y de eso depende qué botón toca.
    if (id === "servidor" && marco.estadoSpark) await Promise.race([marco.estadoSpark, new Promise((ok) => setTimeout(ok, 4000))]).then(() => new Promise((ok) => setTimeout(ok, 60)));
    const el = busca(a);
    if (el?.id === "bDesconectar") return senalar(el, "La Spark ya está conectada. Aquí la puedes desconectar.");
    return el ? senalar(el, a.dice) : decir(id === "rm_previa" ? "Eso sólo está en la app de escritorio." : "Aquí no lo encuentro ahora. " + a.dice);
  }
  function preparar(a) { if (a.modo) window.irModo?.(a.modo); for (const id of a.abre || []) if ($(id)) $(id).open = true; }
  function recorrido(n) {
    const R = guia.recorrido, x = R[n];
    if (!x) { volver(); return; }
    const a = guia.acciones[x.accion];
    if (a.seccion !== SECCION) return mandar(a.seccion, { accion: "recorrido", paso: n });
    preparar(a); const el = busca(a);
    if (!el) return recorrido(n + 1);
    const ultimo = n === R.length - 1;
    return senalar(el, x.texto, [boton(ultimo ? "Terminar" : "Siguiente", () => (ultimo ? (volver(), pose("listo", 2600)) : recorrido(n + 1)), "b prim"), ...(ultimo ? [] : [boton("Salir", volver, "b quieto")]), crear("small", "", `${n + 1} de ${R.length}`)], 0);
  }

  // ---------- la lesión descrita con palabras ----------
  const lista = (x) => (x.length < 2 ? x[0] || "" : x.slice(0, -1).join(", ") + (/^h?[ií]/i.test(x.at(-1)) ? " e " : " y ") + x.at(-1));
  const LADO = { izq: "del lado izquierdo", der: "del lado derecho", medial: "en la línea media" };
  const enPalabras = (l) => `Marcaría ${lista(l.regiones.map((r) => guia.regiones[r]))}${l.lado ? " " + LADO[l.lado] : ""}. Compáralo con la imagen antes de aceptar.${l.lado ? "" : " El lado elígelo tú, viendo la imagen."}`;
  function marcarLesion(l) {
    const antes = window.leerCaso(), cambio = (el) => el.dispatchEvent(new Event("change", { bubbles: true }));
    if (l.lado && $("hemisferio").value !== l.lado) { $("hemisferio").value = l.lado; cambio($("hemisferio")); }
    for (const c of document.querySelectorAll("#regiones input")) { const v = l.regiones.includes(c.value); if (c.checked !== v) { c.checked = v; cambio(c); } }
    const falta = !l.lado;
    senalar($(falta ? "hemisferio" : "regiones"), falta ? "Marqué las regiones. Falta el lado: elígelo aquí, viendo la imagen." : "Ya quedó marcado. Revísalo contra la imagen; las tareas sugeridas cambiaron.", [boton("Está bien", volver, "b prim"), boton("Deshacer", () => { window.ponerCaso(antes); cambio($("caso")); volver(); }, "b quieto")], 0);
  }
  const yaMarcadas = () => (leer(localStorage, "copiloto_caso", {})?.regiones || []).length > 0;

  // ---------- la charla ----------
  let charla = leer(sessionStorage, "elo_charla", []), ocupado = false, conSpark = null, pidiendo = null;
  if (!Array.isArray(charla)) charla = [];
  const anotar = (m) => { charla = [...charla, m].slice(-12); poner(sessionStorage, "elo_charla", charla); };
  const raiz = (x) => x.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const VACIAS = new Set("a al algo ante asi aun bien como con cual cuando cuanto de del desde donde e el ella en entre era es esa ese eso esta estan estar este esto estoy fue ha hace hacer hago hasta hay he la las le les lo los mas me mi mis muy ni no nos o para pero por porque puede puedo que quiero se si sin sobre solo son su sus tambien tan te tengo ti tiene tu un una unas uno unos va veo ver voy y ya yo".split(" "));
  const palabras = (x) => new Set((raiz(x).match(/[a-z0-9]+/g) || []).filter((p) => p.length > 1 && !VACIAS.has(p)).map((p) => p.slice(0, 6)));
  const comunes = (a, b) => [...a].filter((x) => b.has(x)).length;
  /** Sin la Spark: el tema del manual que más se parece. pipeline/asistente.py hace la misma cuenta. */
  function delManual(pregunta) {
    const q = palabras(pregunta);
    if (/\b(que|cual) (sigue|hago|toca)\b/.test(raiz(pregunta))) return { respuesta: "Te llevo a lo que sigue.", accion: "siguiente" };
    const [mejor] = guia.temas.map((t) => ({ t, n: 3 * comunes(q, palabras(t.titulo)) + 2 * comunes(q, palabras(t.claves)) + .5 * comunes(q, palabras(t.texto)) })).sort((a, b) => b.n - a.n);
    if (mejor.n < 2) return { respuesta: "Eso no lo encontré en el manual. Prueba con otras palabras, por ejemplo «trigger», «proyector» o «ExamCard».", accion: "ninguna", duda: true };
    return { respuesta: mejor.t.texto, accion: mejor.t.accion };
  }
  const donde = () => {
    const d = pie.querySelector(".donde").children, p = [...pie.querySelectorAll("button.b.prim")].find(visible);
    const x = { seccion: NOMBRE[SECCION], sigue: d[0]?.textContent || "", detalle: d[1]?.textContent || "", boton: p?.textContent || "" };
    if (SECCION === "sesion") { x.tarea = document.querySelector("#rutina .sel span, #lista .sel span")?.textContent || ""; x.ajustes = `TR de ${$("aTr").value} s; ${$("aInicio").selectedOptions[0]?.textContent || ""}; ${$("aEquipo").selectedOptions[0]?.textContent || ""}`; }
    return x; // el código del participante no se manda
  };
  async function spark(datos, ms) {
    const cuerpo = new Blob([JSON.stringify(datos)], { type: "application/json" }), escritorio = !!(window.proyeccion || marco.proyeccion);
    let url = "/api/asistente", cabeceras = { "X-Bytes": String(cuerpo.size) };
    if (!escritorio) {
      const srv = leer(localStorage, "pf_servidor", {}), base = srv.url || (location.pathname.startsWith("/app/") ? location.origin : "");
      if (!base) throw new Error("sin servidor");
      url = base + url; cabeceras = { "X-Clave": srv.clave || "" };
    }
    const r = await fetch(url, { method: "POST", body: cuerpo, cache: "no-store", headers: cabeceras, signal: AbortSignal.any([AbortSignal.timeout(ms), pidiendo.signal]) });
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }
  async function preguntar(texto) {
    texto = texto.trim().slice(0, 500); if (!texto || ocupado) return;
    const antes = charla.map(({ de, texto: t }) => ({ de, texto: t }));
    // Callarse o hablar se hace aquí mismo; no depende de lo que conteste el modelo.
    const orden = claveVoz(texto), calla = /\b(callate|silenciate|no hables|deja de hablar)\b|^silencio$/.test(orden);
    if (Object.keys(voces).length && (calla || /^(elo )?(habla|hablame|activa (tu|la) voz|quiero (oirte|que hables))( elo)?( por favor)?$/.test(orden))) {
      anotar({ de: "yo", texto }); ponerVoz(!calla); contestar({ texto: calla ? "Listo, ya no hablo. Si me quieres oír otra vez, pulsa «Activar voz»." : "¿En qué te ayudo?" }); return;
    }
    anotar({ de: "yo", texto }); ocupado = true; pidiendo = new AbortController(); pose("piensa"); mira = [.3, -1]; mostrarCharla();
    let r = null;
    try { r = await spark({ pregunta: texto, charla: antes, donde: donde() }, 70000); if (typeof r.respuesta !== "string") r = null; } catch { /* sigue con el manual */ }
    if (pidiendo.signal.aborted) { ocupado = false; return; }
    conSpark = !!r; r = r || delManual(texto); ocupado = false;
    const lesion = r.lesion?.regiones?.every?.((x) => guia.regiones[x]) && r.lesion.regiones.length ? r.lesion : null;
    contestar(lesion ? { texto: enPalabras(lesion), lesion } : { texto: r.respuesta, accion: guia.acciones[r.accion] ? r.accion : "", duda: r.duda });
  }
  function contestar(m) { anotar({ de: "elo", ...m }); pose(m.duda ? "duda" : "e", m.duda ? 5000 : 0); mira = [.2, -.7]; cerrarOjos(); empujar("hy", -110); if (!enCorrida() && !globo.hidden) { mostrarCharla(); habla(m.texto); } }
  const decir = (texto) => { anotar({ de: "elo", texto }); volver(); abrir(); habla(texto); };

  function ideas() {
    const T = (texto, tema) => ({ texto, tema }), sigue = { texto: "Llévame a lo que sigue", accion: "siguiente" }, tour = { texto: "Enséñame la app", accion: "recorrido" };
    if (SECCION === "planear") return [sigue, { texto: "Te digo dónde está la lesión y tú la marcas", escribe: "La lesión está en " }, T("¿De dónde salen los tiempos?", "tiempos"), tour];
    if (SECCION === "resultados") return [sigue, T("¿Qué archivos necesito?", "resultados"), T("No conecta la Spark", "spark"), { texto: "Ver un ejemplo en 3D", accion: "demo3d" }];
    if (document.body.dataset.modo === "editor") return [T("¿Cómo hago un paradigma mío?", "paradigma_propio"), tour];
    if (document.body.dataset.modo === "ajustes") return [T("¿Cómo conecto la Lumina?", "lumina"), T("¿Qué pasa si cambio el TR?", "tr"), T("La imagen no cabe en el espejo", "encuadre")];
    const falta = $("estadoTxt").textContent;
    const duda = /pantalla|proyec/i.test(falta) ? T("No aparece el proyector", "proyector") : /la F/.test(falta) ? T("El paciente la ve al revés", "orientacion") : /oiga/.test(falta) ? T("No se oye el audio", "audio") : /Philips|dinámicas/.test(falta) ? T("¿Cuántas dinámicas pongo?", "tr") : T("No llega el trigger", "trigger");
    return [sigue, duda, T("Quiero practicar sin resonador", "practicar"), tour];
  }
  function mostrarCharla() {
    const foco = document.activeElement?.closest?.(".elo-globo"), escrito = globo.querySelector("input")?.value || "";
    globo.className = "elo-globo"; globo.style.visibility = ""; globo.replaceChildren();
    const c = crear("div", "elo-charla"); c.setAttribute("aria-live", "polite"); c.tabIndex = -1;
    if (!charla.length) c.append(crear("p", "", "¿En qué te ayudo?"));
    charla.forEach((m, i) => {
      c.append(crear("p", m.de, m.texto));
      if (i !== charla.length - 1 || m.de !== "elo") return;
      const f = crear("div", "fila");
      if (m.lesion) f.append(boton(yaMarcadas() ? "Cambiar lo que está marcado" : "Marcar en el plan", () => (SECCION === "planear" ? marcarLesion(m.lesion) : mandar("planear", { lesion: m.lesion })), "b prim"));
      else if (m.accion) f.append(boton(m.accion === "recorrido" ? "Empezar" : "Llévame ahí", () => llevar(m.accion), "b prim"));
      if (f.childNodes.length) c.append(f);
    });
    if (ocupado) c.append(crear("p", "espera", "Déjame ver…"));
    globo.append(c);
    if (!charla.length) {
      const d = crear("div", "elo-ideas");
      for (const x of ideas()) d.append(boton(x.texto, () => {
        if (x.escribe) { const e = globo.querySelector("input"); e.value = x.escribe; e.focus(); return; }
        if (x.accion) return llevar(x.accion);
        const t = guia.temas.find((y) => y.id === x.tema);
        anotar({ de: "yo", texto: x.texto }); contestar({ texto: t.texto, accion: t.accion === "ninguna" ? "" : t.accion });
      }, ""));
      globo.append(d);
    }
    const form = crear("form"), caja = crear("input"); caja.type = "text"; caja.maxLength = 500; caja.autocomplete = "off"; caja.placeholder = "Escribe tu duda"; caja.setAttribute("aria-label", "Escribe tu duda"); caja.value = ocupado ? "" : escrito;
    caja.oninput = () => { mira = [-.35 + .95 * Math.min(1, caja.value.length / 32), -.85]; animar(); }; // lee lo que se le escribe
    const manda = boton("Preguntar", null, "b"); manda.type = "submit"; manda.disabled = ocupado; form.append(caja, manda);
    form.onsubmit = (e) => { e.preventDefault(); const t = caja.value; caja.value = ""; preguntar(t); };
    globo.append(form, crear("p", "pie-elo", (conSpark === false ? "Sin la Spark contesto con el manual." : "No escribas nombres de pacientes.")));
    if (charla.length) globo.lastChild.append(" ", boton("Borrar la charla", () => { charla = []; poner(sessionStorage, "elo_charla", charla); mostrarCharla(); }, "texto"));
    if (Object.keys(voces).length) {
      const b = boton(conVoz() ? "Silenciar" : "Activar voz", () => { ponerVoz(!conVoz()); mostrarCharla(); if (conVoz()) habla([...charla].reverse().find((m) => m.de === "elo" && buscaVoz(m.texto))?.texto || "¿En qué te ayudo?"); }, "texto");
      b.id = "eloVoz"; globo.lastChild.append(" ", b);
      if (conVoz() && conPaciente() && !aparte) globo.append(crear("p", "pie-elo", "Con la pantalla del paciente abierta me quedo callado, para que no me oiga. En Ajustes puedes elegir otra bocina."));
    }
    globo.hidden = false; acomodar(sobreLaBarra()); c.scrollTop = c.scrollHeight;
    if (foco || !globo.dataset.abierto) caja.focus({ preventScroll: true });
    globo.dataset.abierto = "1"; casa.setAttribute("aria-expanded", "true");
  }
  function abrir() {
    if (enCorrida()) return;
    if (tapada()) { const w = [...document.querySelectorAll("#protocolo, #postproceso")].find(visible)?.contentWindow; if (w?.Elo) { w.focus(); w.Elo.abrir(); } return; }
    if (figura.classList.contains("fuera")) volver();
    poner(localStorage, "elo_visto", true); mostrarCharla(); mira = [.2, -.7]; animar();
    if (!abrir.tibio && !ocupado) { abrir.tibio = true; pidiendo = new AbortController(); spark({ calentar: true }, 8000).then(() => (conSpark = true), () => { conSpark = false; abrir.tibio = false; }); }
  }
  function cerrar(foco = true) {
    callar(); if (globo.hidden) return;
    globo.hidden = true; delete globo.dataset.abierto; casa.setAttribute("aria-expanded", "false"); mira = [0, 0];
    if (foco && globo.contains(document.activeElement)) casa.focus({ preventScroll: true });
    animar();
  }

  // ---------- cuándo se mueve ----------
  casa.onclick = (e) => {
    empujar("q", 3.4); const estaba = !globo.hidden && !globo.classList.contains("nota"); if (estaba) cerrar(); else abrir();
    e.stopPropagation();
  };
  figura.addEventListener("click", (e) => { e.stopPropagation(); abrir(); });
  document.addEventListener("pointerdown", (e) => {
    if (globo.classList.contains("saludo")) { cerrar(false); return; }
    if (globo.contains(e.target) || figura.contains(e.target) || casa.contains(e.target)) return;
    if (figura.classList.contains("fuera")) volver(); else cerrar(false);
  }, true);
  window.addEventListener("keydown", (e) => {
    if (enCorrida()) return;
    if (e.key === "F1") { e.preventDefault(); e.stopImmediatePropagation(); if (!document.documentElement.classList.contains("elo-oculto") && !document.querySelector("dialog[open]")) abrir(); return; }
    if (e.key === "Escape" && (!globo.hidden || fuera)) { e.stopImmediatePropagation(); if (fuera) volver(); else cerrar(); return; }
    if (globo.contains(e.target)) e.stopImmediatePropagation(); // lo que se le escribe no es trigger ni botón
  }, true);
  let ojeada = 0;
  document.addEventListener("pointermove", (e) => {
    if (enCorrida() || forma !== "e" || fuera || viaje || !globo.hidden || calma.matches || e.timeStamp - ojeada < 60) return;
    ojeada = e.timeStamp; const dx = e.clientX - en.x, dy = e.clientY - en.y, l = Math.hypot(dx, dy) || 1, k = Math.min(1, l / 160); mira = [(dx / l) * k, (dy / l) * k]; animar();
  }, { passive: true });
  const libre = () => !(document.hidden || enCorrida() || calma.matches || !visible(casa));
  // Parpadea cada pocos segundos, a veces dos veces seguidas.
  const parpadear = () => { setTimeout(parpadear, 2400 + Math.random() * 4400); if (!libre()) return; cerrarOjos(); if (Math.random() < .22) setTimeout(cerrarOjos, 230); };
  setTimeout(parpadear, 3000);
  // En reposo hace muy poco, y sólo de vez en cuando: ladea la cabeza, mueve la punta o voltea a ver el botón que sigue.
  const GESTOS = [
    () => { ladeo = Math.random() < .5 ? -8 : 8; alza = 3; animar(); setTimeout(() => { ladeo = alza = 0; animar(); }, 900); },
    () => { mira = [1, .1]; alza = 4; animar(); setTimeout(cerrarOjos, 500); setTimeout(() => { mira = [0, 0]; alza = 0; animar(); }, 1300); },
    () => { empujar("q", 2.2); pose("saluda", 900); }
  ];
  let gesto = 0;
  const ocio = () => { setTimeout(ocio, 14000 + Math.random() * 16000); if (libre() && forma === "e" && globo.hidden && !fuera && !viaje) GESTOS[gesto++ % GESTOS.length](); };
  setTimeout(ocio, 16000);
  casa.addEventListener("pointerenter", () => { if (!enCorrida()) { alza = 4; empujar("hy", -60); } });
  casa.addEventListener("pointerleave", () => { alza = 0; if (!enCorrida()) animar(); });
  const reubicar = () => { figura.classList.toggle("sin-casa", !visible(casa)); if (!fuera && !viaje) { enCasa(); pintar(); if (!globo.hidden) acomodar(sobreLaBarra()); } };
  new ResizeObserver(reubicar).observe(pie); window.addEventListener("resize", reubicar); window.addEventListener("scroll", reubicar, { passive: true });

  /** Al prepararse la tarea se guarda; al terminar una corrida lo celebra. */
  let fase = document.body.dataset.fase, quieto = false;
  function alCambiarFase() {
    if (enCorrida() && quieto) { fase = document.body.dataset.fase; return; } // ya se guardó al preparar
    if ((casa.disabled = quieto = enCorrida())) { // en la corrida sólo queda vivo «Detener»
      callar(); boca = 0; pidiendo?.abort(); ocupado = false; clearTimeout(regreso); senalar.turno = (senalar.turno || 0) + 1;
      const f = document.activeElement; if (globo.contains(f) || f === casa) f.blur();
      viaje = fuera = null; globo.hidden = marca.hidden = true; delete globo.dataset.abierto; casa.setAttribute("aria-expanded", "false"); figura.classList.remove("fuera");
      vuelta++; forma = "e"; mira = [0, -.4]; P = FORMA.e.P.map((p) => [...p]); V = P.map(() => [0, 0]); Object.assign(S, S0, { my: -.4 }); alza = ladeo = 0; for (const k in SV) SV[k] = 0; enCasa(); pintar();
      casa.title = "Elo no se mueve durante la corrida";
    } else casa.title = "Pregúntale a Elo (F1)";
    const f = document.body.dataset.fase; if (f === fase) return;
    if (fase === "corriendo" && f === "fin") pose("listo", 3200);
    fase = f;
  }
  new MutationObserver(alCambiarFase).observe(document.body, { attributes: true, attributeFilter: ["data-fase"] });
  if (marco !== window) new MutationObserver(alCambiarFase).observe(marco.document.body, { attributes: true, attributeFilter: ["data-fase"] });

  // ---------- mostrarlo o no ----------
  const aplicar = () => { const no = leer(localStorage, "elo_oculto", false) === true; document.documentElement.classList.toggle("elo-oculto", no); if ($("aElo")) $("aElo").checked = !no; if (!no) reubicar(); };
  $("aElo")?.addEventListener("change", (e) => { poner(localStorage, "elo_oculto", !e.target.checked); cerrar(false); aplicar(); if (e.target.checked) pose("saluda", 2200); });
  window.addEventListener("storage", (e) => { if (e.key === "elo_oculto") aplicar(); if (e.key === "elo_voz") { if (!conVoz()) callar(); ajustesVoz(); } if (e.key === PEND && e.newValue) encargo(); });
  function ponerVoz(si) { poner(localStorage, "elo_voz", si); if (!si) callar(); ajustesVoz(); }
  /** Las bocinas de la computadora, por su nombre. El navegador sólo los da si tiene permiso; la app de escritorio sí. */
  async function ajustesVoz() {
    verBocinas();
    const v = $("aEloVoz"), s = $("aEloSalida"); if (!v) return;
    v.checked = conVoz(); v.closest("label").hidden = !Object.keys(voces).length; s.closest("label").hidden = $("notaEloVoz").hidden = !conVoz() || !Object.keys(voces).length;
    const l = (await bocinas()).filter((d) => !["default", "communications"].includes(d.deviceId));
    const o = (t, x) => { const e = crear("option", "", t); e.value = x; return e; };
    s.replaceChildren(o("La de la computadora", ""), ...l.map((d) => o(d.label, d.deviceId)));
    if (salida() && !l.some((d) => d.deviceId === salida())) s.append(o("La que elegiste no está conectada", salida()));
    s.value = salida();
  }
  if (SECCION === "sesion") {
    $("aEloVoz").onchange = (e) => { ponerVoz(e.target.checked); habla("¿En qué te ayudo?"); };
    $("aEloSalida").onchange = (e) => { poner(localStorage, "elo_salida", e.target.value); habla("¿En qué te ayudo?"); };
    navigator.mediaDevices?.addEventListener?.("devicechange", ajustesVoz);
    // Las otras secciones no saben si el paciente está conectado: ésta lo anota.
    const anotaPaciente = () => { try { if (conectada) localStorage.setItem(PAC, Date.now()); else localStorage.removeItem(PAC); } catch { /* sin almacén no hay voz */ } };
    anotaPaciente(); setInterval(anotaPaciente, 1000);
  }
  setInterval(async () => { if (son && conPaciente()) await verBocinas(); if (son && !puedeHablar()) callar(); }, 300);
  document.addEventListener("visibilitychange", () => { if (document.hidden) callar(); });
  aplicar(); ajustesVoz(); enCasa(); pintar();
  // Un iframe oculto no tiene medidas: cuando aparece se acomoda y revisa si le dejaron un encargo.
  new IntersectionObserver(() => { reubicar(); if (visible(casa)) encargo(); else if (tapada()) { volver(); cerrar(false); } }).observe(casa);
  window.addEventListener("focus", () => encargo(0));

  function saludar() {
    if (leer(localStorage, "elo_visto", false) || enCorrida() || !visible(casa) || document.querySelector("dialog[open]") || !globo.hidden || fuera) return;
    poner(localStorage, "elo_visto", true); pose("saluda", 5200);
    globo.className = "elo-globo nota saludo"; globo.replaceChildren(crear("p", "", "Hola, soy Elo. Si te atoras o no encuentras algo, haz clic en mí."));
    globo.hidden = false; acomodar(sobreLaBarra()); setTimeout(() => { if (globo.classList.contains("saludo")) cerrar(false); }, 9000);
  }
  if (SECCION === "sesion") setTimeout(saludar, 2600);
  window.Elo = { llevar, abrir, cerrar, volver, pose, preguntar, delManual, enCorrida, habla, buscaVoz, callar, get senalado() { return fuera?.el || null; }, get hablando() { return !!son; }, get boca() { return boca; } };
})();

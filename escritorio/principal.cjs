"use strict";
const { app, BrowserWindow, Menu, protocol, screen, session, ipcMain, dialog, powerSaveBlocker } = require("electron");
const path = require("node:path");
const fs = require("node:fs/promises");
const analisis = require("./analisis.cjs");
const paquetes = require("./paquetes.cjs");
const { version } = require("./package.json"); // la que está corriendo, no la del instalador

const mac = process.platform === "darwin";
const origen = "elocuente://app/";
const inicio = origen + "index.html", estimulos = origen + "paciente.html";
const webPreferences = { sandbox: true, contextIsolation: true, nodeIntegration: false,
  webSecurity: true, backgroundThrottling: false, spellcheck: false };
let consola, paciente, monitorProyeccion = null, vigilia = null;

app.setName("Elocuente");
protocol.registerSchemesAsPrivileged([{ scheme: "elocuente", privileges: {
  standard: true, secure: true, supportFetchAPI: true, stream: true
} }]);

// Mismo origen para ambas ventanas y para IndexedDB. No abre un puerto de red.
const tipos = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
  ".svg": "image/svg+xml", ".png": "image/png", ".mp3": "audio/mpeg" };
async function recurso(request) {
  const { url } = request;
  if (url.startsWith(origen + "api/")) return analisis.api(request);
  const archivo = url.slice(origen.length);
  const tipo = tipos[path.extname(archivo)];
  if (!url.startsWith(origen) || !tipo || !/^(?:marca\/(?:rc\/)?|fuentes\/|voz\/)?[\w.-]+$/.test(archivo))
    return new Response(null, { status: 404 });
  try {
    const contenido = await fs.readFile(path.join(__dirname, "web", archivo));
    const acceso = ["analisis.html", "copiloto.html"].includes(archivo) ? "connect-src 'self' blob:;" :
      archivo === "index.html" ? "connect-src 'self' blob:; frame-src 'self';" : "connect-src blob:;";
    return new Response(contenido, { headers: {
      "Content-Type": tipo, "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src data:; media-src 'self' data: blob:; base-uri 'none'; form-action 'none'; " + acceso
    } });
  } catch { return new Response(null, { status: 404 }); }
}

function esConsola(evento) {
  return consola && evento.sender === consola.webContents &&
    evento.senderFrame === evento.sender.mainFrame && evento.senderFrame.url === inicio;
}
const dirPaquetes = path.join(app.getPath("userData"), "actualizaciones");
const versiones = require("./actualizar.cjs").crear({ dir: dirPaquetes, version, ocupada: () => !!disponible(),
  avisar: e => { if (consola && !consola.isDestroyed()) consola.webContents.send("version", { ...e, vinculada: true }); } });
ipcMain.handle("version", async e => {
  if (!esConsola(e)) return null;
  let estrenada = "";
  try { if (paquetes.confirmar(dirPaquetes, version)) estrenada = JSON.parse(JSON.parse(await fs.readFile(path.join(dirPaquetes, `elocuente-${version}.json`), "utf8")).datos).notas; }
  catch { /* sin permisos de escritura: la app funciona igual */ }
  versiones.buscar();
  return { ...versiones.estado(), vinculada: !!analisis.deLaSpark, estrenada };
});
ipcMain.handle("buscar-version", async e => esConsola(e) ? { ...await versiones.buscar(true), vinculada: !!analisis.deLaSpark } : null);
ipcMain.handle("bajar-version", e => esConsola(e) && versiones.bajar());
ipcMain.handle("paciente-abierto", e => esConsola(e) && !!disponible());
ipcMain.handle("reiniciar", e => {
  if (!esConsola(e) || versiones.estado().fase !== "lista" || disponible()) return;
  session.defaultSession.flushStorageData();
  app.relaunch(); app.quit();
});
ipcMain.handle("conectar", (e, servidor, clave) => esConsola(e) && analisis.conectar(servidor, clave));
ipcMain.handle("personal", e => esConsola(e) && analisis.personal());
ipcMain.handle("guardar-previa", async (e, json) => {
  if (!esConsola(e) || typeof json!=="string" || json.length>46000000) return "error";
  try {
    const {version,dim,origen,paso,t1,mascara}=JSON.parse(json);
    if(version!=="elocuente-rm-1" || paso!==2 || !Array.isArray(dim) || dim.length!==3 ||
      !dim.every(n=>Number.isInteger(n) && n>=16 && n<=252) || !Array.isArray(origen) ||
      origen.length!==3 || !origen.every(Number.isFinite))return "error";
    const n=dim[0]*dim[1]*dim[2];
    if(![t1,mascara].every(s=>typeof s==="string"&&Buffer.from(s,"base64").length===n))return "error";
    const resultado=await dialog.showSaveDialog(consola,{
      title:"Guardar RM previa",message:"Contiene anatomía sensible. Usa almacenamiento autorizado y un nombre sin identificadores.",
      defaultPath:"RM-previa.eloc",filters:[{name:"RM previa de Elocuente",extensions:["eloc"]}]
    });
    if(resultado.canceled)return "cancelada";
    if(path.extname(resultado.filePath).toLowerCase()!==".eloc")return "error";
    await fs.writeFile(resultado.filePath,JSON.stringify({version,dim,origen,paso,t1,mascara}),{flag:"wx",mode:0o600});
    return "lista";
  } catch(error) {return error.code==="EEXIST"?"existe":"error";}
});
ipcMain.handle("demo3d", async e => {
  if (!esConsola(e)) return null;
  try {
    return JSON.parse(await fs.readFile(path.join(__dirname, "demo3d.json"), "utf8"));
  } catch { return null; }
});
ipcMain.handle("desconectar", e => { if (esConsola(e)) analisis.desconectar(); });
ipcMain.handle("informe", (e, id) => {
  if (!esConsola(e)) return false;
  const url = analisis.informe(id);
  if (!url) return false;
  // El reporte remoto no comparte el almacenamiento ni el puente de la consola.
  const aislada = session.fromPartition("reporte-" + id, { cache: false });
  aislada.setCertificateVerifyProc((r, responder) => {
    // Sólo en esta ventana aislada y sólo para el certificado exacto del servidor emparejado.
    responder(analisis.certificadoInforme(url, r.hostname, r.certificate.data) ? 0 : -3);
  });
  aislada.setPermissionRequestHandler((_wc, _tipo, responder) => responder(false));
  aislada.setPermissionCheckHandler(() => false);
  aislada.webRequest.onBeforeRequest((r, resolver) => {
    resolver({ cancel: !r.url.startsWith(url) && !/^(data|blob):/.test(r.url) });
  });
  const informe = new BrowserWindow({ ...consola.getBounds(), backgroundColor: "#17222f",
    webPreferences: { ...webPreferences, session: aislada } });
  bloquearNavegacion(informe, url);
  informe.loadURL(url).catch(() => {
    if (!informe.isDestroyed()) informe.close();
    dialog.showErrorBox("Reporte", "No se pudo abrir el reporte. Comprueba la conexión con la Spark.");
  });
  return true;
});
function monitorConsola() { return screen.getDisplayMatching(consola.getBounds()).id; }
function disponible() { return paciente && !paciente.isDestroyed(); }
function proyeccionNativa(activar, destino) {
  // Encima de todo sólo si está en otro monitor: ni avisos, ni Dock, ni barra de menús sobre el estímulo,
  // y sin riesgo de tapar la consola.
  // Recién movida, la ventana puede informar todavía su posición anterior: vale el monitor elegido.
  const monitor = destino ?? screen.getDisplayMatching(paciente.getBounds()).id;
  const aparte = activar && monitor !== monitorConsola();
  // En macOS la pantalla completa simple mantiene la consola en el mismo escritorio.
  if (mac) paciente.setSimpleFullScreen(activar);
  else paciente.setFullScreen(activar);
  paciente.setAlwaysOnTop(aparte, "screen-saver");
  monitorProyeccion = aparte ? monitor : null;
  avisarProyeccion(activar);
}
function avisarProyeccion(activa, motivo = "") {
  if (consola && !consola.isDestroyed()) consola.webContents.send("proyeccion", { activa, motivo });
}
// Mientras la pantalla del paciente exista, ni ella ni la computadora se duermen.
function despierto(activar) {
  if (activar && vigilia === null) vigilia = powerSaveBlocker.start("prevent-display-sleep");
  if (!activar && vigilia !== null) { powerSaveBlocker.stop(vigilia); vigilia = null; }
}

ipcMain.handle("pantallas", e => {
  if (!esConsola(e)) return [];
  const mia = monitorConsola();
  return screen.getAllDisplays().map(({ id, label, size, internal }) =>
    ({ id, nombre: label, ancho: size.width, alto: size.height, mia: id === mia, interna: internal }));
});
ipcMain.handle("proyectar", (e, id) => {
  if (!esConsola(e) || !disponible() || paciente.webContents.getURL() !== estimulos) return false;
  if (id !== null) {
    const monitor = screen.getAllDisplays().find(m => m.id === id);
    if (!monitor || monitor.id === monitorConsola()) return false;
    if (paciente.isFullScreen() || (mac && paciente.isSimpleFullScreen())) {
      if (screen.getDisplayMatching(paciente.getBounds()).id !== id) return false;
    } else {
      paciente.setBounds(monitor.bounds);
      // Entre monitores con distinta escala, Windows recalcula el tamaño al cruzar: se fija otra vez.
      paciente.setBounds(monitor.bounds);
    }
  }
  if (id === null) { paciente.show(); proyeccionNativa(true); return true; } // mismo monitor: queda al frente
  paciente.showInactive();
  proyeccionNativa(true, id);
  // El teclado se queda en la consola: Espacio, el trigger y los botones llegan desde ahí con su hora exacta.
  consola.focus();
  return true;
});

function bloquearNavegacion(ventana, inicial) {
  ventana.webContents.on("will-navigate", (e, url) => {
    if (url !== inicial || ventana.webContents.getURL()) e.preventDefault();
  });
  ventana.webContents.on("will-attach-webview", e => e.preventDefault());
  ventana.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
}
function actualizar() { if (consola) consola.webContents.send("pantallas-cambiaron"); }

function abrir() {
  if (consola) { consola.show(); return; }
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  consola = new BrowserWindow({
    width: Math.min(1480, width), height: Math.min(960, height),
    minWidth: Math.min(1000, width), minHeight: Math.min(620, height),
    show: false, backgroundColor: "#17222f",
    ...(mac ? { titleBarStyle: "hiddenInset", trafficLightPosition: { x: 18, y: 20 } } : {}),
    webPreferences: { ...webPreferences, preload: path.join(__dirname, "puente.cjs") }
  });
  bloquearNavegacion(consola, inicio);
  consola.webContents.setWindowOpenHandler(({ url, frameName }) => {
    if (url !== estimulos || frameName !== "pf_paciente" || disponible()) return { action: "deny" };
    return { action: "allow", overrideBrowserWindowOptions: {
      backgroundColor: "#000000", autoHideMenuBar: true, webPreferences
    } };
  });
  consola.webContents.on("did-create-window", hija => {
    paciente = hija;
    despierto(true);
    Menu.getApplicationMenu().getMenuItemById("pantalla").enabled = true;
    bloquearNavegacion(hija, estimulos);
    hija.webContents.on("before-input-event", (e, tecla) => {
      if (tecla.type !== "keyDown" || tecla.key !== "Escape") return;
      if (mac ? hija.isSimpleFullScreen() : hija.isFullScreen()) proyeccionNativa(false);
    });
    if (!mac) hija.on("leave-full-screen", () => { hija.setAlwaysOnTop(false); monitorProyeccion = null; avisarProyeccion(false); });
    hija.on("closed", () => { paciente = null; monitorProyeccion = null; despierto(false); Menu.getApplicationMenu().getMenuItemById("pantalla").enabled = false; });
  });
  consola.on("focus", () => versiones.buscar());
  consola.on("moved", actualizar);
  consola.once("ready-to-show", () => consola.show());
  consola.on("closed", () => {
    analisis.desconectar();
    consola = null;
    if (disponible()) paciente.close();
  });
  consola.loadURL(inicio);
}

async function buscarDesdeMenu() {
  abrir();
  const { fase, nueva, notas } = await versiones.buscar(true);
  if (["nueva", "lista", "error"].includes(fase)) {
    const { response } = await dialog.showMessageBox(consola, { message: `Hay una versión nueva, la ${nueva}`, detail: notas, buttons: ["Actualizar", "Ahora no"], defaultId: 0, cancelId: 1 });
    if (response === 0) consola?.webContents.send("actualizar-ya");
  } else dialog.showMessageBox(consola, { buttons: ["Entendido"], message: disponible() ? "Cierra la pantalla del paciente para buscar actualizaciones." :
    fase === "reinstalar" ? `La versión ${nueva} necesita que instales la app otra vez.` : fase === "sin-respuesta" ? "La Spark no respondió. Revisa Tailscale." :
    fase === "bajando" ? "La actualización se está descargando." : `Tienes la versión más reciente, la ${version}.` });
}
function menu() {
  app.setAboutPanelOptions({ applicationName: "Elocuente", applicationVersion: version, version: "",
    copyright: "RadCortex · Demostración de estímulos para fMRI" });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: "Elocuente", submenu: [
      { label: "Acerca de Elocuente", click: () => app.showAboutPanel() },
      { label: "Buscar actualizaciones…", visible: !!analisis.deLaSpark, click: buscarDesdeMenu },
      { type: "separator" }, { role: "hide", label: "Ocultar Elocuente" },
      { role: "quit", label: "Salir de Elocuente" }
    ] },
    { label: "Edición", submenu: ["undo", "redo", "cut", "copy", "paste", "selectAll"].map((role, i) =>
      ({ role, label: ["Deshacer", "Rehacer", "Cortar", "Copiar", "Pegar", "Seleccionar todo"][i] })) },
    { label: "Ventana", submenu: [
      { label: "Mostrar consola", click: abrir },
      { label: "Mostrar pantalla del paciente", click: () => {
        if (disponible()) paciente.show();
        else if (consola) consola.show();
      }, enabled: false, id: "pantalla" },
      { type: "separator" }, { role: "minimize", label: "Minimizar" }, { role: "close", label: "Cerrar" }
    ] },
    { label: "Ayuda", submenu: [{ label: "Ensayar con un proyector", click: () => dialog.showMessageBox({
      message: "Prueba de proyector", buttons: ["Entendido"],
      detail: "En Pantallas, extiende el escritorio al proyector. En Sesión elige «Prueba de proyector» y pulsa «Proyectar al paciente». Cuando veas las instrucciones, pulsa Espacio para iniciar a mano. Si pulsas «Preparar» con inicio por trigger, se esperará el primer pulso; Espacio también puede iniciarla.\n\nEsc sale de pantalla completa. Usa «Detener» en la consola para interrumpir la corrida y descargar los archivos."
    }) }] }
  ]));
}
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => consola?.show());
  app.whenReady().then(() => {
    protocol.handle("elocuente", recurso);
    const ses = session.defaultSession;
    // La consola sólo puede usar el puerto serie; la pantalla del paciente, sólo la pantalla completa.
    const permitido = (wc, permiso) => permiso === "fullscreen" ? !!paciente && wc === paciente.webContents :
      permiso === "serial" && !!consola && wc === consola.webContents;
    ses.setPermissionRequestHandler((wc, permiso, responder) => responder(permitido(wc, permiso)));
    // «media» y «speaker-selection» sólo sirven aquí para nombrar las bocinas y elegir por cuál habla Elo: pedir el micrófono o la cámara se sigue negando arriba.
    ses.setPermissionCheckHandler((wc, permiso) => permitido(wc, permiso) || ["media", "speaker-selection"].includes(permiso) && !!consola && wc === consola.webContents);
    // La Lumina usa un convertidor USB de FTDI (0x0403). No se ofrece ningún otro puerto.
    const deFTDI = p => [parseInt(p.vendorId, 10), parseInt(p.vendorId, 16)].includes(0x0403);
    ses.setDevicePermissionHandler(({ deviceType, device }) => deviceType === "serial" && (device.vendorId === undefined || deFTDI(device)));
    ses.on("select-serial-port", async (e, puertos, wc, elegir) => {
      e.preventDefault();
      const buenos = puertos.filter(deFTDI);
      if (buenos.length < 2) return elegir(buenos[0]?.portId || "");
      const nombres = buenos.map(p => p.displayName || p.portName);
      const { response } = await dialog.showMessageBox(consola, { message: "¿Cuál es la Lumina?", buttons: [...nombres, "Cancelar"], cancelId: nombres.length });
      elegir(buenos[response]?.portId || "");
    });
    // Si se cae el proyector, el sistema pasa su ventana al monitor que queda. Sin esto taparía la consola.
    screen.on("display-removed", (_e, m) => {
      if (m.id !== monitorProyeccion || !disponible()) return;
      proyeccionNativa(false);
      paciente.setBounds({ ...consola.getBounds(), width: 640, height: 400 });
      consola.show();
      avisarProyeccion(false, "desconectado");
    });
    for (const evento of ["display-added", "display-removed", "display-metrics-changed"])
      screen.on(evento, actualizar);
    menu();
    abrir();
    app.on("activate", abrir);
  });
  app.on("window-all-closed", () => { if (!mac) app.quit(); });
}

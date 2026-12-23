// Elo en la app instalada: conversa a través del proceso principal, pasa entre los iframes y no se mete en la corrida.
"use strict";
const assert = require("node:assert/strict");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { randomUUID } = require("node:crypto");
const { _electron } = require("playwright");
const { expect } = require("playwright/test");

const perfil = fs.mkdtempSync(path.join(os.tmpdir(), "elocuente-elo-"));
const secreto = randomUUID(), pedidos = [];
let respuesta = { respuesta: "Se escribe en Ajustes.", accion: "tr", lesion: null };
const api = http.createServer(async (req, res) => {
  const trozos = []; for await (const t of req) trozos.push(t);
  if (req.headers["x-clave"] !== secreto) { res.writeHead(401); res.end(); return; }
  res.setHeader("Content-Type", "application/json");
  if (req.url === "/api/salud") return res.end(JSON.stringify({ ok: true, demo: false, pacs: false }));
  if (req.url === "/api/asistente") {
    const q = JSON.parse(Buffer.concat(trozos)); pedidos.push(q);
    return res.end(JSON.stringify(q.calentar ? { ok: true } : respuesta));
  }
  res.writeHead(404); res.end();
});
/** Cuántos Elos se ven en toda la ventana: siempre uno. */
const cuantos = async (c) => (await Promise.all(c.frames().map(async (f) => { const m = f === c.mainFrame() ? null : await f.frameElement(); return m && !(await m.isVisible()) ? 0 : f.locator(".elo-figura").filter({ visible: true }).count(); }))).reduce((a, b) => a + b, 0);
const nota = (donde) => donde.locator(".elo-globo.nota:not([hidden])");

async function probar() {
  await new Promise((ok, fallo) => api.once("error", fallo).listen(0, "localhost", ok));
  const app = await _electron.launch({ executablePath: path.resolve(process.argv[2]), args: [path.resolve(process.argv[3]), "--user-data-dir=" + perfil, "--use-fake-device-for-media-stream"] });
  try {
    const c = await app.firstWindow(), errores = [];
    c.setDefaultTimeout(8000);
    c.on("pageerror", (e) => errores.push(e.message));
    c.on("console", (m) => { if (/Content Security Policy|Refused to/.test(m.text())) errores.push(m.text()); });
    await c.waitForSelector("#lista .par"); await c.evaluate(() => document.querySelector("#splash")?.click());
    await expect(c.locator("#elo")).toBeVisible();
    const preguntar = async (donde, texto) => { await donde.locator(".elo-globo textarea").fill(texto); await donde.locator(".elo-globo textarea").press("Enter"); await expect(donde.locator(".elo-charla .espera")).toHaveCount(0, { timeout: 12000 }); };

    // Sin conexión: el manual.
    await c.click("#elo"); await preguntar(c, "no llega el trigger");
    await expect(c.locator(".elo-charla .elo").last()).toContainText("Probar botones y trigger");
    await expect(c.locator(".elo-globo")).toContainText("Sin la Spark");
    console.log("OK sin la Spark contesta con el manual"); await c.keyboard.press("Escape");

    // La voz sale de los archivos de la app; el micrófono sigue negado.
    // Las grabaciones no van en el repositorio: sin ellas no debe ofrecer la voz.
    const conVoz = await c.evaluate(() => !!window.VozElo); await c.click("#elo"); assert.equal(await c.locator("#eloVoz").count(), conVoz ? 1 : 0);
    if (conVoz) { await c.click("#eloVoz"); await c.waitForFunction(() => Elo.hablando); await c.waitForFunction(() => Elo.boca > .3); await c.click("#eloVoz"); assert.equal(await c.evaluate(() => Elo.hablando), false); }
    assert.match(await c.evaluate(() => navigator.mediaDevices.getUserMedia({ audio: true }).then(() => "permitido", (e) => e.name)), /NotAllowed/);
    assert.ok((await c.evaluate(async () => (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audiooutput" && d.label).length)) > 0);
    console.log(conVoz ? "OK habla con sus grabaciones, ofrece las bocinas y no abre el micrófono" : "OK sin grabaciones no ofrece la voz, y no abre el micrófono"); await c.keyboard.press("Escape");

    // Conexión con clave desde Resultados; la misma conexión sirve en las tres secciones.
    await c.click("#irPostproceso"); const post = c.frameLocator("#postproceso");
    await post.locator("#srvUrl").fill("http://localhost:" + api.address().port); await post.locator("#srvClave").fill(secreto); await post.locator("#bConectar").click();
    await expect(post.locator("#srvEstado")).toContainText("conectado");
    await expect(post.locator("#elo")).toBeVisible();
    for (const [id, marcoId] of [["#irPostproceso", "#postproceso"], ["#irProtocolo", "#protocolo"], ["#irParadigmas", null], ["#irProtocolo", "#protocolo"]]) {
      await c.click(id); const d = marcoId ? c.frameLocator(marcoId) : c; await expect(d.locator("#elo")).toBeVisible();
      await expect.poll(() => cuantos(c), { message: id }).toBe(1);
    }
    await c.focus("#irProtocolo"); await c.keyboard.press("F1"); await expect(c.frameLocator("#protocolo").locator(".elo-globo")).toBeVisible(); await expect(c.locator(".elo-globo")).toBeHidden();
    await c.keyboard.press("Escape"); await expect(c.frameLocator("#protocolo").locator(".elo-globo")).toBeHidden();
    console.log("OK hay un solo Elo a la vista en cada sección y F1 abre el que toca");
    await c.click("#irParadigmas"); await c.fill("#aSujeto", "P-SECRETO"); await c.dispatchEvent("#aSujeto", "change");
    await c.click("#elo"); await preguntar(c, "¿dónde va el TR?");
    await expect(c.locator(".elo-charla .elo").last()).toHaveText(respuesta.respuesta);
    assert.ok(pedidos.some((q) => q.calentar)); assert.ok(!JSON.stringify(pedidos).includes("P-SECRETO")); assert.equal(pedidos.at(-1).donde.seccion, "Sesión");
    assert.ok(await c.locator(".elo-ideas button").count() > 0); await expect(c.locator(".elo-globo textarea")).toBeFocused(); await expect(c.locator(".elo-globo")).not.toContainText("Borrar");
    console.log("OK con la Spark contesta el modelo, no viaja el código y se puede seguir preguntando");
    await c.click(".elo-charla .prim"); await expect(nota(c)).toContainText("TR"); await expect(c.locator("#aTr")).toBeVisible();

    // De Sesión a Planear, con la lesión descrita en palabras.
    respuesta = { respuesta: "x", accion: "region", lesion: { lado: "der", regiones: ["motor", "ams"] } };
    await c.mouse.click(600, 20); await c.click("#elo"); await preguntar(c, "lesión en la mano derecha y motora suplementaria");
    await c.click(".elo-charla .prim");
    const plan = c.frameLocator("#protocolo");
    await expect(nota(plan)).toContainText("ya está marcado", { timeout: 9000 });
    await expect(plan.locator("#regiones input:checked")).toHaveCount(2); await expect(plan.locator("#hemisferio")).toHaveValue("der");
    await expect(plan.locator("#bRutina")).toBeEnabled();
    console.log("OK marca la lesión en Planear cuando se acepta desde otra sección");

    // Lo que sólo existe en la app de escritorio.
    const marco = (id) => c.frames().find((f) => f.url().includes(id));
    await marco("copiloto").evaluate(() => { Elo.volver(); void Elo.llevar("rm_previa"); }); await expect(nota(plan)).toContainText("resonancia previa");
    await marco("copiloto").evaluate(() => { Elo.volver(); void Elo.llevar("demo3d"); });
    await expect(nota(post)).toContainText("Es público", { timeout: 9000 }); await expect(c.locator("#irPostproceso")).toHaveAttribute("aria-current", "page");
    for (const a of ["servidor", "corridas", "t1", "difusion", "lesion", "analizar"]) {
      await marco("analisis").evaluate((x) => { Elo.volver(); void Elo.llevar(x); }, a); await expect(nota(post)).toBeVisible();
    }
    console.log("OK llega a la RM previa, a la demostración 3D y a todo Resultados");

    // Corrida: se guarda y no toma teclas.
    await c.click("#irParadigmas"); await c.setInputFiles("#archivo", { name: "p.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({ nombre: "Prueba corta", instrucciones: "Mira la cruz", secuencia: [{ condicion: "tarea", duracion: 1.4, estimulo: { clase: "texto", texto: "YA" } }] })) });
    await expect(c.locator("#nombre")).toHaveText("Prueba corta");
    const abre = app.waitForEvent("window"); await c.click("#bAbrir"); const p = await abre;
    await c.waitForFunction(() => conectada && ultimoEstado?.estado === "listo"); await c.bringToFront();
    await c.click("#elo"); await expect(c.locator(".elo-globo")).toBeVisible();
    await c.evaluate(() => enviar({ t: "armar" })); await expect(c.locator(".elo-globo")).toBeHidden();
    await expect(c.locator("#elo")).toBeDisabled(); await c.click("#elo", { force: true }); await expect(c.locator(".elo-globo")).toBeHidden();
    await c.keyboard.press("s"); await c.waitForFunction(() => document.body.dataset.fase === "corriendo");
    await c.waitForFunction(() => document.body.dataset.fase === "fin", null, { timeout: 9000 });
    assert.equal(await p.evaluate(() => !!window.Elo), false);
    console.log("OK en la corrida no se abre y el trigger entra con él en pantalla");
    assert.deepEqual(errores, []);
    console.log("OK sin errores ni bloqueos de seguridad");
  } finally { await app.close().catch(() => {}); api.close(); api.closeAllConnections(); fs.rmSync(perfil, { recursive: true, force: true }); }
}
probar().catch((e) => { console.error(e); process.exit(1); });

// Prueba con datos artificiales y una API efímera en esta computadora.
"use strict";
const assert = require("node:assert/strict");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { randomUUID } = require("node:crypto");
const { _electron } = require("playwright");
const { expect } = require("playwright/test");

const perfil = fs.mkdtempSync(path.join(os.tmpdir(), "elocuente-post-"));
const secreto = randomUUID(), id = "a".repeat(16);
const recibidos = new Map();
const api = http.createServer(async (req, res) => {
  const trozos = [];
  for await (const trozo of req) trozos.push(trozo);
  const ruta = req.url;
  const json = datos => { res.setHeader("Content-Type", "application/json"); res.end(JSON.stringify(datos)); };
  if (ruta === "/casos/" + id + "/reporte/") {
    res.setHeader("Content-Type", "text/html");
    res.end("<h1>Reporte de prueba</h1>");
    return;
  }
  if (req.headers["x-clave"] !== secreto) { res.writeHead(401); res.end(); return; }
  recibidos.set(ruta, Buffer.concat(trozos));
  if (ruta === "/api/salud") return json({ok:true, demo:true, pacs:false});
  if (ruta === "/api/casos") return json({id});
  if (ruta.endsWith("/estado")) {
    const ahora = Date.now()/1000;
    return json({estado:"listo", etapas:[], inicio:ahora-1, fin:ahora, ahora, reporte_url:"/casos/"+id+"/reporte/"});
  }
  if (req.method === "PUT" || ruta.endsWith("/analizar")) return json({ok:true});
  res.writeHead(404); res.end();
});

async function probar() {
  await new Promise((ok, fallo) => api.once("error", fallo).listen(0, "localhost", ok));
  const app = await _electron.launch({
    executablePath: path.resolve(process.argv[2]),
    args:[path.resolve(process.argv[3]), "--user-data-dir=" + perfil]
  });
  try {
    const c = await app.firstWindow();
    c.setDefaultTimeout(7000);
    const errores = [];
    c.on("pageerror", err => errores.push(err.message));
    await c.waitForSelector("#lista .par");
    await c.evaluate(() => document.querySelector("#splash")?.click());
    await c.click("#irProtocolo");
    const cop = c.frameLocator("#protocolo");
    await expect(cop.locator("#regiones input:checked")).toHaveCount(0);
    for (const region of ["motor", "broca"]) await cop.locator('#regiones input[value="' + region + '"]').check();
    await cop.locator("#menuPlan > summary").click(); await cop.locator("#guardarPlan").click();
    await cop.locator("#tituloPlan").fill("Prueba local");
    await cop.locator("#confirmarPlan").click();
    await expect(cop.locator("#misProtocolos option")).toHaveCount(2);
    await cop.locator("#nuevoPlan").click();
    await expect(cop.locator("#regiones input:checked")).toHaveCount(0);
    await cop.locator("#misProtocolos").selectOption({label:"Prueba local"});
    await expect(cop.locator("#regiones input:checked")).toHaveCount(2);
    console.log("OK guardar, reiniciar y recuperar un protocolo");
    await c.click("#irParadigmas");
    const prueba = { nombre: "Prueba de conexión", instrucciones: "Mira la cruz",
      secuencia:[{ condicion:"mano", duracion:0.9, estimulo:{clase:"texto",texto:"MANO"}}] };
    await c.setInputFiles("#archivo", {name:"prueba.json", mimeType:"application/json", buffer:Buffer.from(JSON.stringify(prueba))});
    await expect(c.locator("#nombre")).toHaveText(prueba.nombre);
    const abre = app.waitForEvent("window",{timeout:6500});
    await c.click("#bAbrir");
    const p = await abre;
    await c.waitForFunction(() => conectada && ultimoEstado?.estado === "listo");
    await c.bringToFront();
    await c.keyboard.press("Space");
    await c.waitForFunction(() => JSON.parse(localStorage.getItem("pf_corridas") || "[]").length === 1);
    assert.equal(await c.evaluate(() => JSON.parse(localStorage.getItem("pf_corridas"))[0].pulsos[0].origen), "manual_espacio");
    console.log("OK Espacio tras Abrir en ventana");
    await c.click("#irPostproceso");
    const a = c.frameLocator("#postproceso");
    const url = a.locator("#srvUrl"), input = a.locator("#srvClave");
    await expect(a.locator("#corridas .serie")).toHaveCount(1);
    await url.fill("https://example.invalid");
    await input.fill(randomUUID());
    await a.locator("#bConectar").click();
    await expect(a.locator("#srvNota")).toContainText("Tailscale");
    assert.equal(recibidos.size, 0);
    await url.fill("http://localhost:" + api.address().port);
    await input.fill(randomUUID()); await a.locator("#bConectar").click();
    await expect(a.locator("#srvNota")).toContainText("incorrecta");
    await input.fill(secreto); await a.locator("#bConectar").click();
    await expect(a.locator("#srvEstado")).toHaveText("Servidor conectado");
    assert.equal(await c.evaluate(s => JSON.stringify(localStorage).includes(s), secreto), false);
    await expect(input).toHaveValue("");
    await expect(url).toHaveAttribute("readonly", "");
    console.log("OK destino permitido, clave errónea rechazada y conexión sin persistir credenciales");
    const archivos = {t1:Buffer.alloc(6123,33), bold0:Buffer.alloc(1100003,82)};
    for (const [rol, bytes] of Object.entries(archivos)) {
      const f = path.join(perfil, rol + ".dcm");
      fs.writeFileSync(f, bytes);
      await a.locator('[data-rol="'+rol+'"] input[data-k="arch"]').setInputFiles(f);
    }
    await c.click("#irParadigmas");
    await c.click("#lista button.par.sel");
    await p.waitForFunction(() => estado === "listo");
    await p.bringToFront();
    await p.keyboard.press("Space");
    await c.waitForFunction(() => JSON.parse(localStorage.getItem("pf_corridas")).length === 2);
    await c.bringToFront();
    await c.click("#irPostproceso");
    await expect(a.locator("#corridas .serie")).toHaveCount(2);
    await expect(a.locator('[data-rol="bold0"] .que')).toHaveText("sin elegir");
    await expect(a.locator('[data-rol="bold1"] .que')).toContainText("1 archivo");
    await a.locator('#corridas input[aria-label="Usar esta corrida"]').first().uncheck();
    c.once("dialog", d => d.accept());
    await a.locator("#bLimpiar").click();
    await expect(a.locator("#corridas .serie")).toHaveCount(1);
    await expect(a.locator('[data-rol="bold0"] .que')).toContainText("1 archivo");
    console.log("OK Espacio en paciente y correspondencia BOLD al agregar y quitar corridas");
    await a.locator("#bAnalizar").click();
    await expect(a.locator("#tit")).toHaveText("Reporte listo",{timeout:10000});
    const caso = JSON.parse(recibidos.get("/api/casos"));
    assert.equal(caso.corridas.length, 1);
    assert.ok(caso.corridas[0].events_tsv.includes("mano"));
    for (const [rol, bytes] of Object.entries(archivos)) {
      const entrada = recibidos.get("/api/casos/" + id + "/archivos/" + rol + "/" + rol + ".dcm");
      assert.ok(entrada?.equals(bytes), "No coincide el archivo de " + rol);
    }
    assert.ok(recibidos.has("/api/casos/" + id + "/analizar"));
    const informe = app.waitForEvent("window",{timeout:7000});
    await a.locator("#bAbrir").click();
    const visor = await informe;
    await expect(visor.locator("h1")).toHaveText("Reporte de prueba");
    assert.equal(await visor.evaluate(()=>typeof window.proyeccion), "undefined");
    await visor.close();
    await expect(a.locator("#bDesconectar")).toBeHidden(); await a.locator("#servidor > summary").click(); // ya conectado, los campos quedan plegados
    await a.locator("#bDesconectar").click();
    await expect(a.locator("#bAnalizar")).toBeDisabled();
    await p.close();
    assert.deepEqual(errores, []);
    console.log("OK eventos reales de la prueba, transferencia de archivos sintéticos, estado y reporte aislado");
  } finally { await app.close(); }
}
probar().catch(error => { console.error(error.message); process.exitCode = 1; }).finally(() => api.close());

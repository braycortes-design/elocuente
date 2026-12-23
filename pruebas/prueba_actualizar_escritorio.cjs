// Actualización de punta a punta: la app avisa, baja, se reinicia sola en la versión nueva y conserva los datos. Un paquete
// alterado no se instala y una versión que no abre regresa a la anterior. Con una Spark simulada y un certificado de prueba.
"use strict";
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs"), https = require("node:https"), os = require("node:os"), path = require("node:path");
const { _electron } = require("playwright");
const { expect } = require("playwright/test");

const RAIZ = path.resolve(__dirname, "..");
const T = fs.mkdtempSync(path.join(os.tmpdir(), "elocuente-actualizar-")), perfil = path.join(T, "perfil"), publicado = path.join(T, "publicado");
const dir = path.join(perfil, "actualizaciones"), base = path.join(T, "base");
const pausa = ms => new Promise(ok => setTimeout(ok, ms));
const estado = () => { try { return JSON.parse(fs.readFileSync(path.join(dir, "estado.json"), "utf8")); } catch { return {}; } };

function certificado(nombre) {
  const [llave, cert] = ["key", "pem"].map(x => path.join(T, nombre + "." + x));
  execFileSync("openssl", ["req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "1", "-subj", "/CN=Prueba",
    "-addext", "subjectAltName=IP:127.0.0.1", "-addext", "extendedKeyUsage=serverAuth", "-keyout", llave, "-out", cert], { stdio: "ignore" });
  return { llave, cert };
}
/** Empaca una carpeta en formato asar: índice JSON y después los archivos, uno tras otro. */
function asar(carpeta, destino) {
  const trozos = []; let posicion = 0;
  const leer = d => ({ files: Object.fromEntries(fs.readdirSync(d, { withFileTypes: true }).map(x => {
    const r = path.join(d, x.name); if (x.isDirectory()) return [x.name, leer(r)];
    const c = fs.readFileSync(r), f = { size: c.length, offset: String(posicion) }; trozos.push(c); posicion += c.length; return [x.name, f];
  })) });
  const indice = Buffer.from(JSON.stringify(leer(carpeta))), relleno = Buffer.alloc((4 - indice.length % 4) % 4), n = indice.length + relleno.length;
  const cab = Buffer.alloc(16); [4, n + 8, n + 4, indice.length].forEach((v, i) => cab.writeUInt32LE(v, i * 4));
  fs.writeFileSync(destino, Buffer.concat([cab, indice, relleno, ...trozos]));
}
/** Publica una versión con las mismas funciones que usa escritorio/publicar.py. */
function publicar(version, notas, { cambiar = () => {}, llave = buena.llave } = {}) {
  const c = path.join(T, "v" + version); fs.cpSync(base, c, { recursive: true });
  const j = JSON.parse(fs.readFileSync(path.join(c, "package.json"), "utf8")); j.version = version; fs.writeFileSync(path.join(c, "package.json"), JSON.stringify(j));
  cambiar(c); asar(c, c + ".asar");
  execFileSync("python3", ["-B", "-c", "import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);import publicar as p;p.dejar(Path(sys.argv[2]),sys.argv[3],sys.argv[4],Path(sys.argv[5]),sys.argv[6])",
    path.join(RAIZ, "escritorio"), c + ".asar", version, notas, publicado, llave]);
}
const buena = certificado("spark"), ajena = certificado("ajena");
const servidor = https.createServer({ key: fs.readFileSync(buena.llave), cert: fs.readFileSync(buena.cert) }, (req, res) => {
  assert.equal(req.headers["x-elocuente"], "escritorio");
  if (req.url === "/api/salud") return res.end(JSON.stringify({ ok: true, demo: false, pacs: false }));
  const v = /^\/api\/version(?:\/([\d.]+))?$/.exec(req.url), f = v && path.join(publicado, v[1] ? `elocuente-${v[1]}.asar` : "version.json");
  if (!f || !fs.existsSync(f)) { res.writeHead(404); return res.end("{}"); }
  res.writeHead(200, { "Content-Length": fs.statSync(f).size }); fs.createReadStream(f).pipe(res);
});

const args = [base, "--user-data-dir=" + perfil];
async function abrir() {
  const app = await _electron.launch({ executablePath: path.resolve(process.argv[2]), args });
  const c = await app.firstWindow(); c.setDefaultTimeout(9000); c.avisos = []; c.errores = [];
  c.on("dialog", d => { c.avisos.push(d.message()); d.accept(); }); c.on("pageerror", e => c.errores.push(e.message));
  await c.waitForSelector("#lista .par"); await c.evaluate(() => document.querySelector("#splash")?.click());
  return { app, c };
}
/** El proceso que la app abre por su cuenta al reiniciarse. Sólo se buscan los de este perfil de prueba. Electron 45 separa sus argumentos con espacios. */
const propios = () => fs.readdirSync("/proc").filter(p => { try { return /^\d+$/.test(p) && fs.readFileSync(`/proc/${p}/cmdline`, "utf8").split(/[\0 ]/).includes("--user-data-dir=" + perfil) && !/--type=/.test(fs.readFileSync(`/proc/${p}/cmdline`, "utf8")); } catch { return false; } }).map(Number);
async function cerrarReiniciada() {
  for (const p of propios()) try { process.kill(p, "SIGTERM"); } catch { /* ya salió */ }
  for (let i = 0; i < 50 && propios().length; i++) await pausa(100);
  assert.equal(propios().length, 0, "la app reiniciada no cerró");
}
async function esperar(que, cond) { for (let i = 0; i < 150; i++) { if (cond()) return; await pausa(100); } throw new Error("No ocurrió: " + que + " " + JSON.stringify(estado())); }

async function probar() {
  await new Promise(ok => servidor.listen(0, "127.0.0.1", ok));
  fs.cpSync(path.resolve(process.argv[3]), base, { recursive: true }); fs.copyFileSync(buena.cert, path.join(base, "servidor.pem"));
  // Única diferencia con la app real: la Spark simulada vive en esta máquina.
  const f = path.join(base, "analisis.cjs"); let s = fs.readFileSync(f, "utf8");
  for (const [a, b] of [['":8794"', `":${servidor.address().port}"`], [" || !destino(ip)", ""]]) { assert.equal(s.split(a).length, 2, a); s = s.replace(a, b); }
  fs.writeFileSync(f, s);
  const incluida = JSON.parse(fs.readFileSync(path.join(base, "package.json"), "utf8")).version;

  // Sin nada publicado no hay botón.
  let { app, c } = await abrir();
  const boton = () => c.locator("#bActualizar"), version = () => c.locator("#versionApp");
  await c.click("#irAjustes"); await expect(version()).toHaveText(`Versión ${incluida}. Es la más reciente.`); await expect(boton()).toBeHidden();
  await c.click("#bBuscarVersion"); await expect(version()).toHaveText(`Versión ${incluida}. Es la más reciente.`);
  console.log("OK al día no hay botón");

  // Una versión firmada por otro no se ofrece.
  publicar("90.0.1", "Falsa", { llave: ajena.llave }); await c.click("#bBuscarVersion"); await expect(version()).toContainText("no respondió"); await expect(boton()).toBeHidden();
  console.log("OK lo que no firmó la Spark no se ofrece"); fs.rmSync(publicado, { recursive: true });

  // Publicada: aparece, no estorba con la pantalla del paciente abierta y lleva sus notas.
  publicar("90.0.2", "Botón de prueba."); await c.click("#bBuscarVersion"); await expect(boton()).toHaveText("Actualizar"); await expect(version()).toContainText("la 90.0.2: Botón de prueba.");
  if (process.argv[4]) { fs.mkdirSync(process.argv[4], { recursive: true }); await c.screenshot({ path: path.join(process.argv[4], "actualizar.png") }); }
  const [paciente] = await Promise.all([app.waitForEvent("window"), c.evaluate(() => $("bAbrir").click())]);
  await boton().click(); await expect.poll(() => c.avisos.at(-1)).toBe("Cierra la pantalla del paciente antes de actualizar."); assert.ok(!fs.existsSync(path.join(dir, "elocuente-90.0.2.asar")));
  await paciente.close(); console.log("OK con la pantalla del paciente abierta no se actualiza");

  // Un archivo alterado en el camino no se instala y la app sigue igual.
  const p2 = path.join(publicado, "elocuente-90.0.2.asar"), sano = fs.readFileSync(p2), roto = Buffer.from(sano); roto[roto.length - 9] ^= 1; fs.writeFileSync(p2, roto);
  await boton().click(); await expect(boton()).toHaveText("Reintentar la actualización"); assert.deepEqual(fs.readdirSync(dir), []); fs.writeFileSync(p2, sano);
  console.log("OK un paquete alterado se descarta");

  // Un clic: baja, se reinicia sola y conserva los datos.
  await c.evaluate(() => localStorage.setItem("prueba_actualizar", "sigue aquí"));
  const cierre = app.waitForEvent("close"); await boton().click(); await cierre;
  await esperar("la nueva abre sola", () => estado().buenas?.includes("90.0.2")); assert.equal(propios().length, 1); await cerrarReiniciada();
  ({ app, c } = await abrir()); await c.click("#irAjustes"); await expect(version()).toHaveText("Versión 90.0.2. Es la más reciente."); await expect(boton()).toBeHidden();
  assert.equal(await c.evaluate(() => localStorage.getItem("prueba_actualizar")), "sigue aquí"); assert.deepEqual(c.errores, []);
  console.log("OK un clic la actualiza, se reinicia sola y conserva los datos");

  // Una versión que falla al arrancar regresa a la anterior y no se vuelve a ofrecer.
  publicar("90.0.3", "Rota.", { cambiar: d => fs.writeFileSync(path.join(d, "principal.cjs"), "throw new Error('rota')") });
  await c.click("#bBuscarVersion"); const cierre3 = app.waitForEvent("close"); await boton().click(); await cierre3;
  await esperar("se descarta la rota", () => estado().malas?.includes("90.0.3")); await esperar("vuelve la anterior", () => propios().length === 1); await pausa(1500); await cerrarReiniciada();
  ({ app, c } = await abrir()); await c.click("#irAjustes"); await c.click("#bBuscarVersion"); await expect(version()).toHaveText("Versión 90.0.2. Es la más reciente."); await expect(boton()).toBeHidden();
  console.log("OK una versión rota regresa sola a la anterior");

  // Una que abre pero deja la consola en blanco: a la tercera apertura vuelve la anterior.
  publicar("90.0.4", "En blanco.", { cambiar: d => fs.writeFileSync(path.join(d, "web/actualizar.js"), "") });
  await c.click("#bBuscarVersion"); const cierre4 = app.waitForEvent("close"); await boton().click(); await cierre4;
  await esperar("primer intento", () => estado().intentos?.["90.0.4"] === 1 && propios().length === 1); await pausa(800); await cerrarReiniciada();
  ({ app } = await abrir()); assert.equal(estado().intentos["90.0.4"], 2); await app.close();
  ({ app, c } = await abrir()); await c.click("#irAjustes"); await expect(version()).toContainText("Versión 90.0.2."); assert.ok(estado().malas.includes("90.0.4")); await app.close();
  console.log("OK una versión que no termina de abrir también regresa");

  // Si el archivo instalado se daña en el disco, abre la que vino con la app.
  const i2 = path.join(dir, "elocuente-90.0.2.asar"), x = fs.readFileSync(i2); x[x.length - 5] ^= 1; fs.writeFileSync(i2, x);
  ({ app, c } = await abrir()); await c.click("#irAjustes"); await expect(version()).toContainText(`Versión ${incluida}.`); await app.close();
  console.log("OK con el archivo dañado abre la versión incluida");
}
probar().then(() => 0, e => { console.error(e); return 1; }).then(async n => { await cerrarReiniciada().catch(() => {}); servidor.close(); fs.rmSync(T, { recursive: true, force: true }); process.exit(n); });

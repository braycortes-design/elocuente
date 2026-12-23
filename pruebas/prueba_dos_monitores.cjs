'use strict';
// Proyectar en un segundo monitor. Las ventanas son reales; la lista de monitores se sustituye, porque
// Xvfb sólo tiene uno. No cubre el cambio físico de pantalla en Mac ni en Windows. Necesita xfwm4.
//   xvfb-run -a -s "-screen 0 2304x800x24" node pruebas/prueba_dos_monitores.cjs <electron> <app>
const assert = require('node:assert/strict'), fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const { spawn } = require('node:child_process');
const { _electron } = require('playwright');
const sal = fs.mkdtempSync(path.join(os.tmpdir(), 'elocuente-dos-'));
let app, wm;
const espera = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function main() {
  wm = spawn('xfwm4', ['--compositor=off'], { stdio: 'ignore' }); await espera(1200);
  const env = { ...process.env }; delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({ executablePath: path.resolve(process.argv[2]), args: [path.resolve(process.argv[3]), '--user-data-dir=' + path.join(sal, 'perfil')], env });
  const c = await app.firstWindow(); c.setDefaultTimeout(10000);
  await c.waitForFunction(() => document.querySelectorAll('#lista button.par').length > 0);
  await app.evaluate(({ screen, BrowserWindow }) => {
    const m = (id, x, width, height, internal) => ({ id, label: 'M' + id, internal, scaleFactor: 1, bounds: { x, y: 0, width, height }, workArea: { x, y: 28, width, height: height - 28 }, size: { width, height } });
    const todos = [m(1, 0, 1280, 800, true), m(2, 1280, 1024, 768, false)];
    global.lugares = [];
    const de = (b) => todos.find((d) => b.x >= d.bounds.x && b.x < d.bounds.x + d.bounds.width) || todos[0];
    screen.getAllDisplays = () => todos; screen.getDisplayMatching = de; screen.getDisplayNearestPoint = de; screen.getPrimaryDisplay = () => todos[0];
    const poner = BrowserWindow.prototype.setBounds;
    BrowserWindow.prototype.setBounds = function (b, ...r) { global.lugares.push({ ...b }); return poner.call(this, b, ...r); };
    // xfwm4 quita «siempre encima» al entrar en pantalla completa: se comprueba lo que pide la app.
    const encima = BrowserWindow.prototype.setAlwaysOnTop;
    BrowserWindow.prototype.setAlwaysOnTop = function (v, ...r) { global.encima = v; return encima.call(this, v, ...r); };
    screen.emit('display-added', {}, todos[1]);
  });
  const abre = app.waitForEvent('window');
  await c.evaluate(() => { document.querySelector('#splash')?.remove(); });
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setBounds({ x: 0, y: 0, width: 1200, height: 780 })); await espera(400);
  await c.locator('#bProyectar').click();
  const p = await abre; await p.waitForFunction(() => estado === 'listo'); await espera(900);
  const v = await app.evaluate(({ BrowserWindow, powerSaveBlocker }) => BrowserWindow.getAllWindows().map((w) => ({ url: w.webContents.getURL(), b: w.getBounds(), fs: w.isFullScreen(), top: w.isAlwaysOnTop(), foco: w.isFocused() })));
  const pac = v.find((x) => x.url.includes('paciente')), con = v.find((x) => x.url.includes('index'));
  const lugares = await app.evaluate(() => global.lugares);
  assert.deepEqual(lugares.at(-1), { x: 1280, y: 0, width: 1024, height: 768 }, 'Debe ocupar el monitor entero, no el área sin barras');
  assert.ok(pac.fs && await app.evaluate(() => global.encima), JSON.stringify(v)); assert.ok(con.foco, 'El teclado debe quedarse en la consola');
  assert.equal(await p.evaluate(() => getComputedStyle(document.querySelector('.preparacion') || document.querySelector('#aviso')).display), 'none', 'El paciente no debe ver la barra técnica');
  await p.screenshot({ path: path.join(sal, 'proyector.png') }); await c.screenshot({ path: path.join(sal, 'consola.png') });
  // Puerto serie: permitido en la consola, negado en la pantalla del paciente, y sin Lumina lo dice con claridad.
  await c.locator('#irAjustes').click(); await c.locator('#aEquipo').selectOption('lumina_usb'); await c.locator('#bUsb').click();
  await c.waitForFunction(() => /No se eligió ninguna Lumina/.test(document.querySelector('#estadoUsb').textContent));
  assert.notEqual(await p.evaluate(() => navigator.serial?.requestPort({}).then(() => 'abre', (e) => e.name)), 'abre');
  await c.locator('#aEquipo').selectOption('lumina'); await p.waitForFunction(() => estado === 'listo' && aj.equipo === 'lumina');
  // Al volver de Planear con el foco en su formulario, Espacio debe llegar a la consola.
  await c.locator('#irProtocolo').click();
  const campo = c.frameLocator('#protocolo').locator('select:visible, input:visible').first(); await campo.focus();
  await c.locator('#irParadigmas').click(); await c.keyboard.press('Space'); await p.waitForFunction(() => estado === 'corriendo', null, { timeout: 4000 });
  c.once('dialog', (d) => d.accept()); await c.locator('#bDetener').click(); await p.waitForFunction(() => estado !== 'corriendo', null, { timeout: 4000 });
  await c.locator('#bSiguiente').click(); await c.locator('#bArmar').click(); await p.waitForFunction(() => estado === 'armado');
  await c.keyboard.press('Space'); await p.waitForFunction(() => estado === 'corriendo', null, { timeout: 4000 });
  console.log('OK: proyectada en el segundo monitor, teclado en la consola y Espacio inicia. Capturas en', sal);
  await app.evaluate(({ screen }) => screen.emit('display-removed', {}, screen.getAllDisplays()[1])); await espera(900);
  const d = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map((w) => ({ url: w.webContents.getURL(), fs: w.isFullScreen(), top: w.isAlwaysOnTop() })));
  const tras = d.find((x) => x.url.includes('paciente'));
  assert.ok(tras && !tras.fs && !(await app.evaluate(() => global.encima)), 'Al perder el proyector no debe tapar la consola: ' + JSON.stringify(d));
  assert.equal(await p.evaluate(() => estado), 'corriendo'); console.log('OK: al desconectar el proyector la tarea sigue y no tapa la consola');
}
main().catch((e) => { console.error(e); process.exitCode = 1; }).finally(async () => { await app?.close().catch(() => {}); wm?.kill(); });

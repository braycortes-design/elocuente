'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { _electron } = require('playwright');
const { expect } = require('playwright/test');

if (process.argv.length !== 4) throw new Error("Uso: node prueba_escritorio.cjs <electron> <app o app.asar>");
const salida = fs.mkdtempSync(path.join(require("node:os").tmpdir(), "elocuente-prueba-"));
console.log("Archivos del ensayo en", salida);
const NOMBRE = 'Prueba de proyector · 30 s';
const CONDICIONES = ['reposo', 'mano_derecha', 'reposo', 'mano_izquierda', 'reposo'];
let aplicacion, consola, paciente, perfil;
const errores = [];
const observadas = new Set();
const informe = { plataformaProbada: 'Electron · ' + process.platform, pasos: [], errores };
const registrar = (mensaje) => { informe.pasos.push(mensaje); console.log('OK:', mensaje); };
function observar(pagina) {
  if (observadas.has(pagina)) return;
  observadas.add(pagina);
  pagina.on('pageerror', (error) => errores.push(error.message));
}
async function captura(pagina, nombre) {
  if (pagina && !pagina.isClosed()) {
    await pagina.screenshot({ path: path.join(salida, nombre), fullPage: true, timeout: 10000 });
  }
}

async function main() {
  // El perfil nuevo evita heredar identificadores, paradigmas o ajustes de otros usos.
  perfil = fs.mkdtempSync(path.join(salida, 'perfil-prueba-'));
  const entorno = { ...process.env };
  delete entorno.ELECTRON_RUN_AS_NODE;
  aplicacion = await _electron.launch({
    executablePath: path.resolve(process.argv[2]),
    args: [path.resolve(process.argv[3]), '--user-data-dir=' + perfil],
    env: entorno,
    timeout: 30000,
  });
  aplicacion.on('window', observar);
  consola = await aplicacion.firstWindow();
  observar(consola);
  consola.setDefaultTimeout(10000);
  await consola.waitForLoadState('domcontentloaded');
  await expect(consola.locator('#lista button.par')).toHaveCount(17);
  const inicial = await consola.evaluate(() => ({
    cantidad: PARADIGMAS_BASE.length,
    nombre: actual().nombre,
    bloques: PF.expandir(actual()).map(b => ({ condicion: b.condicion, duracion: b.duracion, inicio: b.inicio })),
    ultima: localStorage.getItem('pf_ultima_corrida'),
    propias: propios.length,
  }));
  assert.equal(inicial.cantidad, 17);
  assert.equal(inicial.nombre, NOMBRE);
  assert.equal(inicial.ultima, null);
  assert.equal(inicial.propias, 0);
  assert.deepEqual(inicial.bloques.map(b => b.condicion), CONDICIONES);
  assert.deepEqual(inicial.bloques.map(b => b.duracion), [6, 6, 6, 6, 6]);
  assert.deepEqual(inicial.bloques.map(b => b.inicio), [0, 6, 12, 18, 24]);
  await expect(consola.locator('#lista button.par.sel')).toHaveText(NOMBRE);
  registrar('17 plantillas, perfil vacío y prueba de proyector seleccionada al arrancar');

  // Ajustes mediante los controles originales de la consola.
  await consola.locator('#aSujeto').fill('prueba');
  await consola.locator('#aSujeto').dispatchEvent('change');
  await consola.locator('#irAjustes').click();
  await consola.locator('#aTr').fill('2');
  await consola.locator('#aTr').dispatchEvent('change');
  await consola.locator('#aInicio').selectOption('trigger');
  await consola.locator('#aResp').fill('12');
  await consola.locator('#aResp').dispatchEvent('change');
  await consola.locator('#bFinAjustes').click();
  await consola.locator('#aSimular').check();
  await captura(consola, 'consola-inicio.png');

  const nuevaVentana = aplicacion.waitForEvent('window');
  await consola.locator('#bAbrir').click();
  paciente = await nuevaVentana;
  observar(paciente);
  paciente.setDefaultTimeout(10000);
  await paciente.waitForLoadState('domcontentloaded');
  await paciente.waitForFunction(() => typeof estado !== 'undefined' && estado === 'listo');
  await consola.waitForFunction(() => conectada && ultimoEstado && ultimoEstado.estado === 'listo');
  assert.equal(await paciente.evaluate(() => !!window.opener && !window.opener.closed), true);
  assert.equal(await paciente.evaluate(() => par.nombre), NOMBRE);
  await expect(paciente.locator('#instr')).toBeVisible();
  assert.ok((await paciente.locator('#instr').innerText()).trim());
  await expect(paciente.locator('#bFS')).toBeVisible();
  await paciente.bringToFront();
  await captura(paciente, 'paciente-instrucciones.png');
  registrar('Ventana del paciente, opener, comunicación e instrucciones');

  // Fullscreen real: no sustituir ni simular la API del navegador.
  assert.equal(await paciente.evaluate(() => !!document.fullscreenElement), false);
  await paciente.locator('#bFS').click();
  await paciente.waitForFunction(() => !!document.fullscreenElement);
  await expect(paciente.locator('#aviso')).toBeHidden();
  assert.equal(await paciente.evaluate(() => estado), 'listo');
  await captura(paciente, 'paciente-pantalla-completa.png');
  await paciente.evaluate(() => document.exitFullscreen());
  await paciente.waitForFunction(() => !document.fullscreenElement);
  await expect(paciente.locator('#aviso')).toBeVisible();
  registrar('Entrada y salida reales de pantalla completa sin iniciar la corrida');

  await consola.bringToFront();
  await consola.locator('#bArmar').click();
  await paciente.bringToFront();
  await paciente.waitForFunction(() => estado === 'corriendo', undefined, { timeout: 10000 });
  await expect(paciente.locator('#aviso')).toBeHidden();
  await expect(paciente.locator('#cabecera')).toBeHidden();
  await expect(paciente.locator('#instr')).toBeHidden();
  await paciente.waitForFunction(() => idxMostrado === 1 && bloques[idxMostrado].condicion === 'mano_derecha', undefined, { timeout: 12000 });
  await expect(paciente.locator('#escena')).toBeVisible();
  await captura(paciente, 'paciente-estimulo.png');
  // Ambas rutas de teclado: consola -> postMessage y paciente directamente.
  await consola.keyboard.press('1');
  await paciente.keyboard.press('2');
  await paciente.waitForFunction(() => respuestas.length === 2);
  await paciente.waitForFunction(() => idxMostrado === 3 && bloques[idxMostrado].condicion === 'mano_izquierda', undefined, { timeout: 18000 });
  await paciente.waitForFunction(() => estado === 'terminado', undefined, { timeout: 18000 });
  await consola.waitForFunction(() => localStorage.getItem('pf_ultima_corrida') !== null);
  const resultado = await consola.evaluate(() => JSON.parse(localStorage.getItem('pf_ultima_corrida')));
  assert.equal(resultado.paradigma.nombre, NOMBRE);
  assert.equal(resultado.duracion_programada, 30);
  assert.equal(resultado.ajustes.simular, true);
  assert.equal(resultado.ajustes.tr, 2);
  assert.deepEqual(resultado.eventos.map(e => e.condicion), CONDICIONES);
  assert.deepEqual(resultado.eventos.map(e => e.programado), [0, 6, 12, 18, 24]);
  assert.ok(resultado.eventos.every(e => Number.isFinite(e.onset) && e.duracion > 0));
  assert.deepEqual(resultado.respuestas.map(r => r.tecla), ['1', '2']);
  assert.ok(resultado.respuestas.every(r => r.condicion === 'mano_derecha'));
  assert.ok(resultado.triggers.length === 15, 'Recuento inesperado de triggers simulados');
  assert.ok(resultado.triggers.every(t => t.origen === 'simulado'));
  assert.equal(resultado.triggers[0].t, 0);
  assert.ok(resultado.triggers.every((t, i, ts) => i === 0 || t.t > ts[i - 1].t));
  assert.ok(Math.abs(resultado.intervalo_trigger_medio - 2) < 0.15, 'Intervalo medio incompatible con TR 2 s');
  assert.ok(resultado.cuadros.n > 0 && resultado.cuadros.mediana_ms > 0);
  const resultadosPaciente = await paciente.evaluate(() => resultados());
  assert.deepEqual(resultadosPaciente.eventos, resultado.eventos);
  assert.deepEqual(resultadosPaciente.triggers, resultado.triggers);
  registrar('Corrida simulada de 30 s: cinco bloques, ambos estímulos motores, triggers y dos respuestas');

  // Verifica el contenido generado; no abre diálogos nativos ni escribe fuera de /tmp.
  const archivos = await consola.evaluate(async () => Promise.all(
    [...document.querySelectorAll('#descargas a[download]')].map(async a => ({
      nombre: a.download, contenido: await (await fetch(a.href)).text(),
    }))
  ));
  const eventosTSV = archivos.find(a => a.nombre.endsWith('events.tsv'));
  const bloquesTSV = archivos.find(a => a.nombre.endsWith('bloques.tsv'));
  const corridaJSON = archivos.find(a => a.nombre.endsWith('corrida.json'));
  assert.ok(eventosTSV && bloquesTSV && corridaJSON, 'Faltan archivos de resultados');
  assert.equal(eventosTSV.contenido.trim().split('\n').length, 3);
  assert.equal(bloquesTSV.contenido.trim().split('\n').length, 6);
  assert.equal(JSON.parse(corridaJSON.contenido).abortado, false);
  for (const archivo of archivos) fs.writeFileSync(path.join(salida, path.basename(archivo.nombre)), archivo.contenido);
  fs.writeFileSync(path.join(salida, 'corrida-simulada.json'), JSON.stringify(resultado, null, 2));
  await consola.bringToFront();
  await captura(consola, 'consola-resultados.png');
  registrar('Resultados recibidos por la consola y contenido JSON/TSV completo');
  assert.deepEqual(errores, []);
  informe.resultado = 'OK';
  informe.metricasObservadas = {
    bloques: resultado.eventos.length,
    triggers: resultado.triggers.length,
    intervaloTriggerMedio: resultado.intervalo_trigger_medio,
    cuadros: resultado.cuadros,
  };
  informe.limites = 'Ensayo automatizado. Queda comprobar el equipo físico, la latencia y el guardado con el diálogo del sistema.';
}

(async () => {
  try { await main(); }
  catch (error) {
    informe.resultado = 'ERROR';
    informe.error = error.stack || String(error);
    console.error(informe.error);
    await captura(consola, 'fallo-consola.png').catch(() => {});
    await captura(paciente, 'fallo-paciente.png').catch(() => {});
    process.exitCode = 1;
  } finally {
    if (aplicacion) await aplicacion.close().catch(() => {});
    // Se conserva el perfil sintético junto al informe para diagnosticar una falla.
    informe.perfil = perfil && path.basename(perfil);
    fs.writeFileSync(path.join(salida, 'prueba-electron.json'), JSON.stringify(informe, null, 2));
  }
})();

'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { _electron } = require('playwright');
const { expect } = require('playwright/test');

if (process.argv.length !== 4) throw new Error('Uso: node prueba_protocolo_escritorio.cjs <electron> <app o app.asar>');
const salida = fs.mkdtempSync(path.join(os.tmpdir(), 'elocuente-protocolo-'));
console.log('Archivos del ensayo en', salida);
const CASO = {
  equipo: 'ambition15', indicacion: 'tumor', hemisferio: 'izq', mano: 'diestro',
  edad: '45', colabora: 'completa', paresia: 'ninguna', afasia: 'no', lee: 'si',
  vision: 'si', contraste: 'no', renal: 'no', minutos: '30', regiones: ['motor', 'broca'],
};
const TAREAS = ['cl_reposo', 'cl_motor_mano_der', 'cl_leng_palabras', 'cl_leng_oraciones', 'cl_leng_rimas'];
let aplicacion, consola, paciente, perfil;
const errores = [], solicitudesRed = [], observadas = new Set();
const informe = { plataformaProbada: 'Electron · ' + process.platform, casoSintetico: CASO, pasos: [], errores, solicitudesRed };
const registrar = mensaje => { informe.pasos.push(mensaje); console.log('OK:', mensaje); };

function observar(pagina) {
  if (observadas.has(pagina)) return;
  observadas.add(pagina);
  pagina.on('pageerror', error => errores.push(error.message));
}
async function captura(pagina, nombre) {
  if (pagina && !pagina.isClosed()) {
    await pagina.screenshot({ path: path.join(salida, nombre), fullPage: true, timeout: 10000 });
  }
}
async function panel(boton, selector) {
  await consola.bringToFront();
  await consola.locator(boton).click();
  const elemento = consola.locator(selector);
  await expect(elemento).toBeVisible();
  const marco = await (await elemento.elementHandle()).contentFrame();
  assert.ok(marco, 'El panel debe ser un iframe');
  await marco.waitForLoadState('domcontentloaded');
  return marco;
}
async function volverConsola() {
  await consola.locator('#irParadigmas').click();
  await expect(consola.locator('#bSiguiente, #bArmar').filter({ visible: true }).first()).toBeVisible();
  await expect(consola.locator('#protocolo')).toBeHidden();
  await expect(consola.locator('#postproceso')).toBeHidden();
}
async function esperarSeleccion(id) {
  await consola.waitForFunction(id => actual().id === id && selId === id, id);
  await expect(consola.locator('#lista button.par.sel')).toHaveAttribute('title', await consola.evaluate(() => actual().nombre));
  if (paciente) {
    await paciente.waitForFunction(id => par && par.id === id && estado === 'listo', id);
    await expect(paciente.locator('#instr')).toBeVisible();
    assert.ok((await paciente.locator('#instr').innerText()).trim());
  }
}

async function main() {
  // Perfil aislado: no se lee configuración, credenciales ni datos de otros usos.
  perfil = fs.mkdtempSync(path.join(salida, 'perfil-prueba-'));
  const entorno = { ...process.env };
  delete entorno.ELECTRON_RUN_AS_NODE;
  aplicacion = await _electron.launch({
    executablePath: path.resolve(process.argv[2]),
    args: [path.resolve(process.argv[3]), '--user-data-dir=' + perfil],
    env: entorno,
    timeout: 30000,
  });
  // La prueba no consulta servidores. Cualquier intento HTTP(S) se bloquea y falla al final.
  await aplicacion.context().route(/^https?:\/\//, route => {
    solicitudesRed.push({ metodo: route.request().method(), tipo: route.request().resourceType() });
    return route.abort('blockedbyclient');
  });
  aplicacion.on('window', observar);
  consola = await aplicacion.firstWindow();
  observar(consola);
  consola.setDefaultTimeout(10000);
  await consola.waitForLoadState('domcontentloaded');
  await consola.waitForFunction(() => typeof actual === 'function' && actual() && typeof propios !== 'undefined');
  for (const id of ['irProtocolo', 'irParadigmas', 'irPostproceso']) {
    await expect(consola.locator('#' + id)).toBeVisible();
  }
  const vacio = await consola.evaluate(async () => ({
    propios: (await Almacen.todos()).length,
    caso: localStorage.getItem('copiloto_caso'),
    servidor: localStorage.getItem('pf_servidor'),
  }));
  assert.equal(vacio.propios, 0);
  assert.equal(vacio.caso, null);
  assert.equal(vacio.servidor, null);
  registrar('Tres secciones accesibles y perfil nuevo sin paradigmas propios ni configuración del servidor');

  let protocolo = await panel('#irProtocolo', '#protocolo');
  await expect(protocolo.locator('#caso')).toBeVisible();
  await protocolo.locator('#dPaciente > summary').click(); await protocolo.locator('#dTareas > summary').click();
  // Fijar cada campo y cada región: no depender de la selección inicial del formulario.
  for (const [id, valor] of Object.entries(CASO)) {
    if (id === 'regiones') continue;
    const control = protocolo.locator('#' + id);
    if (await control.evaluate(el => el.tagName === 'SELECT')) await control.selectOption(valor);
    else { await control.fill(valor); await control.dispatchEvent('change'); }
  }
  const regiones = protocolo.locator('#regiones input[type=checkbox]');
  for (let i = 0; i < await regiones.count(); i++) await regiones.nth(i).uncheck();
  for (const region of CASO.regiones) await protocolo.locator('#regiones input[value="' + region + '"]').check();
  const calculado = await protocolo.evaluate(() => ({
    caso: leerCaso(),
    tr: plan.equipo.tr,
    fmri: plan.fmri.map(f => ({ id: f.id, duracion: f.duracion, omitida: !!f.omitida,
      dinamicas: Diseno.analizar(f.par, { tr: plan.equipo.tr, campo: plan.equipo.campo, dominio: f.par.clinico.dominio }).nvol })),
    haces: plan.dti.haces.map(h => h.id), externos: plan.dti.externos.map(h => h.id),
    perfusion: plan.perfusion.tipo, perfusionExterna: plan.procesamiento.perfusion.procesamiento_externo,
  }));
  assert.deepEqual(calculado.caso, CASO);
  assert.equal(calculado.tr, 3); // el de la ExamCard del equipo de 1.5 T
  assert.deepEqual(calculado.fmri.map(f => f.id), TAREAS);
  assert.deepEqual(calculado.fmri.map(f => f.duracion), [360, 260, 260, 260, 260]);
  assert.deepEqual(calculado.fmri.map(f => f.dinamicas), [120, 87, 87, 87, 87]);
  assert.ok(calculado.fmri.every(f => !f.omitida));
  assert.deepEqual(calculado.haces, ['CST', 'AF']);
  assert.deepEqual(calculado.externos, ['FAT']);
  assert.equal(calculado.perfusion, 'ASL');
  assert.equal(calculado.perfusionExterna, true);
  await expect(protocolo.locator('#fmri [data-abrir]')).toHaveCount(5);
  await captura(consola, 'protocolo-sintetico.png');
  informe.planObservado = calculado;
  registrar('Caso sintético: reposo, mano derecha y tres tareas de lenguaje; TR y dinámicas según las reglas vigentes');

  await protocolo.locator('[data-abrir="cl_motor_mano_der"]').click();
  await volverConsola();
  await esperarSeleccion('cl_motor_mano_der');
  await expect(consola.locator('#aTr')).toHaveValue('3');
  await expect(consola.locator('#cDin')).toHaveText('87');
  assert.equal(await consola.evaluate(() => JSON.parse(localStorage.getItem('pf_ajustes')).tr), 3);

  const nuevaVentana = aplicacion.waitForEvent('window');
  await consola.locator('#bAbrir').click();
  paciente = await nuevaVentana;
  observar(paciente);
  paciente.setDefaultTimeout(10000);
  await paciente.waitForLoadState('domcontentloaded');
  await consola.waitForFunction(() => conectada && ultimoEstado && ultimoEstado.estado === 'listo');
  await esperarSeleccion('cl_motor_mano_der');
  assert.equal(await paciente.evaluate(() => aj.tr), 3);
  await captura(paciente, 'paciente-mano-derecha.png');
  registrar('Abrir desde Protocolo actualiza la consola existente y muestra la tarea en la ventana del paciente');

  protocolo = await panel('#irProtocolo', '#protocolo');
  assert.deepEqual(await protocolo.evaluate(() => leerCaso()), CASO);
  await protocolo.locator('[data-abrir="cl_leng_palabras"]').click();
  await volverConsola();
  await esperarSeleccion('cl_leng_palabras');
  assert.equal(aplicacion.windows().length, 2);
  assert.equal(await paciente.evaluate(() => aj.tr), 3);
  registrar('Cambiar de tarea conserva el caso y reutiliza consola y paciente sin ventanas duplicadas');

  protocolo = await panel('#irProtocolo', '#protocolo');
  await protocolo.locator('[data-ensayo="cl_motor_mano_der"]').click();
  await volverConsola();
  await consola.waitForFunction(() => actual().id.startsWith('propio_ensayo_'));
  const ensayo = await consola.evaluate(async () => {
    const p = actual(), guardado = (await Almacen.todos()).find(x => x.id === p.id);
    return { id: p.id, nombre: p.nombre, guardado, bloques: PF.expandir(p).map(b => ({ condicion: b.condicion, duracion: b.duracion })) };
  });
  assert.ok(ensayo.guardado, 'El ensayo corto debe estar en IndexedDB');
  assert.match(ensayo.nombre, /^Ensayo · /);
  assert.deepEqual(ensayo.bloques.map(b => b.condicion), ['reposo', 'mano_derecha', 'reposo', 'mano_derecha', 'reposo']);
  assert.deepEqual(ensayo.bloques.map(b => b.duracion), [20, 20, 20, 20, 20]);
  await esperarSeleccion(ensayo.id);
  await expect(consola.locator('#cDin')).toHaveText('34');
  registrar('Crear ensayo corto guarda cinco bloques en IndexedDB y los carga en el paciente ya abierto');

  await consola.locator('#irEditor').click(); await consola.locator('#bNuevo').click();
  await consola.waitForFunction(anterior => actual().id.startsWith('propio_') && actual().id !== anterior, ensayo.id);
  const nuevoId = await consola.evaluate(() => actual().id);
  await expect(consola.locator('#editor input[data-k="nombre"]')).toBeEnabled();
  await consola.locator('#editor input[data-k="nombre"]').fill('Ensayo sintético de integración');
  await consola.locator('#editor textarea[data-k="instrucciones"]').fill('Mira la cruz de prueba.');
  await consola.waitForFunction(async id => (await Almacen.todos()).some(p => p.id === id && p.nombre === 'Ensayo sintético de integración'), nuevoId);
  await paciente.waitForFunction(() => par.instrucciones === 'Mira la cruz de prueba.');
  await esperarSeleccion(nuevoId);
  await paciente.waitForFunction(() => par.nombre === 'Ensayo sintético de integración');
  const propiosGuardados = await consola.evaluate(async () => (await Almacen.todos()).map(p => ({ id: p.id, nombre: p.nombre })));
  assert.equal(propiosGuardados.length, 2);
  assert.ok(propiosGuardados.some(p => p.id === ensayo.id));
  await captura(consola, 'consola-paradigma-propio.png');
  registrar('Nuevo paradigma y edición siguen funcionando; ensayo corto y paradigma propio coexisten en IndexedDB');

  const postproceso = await panel('#irPostproceso', '#postproceso');
  await expect(postproceso.locator('#srvEstado')).toContainText('sin conectar');
  await expect(postproceso.locator('#srvUrl')).toHaveValue('');
  await expect(postproceso.locator('#srvClave')).toHaveValue('');
  await expect(postproceso.locator('#bConectar')).toBeVisible();
  await expect(postproceso.locator('#sT1')).toBeVisible();
  await expect(postproceso.locator('#bAnalizar')).toBeDisabled();
  assert.equal(await postproceso.evaluate(() => salud), null);
  assert.equal(await postproceso.evaluate(() => location.origin === window.parent.location.origin), true);
  await captura(consola, 'postproceso-sin-conexion.png');
  await volverConsola();
  await esperarSeleccion(nuevoId);
  assert.equal(aplicacion.windows().length, 2);
  assert.deepEqual(solicitudesRed, [], 'Se intentó una conexión de red durante el ensayo local');
  assert.deepEqual(errores, []);
  registrar('Postproceso muestra el formulario local sin conexión ni credenciales y permite volver a la consola intacta');
  informe.resultado = 'OK';
  informe.limites = 'Prueba funcional con caso inventado. No ejecuta análisis de imágenes ni valida recomendaciones clínicas, hardware serie o latencias.';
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
    informe.perfil = perfil && path.basename(perfil);
    fs.writeFileSync(path.join(salida, 'prueba-protocolo-electron.json'), JSON.stringify(informe, null, 2));
  }
})();

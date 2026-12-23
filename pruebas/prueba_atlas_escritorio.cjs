'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { _electron } = require('playwright');
const { expect } = require('playwright/test');

if (process.argv.length !== 4) throw new Error('Uso: node prueba_atlas_escritorio.cjs <electron> <app o app.asar>');
const salida = fs.mkdtempSync(path.join(os.tmpdir(), 'elocuente-atlas-'));
console.log('Archivos del ensayo en', salida);
const CASO = {
  equipo: 'ambition15', indicacion: 'tumor', hemisferio: 'izq', mano: 'diestro',
  edad: '45', colabora: 'completa', paresia: 'ninguna', afasia: 'no', lee: 'si',
  vision: 'si', contraste: 'no', renal: 'no', minutos: '30',
};
let aplicacion, consola, protocolo, perfil;
const errores = [], solicitudesRed = [], observadas = new Set();
const informe = { plataformaProbada: 'Electron · ' + process.platform, casoSintetico: CASO, pasos: [], errores, solicitudesRed };
const registrar = mensaje => { informe.pasos.push(mensaje); console.log('OK:', mensaje); };

function observar(pagina) {
  if (observadas.has(pagina)) return;
  observadas.add(pagina);
  pagina.on('pageerror', error => errores.push(error.message));
}
async function captura(nombre) {
  if (consola && !consola.isClosed()) {
    await consola.screenshot({ path: path.join(salida, nombre), fullPage: true, timeout: 10000 });
  }
}
async function cuadro() {
  await protocolo.evaluate(() => new Promise(ok => requestAnimationFrame(() => ok())));
}
async function caso() { return protocolo.evaluate(() => leerCaso()); }
async function puntos() { return (await caso()).atlas?.puntos || []; }
async function activo() {
  const a = (await caso()).atlas;
  return a?.puntos.find(p => p.id === a.activo);
}
async function sinMarca() {
  await expect.poll(async () => (await puntos()).length).toBe(0);
  await expect(protocolo.locator('#atlasPuntos [data-punto]')).toHaveCount(0);
}
async function cantidad(n) {
  await expect.poll(async () => (await puntos()).length).toBe(n);
  await expect(protocolo.locator('#atlasPuntos [data-punto]')).toHaveCount(n);
}
async function vistaLateral() {
  // Cambiar primero de vista también restaura la orientación después de un arrastre.
  await protocolo.locator('#atlasVista').selectOption('medial');
  await protocolo.locator('#atlasVista').selectOption('lateral');
  await cuadro();
}

async function buscarZona(region = 'broca', lado = 'izq') {
  const lienzo = protocolo.locator('#atlasLienzo');
  await lienzo.scrollIntoViewIfNeeded();
  const marco = await lienzo.boundingBox();
  assert.ok(marco && marco.width > 100 && marco.height > 100, 'El lienzo del atlas debe tener tamaño visible');
  const eje = (tamano, inicio) => {
    const valores = [tamano * inicio];
    for (let valor = tamano * 0.08; valor <= tamano * 0.92; valor += 18) valores.push(valor);
    return valores.sort((a, b) => Math.abs(a - tamano * inicio) - Math.abs(b - tamano * inicio));
  };
  const patron = region === 'broca' ? /^frontal inferior .*?(triangular|opercular)/i : /giro occipital|polo occipital|occipital inferior/i;
  const anterior = lado === 'izq' ? 0.3 : 0.7;
  const inicio = region === 'broca' ? anterior : 1 - anterior;
  const observados = new Set();
  // Barrido real del puntero, sin llamar al selector ni sustituir la intersección con la malla.
  for (const x of eje(marco.width, inicio)) {
    for (const y of eje(marco.height, 0.45)) {
      const punto = { x: marco.x + x, y: marco.y + y, fx: x / marco.width, fy: y / marco.height };
      await consola.mouse.move(punto.x, punto.y);
      await cuadro();
      const nombre = (await protocolo.locator('#atlasHover').textContent() || '').trim();
      if (nombre) observados.add(nombre);
      if (patron.test(nombre)) return { ...punto, nombre };
    }
  }
  throw new Error('No se encontró ' + region + ' en el lienzo ' + lado + '. Zonas observadas: ' + [...observados].slice(0, 12).join(' · '));
}

async function elegir(region = 'broca', lado = 'izq') {
  const punto = await buscarZona(region, lado);
  await consola.mouse.click(punto.x, punto.y);
  const precision = protocolo.locator('#atlasElegir button[data-region="' + region + '"]');
  await expect.poll(async () => (await activo())?.region === region || await precision.isVisible()).toBe(true);
  if (await precision.isVisible()) await precision.click();
  await expect.poll(async () => (await activo())?.region).toBe(region);
  const elegido = await caso(), marca = await activo();
  assert.equal(elegido.atlas.version, 2);
  assert.ok(marca.id && Number.isInteger(marca.vertice) && marca.vertice >= 0, 'La marca debe identificar un vértice real');
  assert.equal(marca.lado, lado);
  assert.ok(elegido.regiones.includes(region));
  await expect(protocolo.locator('#atlasZona')).toContainText(region === 'broca' ? /frontal\s+inferior|broca/i : /occipital/i);
  await expect(protocolo.locator('#regiones input[value="' + region + '"]')).toBeChecked();
  return { punto, marca };
}
async function activar(id) {
  await protocolo.locator('#atlasPuntos [data-punto="' + id + '"]').click();
  await expect.poll(async () => (await caso()).atlas?.activo).toBe(id);
}

async function main() {
  perfil = fs.mkdtempSync(path.join(salida, 'perfil-prueba-'));
  const entorno = { ...process.env };
  delete entorno.ELECTRON_RUN_AS_NODE;
  aplicacion = await _electron.launch({
    executablePath: path.resolve(process.argv[2]),
    args: [path.resolve(process.argv[3]), '--user-data-dir=' + perfil],
    env: entorno,
    timeout: 30000,
  });
  // Ninguna petición HTTP(S) sale de la prueba. El informe no registra direcciones.
  await aplicacion.context().route(/^https?:\/\//, route => {
    solicitudesRed.push({ metodo: route.request().method(), tipo: route.request().resourceType() });
    return route.abort('blockedbyclient');
  });
  aplicacion.on('window', observar);
  consola = await aplicacion.firstWindow();
  observar(consola);
  consola.setDefaultTimeout(10000);
  await consola.waitForLoadState('domcontentloaded');
  const vacio = await consola.evaluate(() => ({
    caso: localStorage.getItem('copiloto_caso'),
    planes: localStorage.getItem('elocuente_protocolos'),
    servidor: localStorage.getItem('pf_servidor'),
  }));
  assert.deepEqual(vacio, { caso: null, planes: null, servidor: null });
  await consola.locator('#irProtocolo').click();
  const panel = consola.locator('#protocolo');
  await expect(panel).toBeVisible();
  protocolo = await (await panel.elementHandle()).contentFrame();
  assert.ok(protocolo, 'El protocolo debe conservar su iframe');
  await protocolo.waitForLoadState('domcontentloaded');
  await expect(protocolo.locator('#atlasLienzo')).toBeVisible();
  assert.equal(await protocolo.locator('#atlasLienzo').evaluate(el => el instanceof HTMLCanvasElement && el.width > 0 && el.height > 0), true);
  await protocolo.locator('#nuevoPlan').click();
  await protocolo.locator('#dPaciente > summary').click();
  await sinMarca();
  assert.deepEqual((await caso()).regiones, []);
  for (const [id, valor] of Object.entries(CASO)) {
    const control = protocolo.locator('#' + id);
    if (await control.evaluate(el => el.tagName === 'SELECT')) await control.selectOption(valor);
    else { await control.fill(valor); await control.dispatchEvent('change'); }
  }
  await protocolo.locator('#regiones input[value="motor"]').check();
  registrar('Perfil aislado, protocolo nuevo y atlas en un canvas real; motor se elige manualmente');

  await protocolo.locator('#atlasLado').selectOption('der');
  await expect(protocolo.locator('#hemisferio')).toHaveValue('izq');
  await protocolo.locator('#atlasLado').selectOption('izq');
  await expect(protocolo.locator('#atlasLado')).toHaveValue('izq');
  for (const vista of ['medial', 'superior', 'lateral']) {
    await protocolo.locator('#atlasVista').selectOption(vista);
    await expect(protocolo.locator('#atlasVista')).toHaveValue(vista);
    await sinMarca();
  }
  const inflar = protocolo.locator('#atlasInflar');
  await expect(inflar).toHaveAttribute('aria-pressed', /^(true|false)$/);
  const infladoInicial = await inflar.getAttribute('aria-pressed');
  await inflar.click();
  await expect(inflar).toHaveAttribute('aria-pressed', infladoInicial === 'true' ? 'false' : 'true');
  await sinMarca();
  await inflar.click();
  await expect(inflar).toHaveAttribute('aria-pressed', infladoInicial);
  registrar('El lado visible es independiente del caso; vistas e inflado no añaden puntos');

  const arrastre = await buscarZona();
  const marco = await protocolo.locator('#atlasLienzo').boundingBox();
  await consola.mouse.move(arrastre.x, arrastre.y);
  await consola.mouse.down();
  await consola.mouse.move(Math.min(marco.x + marco.width - 15, arrastre.x + 90), arrastre.y + 28, { steps: 12 });
  await consola.mouse.up();
  await cuadro();
  await sinMarca();
  assert.deepEqual((await caso()).regiones, ['motor']);
  registrar('Arrastrar desde un punto cortical no selecciona una región');

  await vistaLateral();
  const izquierdo = await elegir();
  await cantidad(1);
  assert.ok((await caso()).regiones.includes('motor'));
  await expect(protocolo.locator('#atlasTareas [data-tarea]').first()).toBeVisible();
  await expect(protocolo.locator('#atlasHaces [data-haz="AF"]')).toHaveCount(1);
  await expect(protocolo.locator('#atlasHaces [data-haz="FAT"]')).toHaveCount(1);
  const sugerencias = await protocolo.evaluate(() => ({
    tareas: [...document.querySelectorAll('#atlasTareas [data-tarea]')].map(el => el.dataset.tarea),
    haces: [...document.querySelectorAll('#atlasHaces [data-haz]')].map(el => el.dataset.haz),
    separados: !document.querySelector('#atlasTareas').contains(document.querySelector('#atlasHaces')) &&
      !document.querySelector('#atlasHaces').contains(document.querySelector('#atlasTareas')),
  }));
  assert.ok(sugerencias.tareas.length > 0 && sugerencias.tareas.every(Boolean));
  assert.ok(sugerencias.separados, 'Las tareas y los haces deben tener listas separadas');
  assert.ok(sugerencias.haces.includes('AF') && sugerencias.haces.includes('FAT'));
  informe.seleccionObservada = { izquierdo, sugerencias };
  // Sacar el puntero del cerebro antes de guardar la captura solicitada.
  await consola.mouse.move(2, 2);
  await cuadro();
  assert.equal(await protocolo.locator('#atlasLienzo').evaluate(el => el.matches(':hover')), false);
  await captura('Atlas.png');
  registrar('Clic cortical: vértice y lado guardados, Broca aplicada, nombre en español y tareas separadas de AF/FAT');

  // Repetir el mismo punto no crea copias. Se recalculan las coordenadas por si cambió el scroll.
  const lienzo = protocolo.locator('#atlasLienzo');
  await lienzo.scrollIntoViewIfNeeded();
  const marcoDuplicado = await lienzo.boundingBox();
  await consola.mouse.click(marcoDuplicado.x + izquierdo.punto.fx * marcoDuplicado.width,
    marcoDuplicado.y + izquierdo.punto.fy * marcoDuplicado.height);
  await cuadro();
  await cantidad(1);
  assert.equal((await activo()).id, izquierdo.marca.id);
  const occipital = await elegir('occipital');
  await cantidad(2);
  await protocolo.locator('#atlasLado').selectOption('der');
  await cantidad(2);
  await expect(protocolo.locator('#hemisferio')).toHaveValue('izq');
  const derecho = await elegir('broca', 'der');
  await cantidad(3);
  await expect(protocolo.locator('#hemisferio')).toHaveValue('medial');
  assert.deepEqual(new Set((await caso()).regiones), new Set(['motor', 'broca', 'occipital']));
  assert.equal(new Set((await puntos()).map(p => p.id)).size, 3);
  assert.ok((await caso()).atlas.manuales.includes('motor'));
  assert.ok(!(await caso()).atlas.manuales.includes('broca'));
  await protocolo.locator('#atlasAnterior').click();
  assert.notEqual((await activo()).id, derecho.marca.id);
  await protocolo.locator('#atlasSiguiente').click();
  assert.equal((await activo()).id, derecho.marca.id);
  await activar(izquierdo.marca.id);
  await expect(protocolo.locator('#atlasLado')).toHaveValue('izq');
  const casoGuardado = await caso();
  informe.puntosObservados = casoGuardado.atlas.puntos;
  await consola.mouse.move(2, 2);
  await cuadro();
  await captura('Atlas-multipuntos.png');
  registrar('Los clics suman tres puntos de dos regiones y ambos hemisferios; duplicar el mismo vértice no añade otro');
  registrar('La lista y Anterior/Siguiente permiten recorrer puntos y mostrar el hemisferio correspondiente');

  await protocolo.locator('#menuPlan > summary').click(); await protocolo.locator('#guardarPlan').click();
  await expect(protocolo.locator('#dialogoPlan')).toBeVisible();
  await protocolo.locator('#tituloPlan').fill('Atlas sintético · Varios puntos');
  await protocolo.locator('#confirmarPlan').click();
  await expect(protocolo.locator('#dialogoPlan')).not.toBeVisible();
  const idGuardado = await protocolo.locator('#misProtocolos').inputValue();
  assert.ok(idGuardado);
  const almacenado = await protocolo.evaluate(id => JSON.parse(localStorage.getItem('elocuente_protocolos')).find(p => p.id === id), idGuardado);
  assert.deepEqual(almacenado.caso.atlas, casoGuardado.atlas);
  assert.deepEqual(almacenado.caso.regiones, casoGuardado.regiones);

  async function cargarGuardado() {
    await protocolo.locator('#misProtocolos').selectOption(idGuardado);
    await expect.poll(async () => (await caso()).atlas).toEqual(casoGuardado.atlas);
    await expect(protocolo.locator('#atlasLado')).toHaveValue('izq');
    await expect(protocolo.locator('#hemisferio')).toHaveValue('medial');
    await cantidad(3);
    await expect(protocolo.locator('#regiones input[value="motor"]')).toBeChecked();
    await expect(protocolo.locator('#regiones input[value="broca"]')).toBeChecked();
  }
  await protocolo.locator('#nuevoPlan').click();
  await sinMarca();
  assert.deepEqual((await caso()).regiones, []);
  await cargarGuardado();
  registrar('Guardar, Nuevo y cargar restauran todos los puntos, la selección activa, la procedencia manual y las regiones');
  await expect(protocolo.locator('#atlasLienzo')).toBeVisible();
  await protocolo.locator('#atlasAmpliar').click();
  await expect(protocolo.locator('#caso')).toBeHidden();
  await expect(protocolo.locator('#atlasHaces')).toBeVisible();
  await protocolo.locator('#atlasAmpliar').click();
  await expect(protocolo.locator('#caso')).toBeVisible();
  const palabras = protocolo.locator('[data-tarea="cl_leng_palabras"]');
  const motivo = palabras.locator('..').locator('details');
  await motivo.locator('summary').click();
  await expect(motivo.locator('p')).toContainText(/lenguaje/i);
  await palabras.click();
  await expect(consola.locator('#protocolo')).toBeHidden();
  await consola.waitForFunction(() => actual().id === 'cl_leng_palabras');
  await consola.locator('#irProtocolo').click();
  await expect(protocolo.locator('#atlasLienzo')).toBeVisible();
  registrar('Ampliar, leer el motivo, cargar las palabras en la consola y regresar conserva las marcas');

  // Si el sistema dedujo bilateral, quitar el último punto derecho devuelve el caso a izquierda.
  await cargarGuardado();
  await protocolo.locator('#atlasPuntos [data-quitar="' + derecho.marca.id + '"]').click();
  await cantidad(2);
  assert.ok((await puntos()).every(p => p.lado === 'izq'));
  await expect(protocolo.locator('#hemisferio')).toHaveValue('izq');
  assert.equal((await caso()).hemisferio, 'izq');
  registrar('El bilateral automático vuelve a izquierdo al eliminar todos los puntos derechos');

  // Confirmar el mismo valor desde el formulario es una elección manual explícita.
  await cargarGuardado();
  await expect(protocolo.locator('#hemisferio')).toHaveValue('medial');
  await protocolo.locator('#hemisferio').dispatchEvent('change');
  await protocolo.locator('#atlasPuntos [data-quitar="' + derecho.marca.id + '"]').click();
  await cantidad(2);
  await expect(protocolo.locator('#hemisferio')).toHaveValue('medial');
  assert.equal((await caso()).hemisferio, 'medial');
  registrar('El bilateral elegido manualmente se conserva al eliminar todos los puntos de un lado');

  // Un caso unilateral contradice las marcas bilaterales: se corrige sin borrarlas y se avisa.
  await cargarGuardado();
  await protocolo.locator('#hemisferio').selectOption('der');
  await cantidad(3);
  await expect(protocolo.locator('#hemisferio')).toHaveValue('medial');
  assert.equal((await caso()).hemisferio, 'medial');
  await expect(protocolo.locator('#atlasAvisoLado')).toBeVisible();
  assert.ok((await protocolo.locator('#atlasAvisoLado').innerText()).trim());
  assert.deepEqual(new Set((await puntos()).map(p => p.id)), new Set(casoGuardado.atlas.puntos.map(p => p.id)));
  await protocolo.locator('#atlasLado').selectOption('der');
  await cantidad(3);
  await expect(protocolo.locator('#hemisferio')).toHaveValue('medial');
  await cargarGuardado();
  registrar('El caso unilateral incompatible se corrige a bilateral con aviso; cambiar el lado del visor conserva los puntos');

  // Eliminar una marca que no es la activa debe conservar la otra que aporta la misma región.
  await protocolo.locator('#atlasPuntos [data-quitar="' + derecho.marca.id + '"]').click();
  await cantidad(2);
  assert.ok((await caso()).regiones.includes('broca'));
  assert.ok(!(await puntos()).some(p => p.id === derecho.marca.id));
  await activar(izquierdo.marca.id);
  await protocolo.locator('#atlasBorrar').click();
  await cantidad(1);
  assert.equal((await puntos())[0].id, occipital.marca.id);
  assert.deepEqual(new Set((await caso()).regiones), new Set(['motor', 'occipital']));
  registrar('Quitar un punto conserva la región aportada por otro; quitar el último retira sólo su región automática');

  await protocolo.locator('#atlasDeshacer').click();
  await cantidad(2);
  await expect(protocolo.locator('#regiones input[value="broca"]')).toBeChecked();
  await protocolo.locator('#atlasDeshacer').click();
  await cantidad(3);
  assert.deepEqual(new Set((await puntos()).map(p => p.id)), new Set(casoGuardado.atlas.puntos.map(p => p.id)));
  await protocolo.locator('#atlasVaciar').click();
  await sinMarca();
  assert.deepEqual((await caso()).regiones, ['motor']);
  await protocolo.locator('#atlasDeshacer').click();
  await cantidad(3);
  assert.deepEqual(new Set((await caso()).regiones), new Set(['motor', 'broca', 'occipital']));
  registrar('Deshacer restaura eliminaciones sucesivas y Vaciar puede deshacerse sin perder regiones manuales');

  await protocolo.locator('#atlasVaciar').click();
  await sinMarca();
  await protocolo.locator('#atlasLado').selectOption('izq');
  await protocolo.locator('#regiones input[value="broca"]').check();
  await vistaLateral();
  await elegir();
  await protocolo.locator('#atlasBorrar').click();
  await sinMarca();
  assert.deepEqual(new Set((await caso()).regiones), new Set(['motor', 'broca']));
  registrar('Eliminar un punto conserva también su región cuando se había elegido manualmente');

  // Compatibilidad con el único punto guardado por v0.3 y sus dos procedencias posibles.
  for (const automatica of [true, false]) {
    const antiguo = {
      ...CASO, regiones: ['motor', 'broca'],
      atlas: { plantilla: casoGuardado.atlas.plantilla, lado: izquierdo.marca.lado,
        vertice: izquierdo.marca.vertice, parcela: izquierdo.marca.parcela,
        region: izquierdo.marca.region, vista: izquierdo.marca.vista, automatica },
    };
    await protocolo.evaluate(c => { ponerCaso(c); pintar(); }, antiguo);
    await cantidad(1);
    const migrado = await caso(), marca = await activo();
    assert.equal(migrado.atlas.version, 2);
    assert.equal(marca.vertice, izquierdo.marca.vertice);
    assert.equal(marca.lado, 'izq');
    assert.equal(marca.region, 'broca');
    assert.ok(migrado.atlas.manuales.includes('motor'));
    assert.equal(migrado.atlas.manuales.includes('broca'), !automatica);
    await protocolo.locator('#atlasBorrar').click();
    await sinMarca();
    assert.deepEqual(new Set((await caso()).regiones), new Set(automatica ? ['motor'] : ['motor', 'broca']));
  }
  registrar('Los casos v0.3 se cargan como un punto y mantienen la distinción entre región manual y automática');

  await protocolo.locator('#hemisferio').selectOption('medial');
  await expect(protocolo.locator('#atlasLienzo')).toBeVisible();
  await expect(protocolo.locator('#atlasTareas [data-tarea^="cl_motor_mano"]')).toHaveCount(0);
  await expect(protocolo.locator('#avisosCaso')).toContainText('qué mano evaluar');
  registrar('El caso bilateral permite explorar ambos lados y no presupone qué mano evaluar');

  // Cargar un caso sólo de formulario no debe heredar puntos ni procedencia automática.
  const regionesManuales = ['motor', 'broca', 'occipital'];
  await protocolo.evaluate(c => { ponerCaso(c); pintar(); }, { ...CASO, regiones: regionesManuales });
  async function comprobarManuales() {
    await sinMarca();
    assert.deepEqual(new Set((await caso()).regiones), new Set(regionesManuales));
    for (const region of regionesManuales)
      await expect(protocolo.locator('#regiones input[value="' + region + '"]')).toBeChecked();
  }
  await comprobarManuales();
  for (const ladoCaso of ['der', 'medial']) {
    await protocolo.locator('#hemisferio').selectOption(ladoCaso);
    await expect(protocolo.locator('#hemisferio')).toHaveValue(ladoCaso);
    await comprobarManuales();
  }
  registrar('Cargar sin atlas conserva las tres regiones manuales y cero puntos al cambiar el hemisferio');

  await protocolo.locator('#atlasLado').selectOption('izq');
  await vistaLateral();
  await elegir('broca', 'izq');
  await cantidad(1);
  assert.deepEqual(new Set((await caso()).atlas.manuales), new Set(regionesManuales));
  await protocolo.locator('#atlasVaciar').click();
  await comprobarManuales();
  registrar('Añadir un punto cortical y vaciarlo conserva todas las regiones de un caso cargado sin atlas');

  await protocolo.locator('#nuevoPlan').click();
  await sinMarca();
  assert.deepEqual((await caso()).regiones, []);
  await expect(protocolo.locator('#misProtocolos option[value="' + idGuardado + '"]')).toHaveCount(1);
  assert.equal(aplicacion.windows().length, 1);
  assert.deepEqual(solicitudesRed, [], 'El atlas intentó acceder a la red');
  assert.deepEqual(errores, []);
  registrar('Nuevo limpia el caso actual, conserva el protocolo guardado y no abre ventanas ni conexiones externas');
  informe.resultado = 'OK';
  informe.limites = 'Prueba funcional con caso inventado. No valida anatomía individual, precisión de localización ni recomendaciones clínicas.';
}

(async () => {
  try { await main(); }
  catch (error) {
    informe.resultado = 'ERROR';
    informe.error = error.stack || String(error);
    console.error(informe.error);
    await captura('fallo-atlas.png').catch(() => {});
    process.exitCode = 1;
  } finally {
    if (aplicacion) await aplicacion.close().catch(() => {});
    informe.perfil = perfil && path.basename(perfil);
    fs.writeFileSync(path.join(salida, 'prueba-atlas-electron.json'), JSON.stringify(informe, null, 2));
  }
})();

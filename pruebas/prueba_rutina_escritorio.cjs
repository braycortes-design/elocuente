'use strict';
// De las regiones del caso a la rutina en Paradigmas, su avance, el archivo que la lleva a otra computadora
// y los tiempos del equipo leídos de un DICOM. Todo con datos inventados.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { _electron } = require('playwright');
const { expect } = require('playwright/test');

if (process.argv.length !== 4) throw new Error('Uso: node prueba_rutina_escritorio.cjs <electron> <app o app.asar>');
const salida = fs.mkdtempSync(path.join(os.tmpdir(), 'elocuente-rutina-'));
const errores = [], red = [];
const ok = (t) => console.log('OK:', t);
let aplicacion, consola;

// ---------- DICOM de mentira, explicit VR little endian ----------
const LARGOS = new Set(['OB', 'OW', 'SQ', 'UN', 'UT']);
function el(g, e, vr, valor) {
  let v = Buffer.isBuffer(valor) ? valor : vr === 'FD' ? (() => { const b = Buffer.alloc(8); b.writeDoubleLE(valor); return b; })() :
    vr === 'FL' ? (() => { const b = Buffer.alloc(4); b.writeFloatLE(valor); return b; })() : vr === 'SL' ? (() => { const b = Buffer.alloc(4); b.writeInt32LE(valor); return b; })() : Buffer.from(String(valor), 'latin1');
  if (v.length % 2) v = Buffer.concat([v, Buffer.from(vr === 'UI' ? '\0' : ' ')]);
  const c = Buffer.alloc(LARGOS.has(vr) ? 12 : 8); c.writeUInt16LE(g, 0); c.writeUInt16LE(e, 2); c.write(vr, 4, 'latin1');
  if (LARGOS.has(vr)) c.writeUInt32LE(v.length, 8); else c.writeUInt16LE(v.length, 6);
  return Buffer.concat([c, v]);
}
const marca = (g, e, n) => { const b = Buffer.alloc(8); b.writeUInt16LE(g, 0); b.writeUInt16LE(e, 2); b.writeUInt32LE(n, 4); return b; };
function sqAbierta(g, e, dentro) { // secuencia de largo indefinido, como las del Philips
  const c = Buffer.alloc(12); c.writeUInt16LE(g, 0); c.writeUInt16LE(e, 2); c.write('SQ', 4, 'latin1'); c.writeUInt32LE(0xffffffff, 8);
  return Buffer.concat([c, marca(0xfffe, 0xe000, 0xffffffff), dentro, marca(0xfffe, 0xe00d, 0), marca(0xfffe, 0xe0dd, 0)]);
}
function dicom(s) {
  return Buffer.concat([Buffer.alloc(128), Buffer.from('DICM'), el(2, 0x10, 'UI', '1.2.840.10008.1.2.1'),
    el(8, 8, 'CS', s.derivada ? 'DERIVED\\SECONDARY' : 'ORIGINAL\\PRIMARY'), el(8, 0x60, 'CS', s.mod || 'MR'), el(8, 0x103e, 'LO', s.nombre),
    // Señuelo: dentro de una secuencia hay otra serie con otros números. No deben ganarle a los de afuera.
    sqAbierta(8, 0x1115, Buffer.concat([el(0x18, 0x80, 'DS', '1'), el(0x20, 0xe, 'UI', '9.9.9')])),
    el(0x10, 0x10, 'PN', 'PACIENTE^INVENTADO'), el(0x10, 0x20, 'LO', 'EXP-INVENTADO'),
    el(0x18, 0x20, 'CS', s.tec || 'GR'), el(0x18, 0x23, 'CS', s.dim || '2D'), el(0x18, 0x50, 'DS', '3'), el(0x18, 0x80, 'DS', s.tr), el(0x18, 0x81, 'DS', s.te),
    el(0x18, 0x87, 'DS', s.campo || 3), el(0x18, 0x1314, 'DS', '90'), ...(s.dur ? [el(0x18, 0x9073, 'FD', s.dur)] : []),
    el(0x20, 0xe, 'UI', s.uid), el(0x20, 0x105, 'IS', s.din || 1), el(0x28, 0x30, 'DS', '2\\2'), el(0x2001, 0x1018, 'SL', s.cortes || 45), el(0x2001, 0x1081, 'IS', s.din || 1),
    el(0x7fe0, 0x10, 'OW', Buffer.alloc(64))]);
}
function estudio(campo) {
  const d = fs.mkdtempSync(path.join(salida, 'estudio-'));
  [{ nombre: 'FE_EPI tarea', uid: '1.1', tr: 3000, te: 35, din: 120, dur: 368.962 }, { nombre: 'sT1W_3D_TFE', uid: '1.2', tr: 6.2, te: 2.8, dim: '3D', dur: 188.992 },
    { nombre: 'DTI_64dir', uid: '1.3', tr: 8984, te: 119, tec: 'SE', dur: 380.83 }, { nombre: 'Mapa', uid: '1.4', tr: 3000, te: 35, dur: 5, derivada: true }, { nombre: 'TC', uid: '1.5', tr: 1, te: 1, mod: 'CT' }]
    .forEach((s, i) => { for (let k = 0; k < 3; k++) fs.writeFileSync(path.join(d, `IM_${i}${k}`), dicom({ ...s, campo })); });
  fs.writeFileSync(path.join(d, 'LEEME.txt'), 'no es DICOM'); fs.writeFileSync(path.join(d, 'roto'), Buffer.alloc(500, 7));
  return d;
}

// ---------- ExamCard de mentira: el SOAP de Philips con su bloque binario de parámetros ----------
function parametros(o) {
  const l = Object.entries(o), tabla = Buffer.alloc(32 + 50 * l.length), datos = []; let fin = tabla.length;
  tabla.writeInt32LE(8, 24); tabla.writeInt32LE(l.length, 28);
  l.forEach(([k, x], i) => {
    const q = 32 + 50 * i, v = typeof x === 'string' ? Buffer.from(x + '\0') : Buffer.alloc(4), tipo = typeof x === 'string' ? 2 : Array.isArray(x) ? 0 : 1;
    if (tipo === 0) v.writeFloatLE(x[0]); else if (tipo === 1) v.writeInt32LE(x);
    tabla.write(k + '\0basura', q, 33, 'latin1'); tabla.writeInt32LE(tipo, q + 34); tabla.writeInt32LE(1, q + 38); tabla.writeInt32LE(fin - (q + 46), q + 46);
    datos.push(v); fin += v.length;
  });
  return Buffer.concat([tabla, ...datos]).toString('base64').replace(/(.{76})/g, '$1\r\n');
}
function examcard(sistema, seqs) {
  const N = 'xmlns:a="urn:inventado"';
  return `<S:Envelope xmlns:S="http://schemas.xmlsoap.org/soap/envelope/"><S:Body><a:ExamCard id="ref-1" ${N}><name id="ref-2">Inventada</name><mainSystemType>AWASW_MST_WA${sistema}</mainSystemType></a:ExamCard>` +
    seqs.map(([nombre, metodo, p], i) => `<a:ScanProcedure id="ref-${10 + i}" ${N}><parameterData href="#ref-${50 + i}"/><methodDescription id="ref-${70 + i}">${metodo}</methodDescription><name id="ref-${90 + i}">${nombre}</name></a:ScanProcedure><Array id="ref-${50 + i}">${parametros(p)}</Array>`).join('') + '</S:Body></S:Envelope>';
}
const EPI = { IF_str_total_scan_time: '05:09.0', IF_act_rep_time_echo_time: '2000 / 40', IF_min_rep_time_echo_time: '1000 / 11', IF_meas_matrix_size: '64 x 62', EX_ACQ_flip_angle: [80], EX_DYN_study: 1, EX_DYN_nr_scans: 150, EX_DYN_nr_dummy_dynamic_scans: 0, EX_DYN_synch_ext_dev: 0,
  EX_GEO_voxel_size_m: [3.5], EX_GEO_voxel_size_p: [3.5], EX_GEO_voxel_size_s: [4], EX_STACKS_0__slices: 16, EX_STACKS_0__slice_gap: [0], EX_GEO_sense_p_red_factor: [1.8] };
const FICHA = [['Tarea', 'TRA FEEPI 2000 40 80', EPI], ['Tarea', 'TRA FEEPI 2000 40 80', EPI], ['T1W_3D_TFE', 'SAG T1TFE', { IF_str_total_scan_time: '04:20.6', IF_act_rep_time_echo_time: '7.3 / 3.4', EX_DYN_study: 0, EX_STACKS_0__slices: 170 }],
  ['DTI_x', 'TRA DwiSE', { IF_str_total_scan_time: '06:06.8', IF_act_rep_time_echo_time: '2911', EX_ACQ_first_echo_time: [84], EX_DYN_study: 0, EX_DIFF_b_factor: 800 }], ['Survey', 'MST T1TFE', { IF_str_total_scan_time: '00:17.5', IF_act_rep_time_echo_time: '15 / 5.2', EX_DYN_study: 0 }],
  ['B0_PreScan', '', { IF_str_total_scan_time: '00:17.7', IF_act_rep_time_echo_time: '11 / 2.6', EX_DYN_study: 0 }]];

const bloque = (condicion, duracion, texto) => ({ condicion, duracion, estimulo: texto ? { clase: 'texto', texto } : { clase: 'fijacion' } });
const corto = (nombre, clinico) => ({ nombre, descripcion: '', instrucciones: 'Prueba.', ...(clinico ? { clinico } : {}), secuencia: [bloque('reposo', 1), bloque('tarea', 1, 'YA')] });

async function abrirApp() {
  const perfil = fs.mkdtempSync(path.join(salida, 'perfil-')), env = { ...process.env }; delete env.ELECTRON_RUN_AS_NODE;
  aplicacion = await _electron.launch({ executablePath: path.resolve(process.argv[2]), args: [path.resolve(process.argv[3]), '--user-data-dir=' + perfil], env, timeout: 30000 });
  await aplicacion.context().route(/^https?:\/\//, (r) => { red.push(r.request().url()); return r.abort(); });
  consola = await aplicacion.firstWindow(); consola.setDefaultTimeout(10000);
  consola.on('pageerror', (e) => errores.push(e.message));
  consola.avisos = []; consola.on('dialog', (d) => { consola.avisos.push(d.message()); return d.accept(); });
  await consola.waitForFunction(() => typeof actual === 'function' && actual() && typeof propios !== 'undefined');
  await consola.evaluate(() => document.getElementById('splash')?.remove());
}
async function protocolo() {
  await consola.locator('#irProtocolo').click();
  const m = await (await consola.locator('#protocolo').elementHandle()).contentFrame();
  // Los paradigmas propios se releen al entrar a la sección.
  await m.waitForFunction(() => typeof plan !== 'undefined' && plan && typeof propios !== 'undefined');
  await expect.poll(() => m.evaluate(async () => JSON.stringify(propios) === JSON.stringify(await Almacen.todos()))).toBe(true);
  return m;
}
const nombres = () => consola.locator('#rutina button.par').evaluateAll((l) => l.map((b) => b.title));
const titulo = (n) => consola.evaluate((x) => partes(x).titulo, n);
const estados = () => consola.locator('#rutina button.par small').allInnerTexts();
async function abrirArchivo(datos, nombre = 'archivo.json') {
  consola.avisos.length = 0;
  await consola.setInputFiles('#archivo', { name: nombre, mimeType: 'application/json', buffer: Buffer.from(typeof datos === 'string' ? datos : JSON.stringify(datos)) });
}
async function correr() { // inicio manual: es una corrida de verdad, no una simulada
  await consola.waitForFunction(() => conectada && ultimoEstado?.estado === 'listo' && ultimoEstado);
  await consola.locator('#bArmar').click(); await consola.waitForFunction(() => ultimoEstado?.estado === 'armado');
  await consola.locator('#bManual').click();
  await consola.waitForFunction(() => ultimoEstado?.estado === 'corriendo');
  await consola.waitForFunction(() => ultimoEstado?.estado === 'terminado' && !corriendo);
}

(async () => {
  await abrirApp();
  await consola.locator('#rutina button', { hasText: 'Armar la rutina del caso' }).click(); await expect(consola.locator('#protocolo')).toBeVisible();
  await consola.locator('#irEditor').click(); await expect(consola.locator('#protocolo')).toBeHidden(); await expect(consola.locator('#bNuevo')).toBeVisible();

  // ---------- un paradigma propio que dice qué evalúa ----------
  await consola.evaluate(async (l) => { for (const p of l) await agregar(p); }, [corto('Corto de Broca'), corto('Corto derecho', { dominio: 'lenguaje', regiones: ['broca'], hemisferio: 'der' }), corto('Sin regiones')]);
  await consola.locator('#lista button.par', { hasText: 'Corto de Broca' }).click();
  await consola.locator('#editor .ed-reg input[value="broca"]').check();
  await consola.locator('#editor [data-c="dominio"]').selectOption('lenguaje');
  // Sin esperar el guardado automático: cambiar de sección guarda lo pendiente.
  let m = await protocolo();
  await m.locator('#equipo').selectOption('ingenia3');
  for (const r of ['motor', 'broca']) await m.locator(`#regiones input[value="${r}"]`).check();
  let l = await m.evaluate(() => plan.fmri.map((f) => f.par.nombre));
  assert.ok(l.includes('Corto de Broca')); assert.ok(!l.includes('Corto derecho')); assert.ok(!l.includes('Sin regiones'));
  await m.locator('#hemisferio').selectOption('der');
  assert.ok((await m.evaluate(() => plan.fmri.map((f) => f.par.nombre))).includes('Corto derecho'));
  await m.locator('#hemisferio').selectOption('izq');
  ok('Un paradigma propio entra al plan sólo si toca una región del caso y el lado corresponde');

  // ---------- quitar, repetir, mover y agregar ----------
  // Al quitar tareas queda tiempo y puede entrar una opcional, así que se repite hasta que no quede ninguna.
  const sobra = () => m.evaluate(() => plan.fmri.find((f) => f.id.startsWith('cl_') && f.id !== 'cl_motor_mano_der' && !f.omitida)?.par.nombre);
  for (let n = await sobra(); n; n = await sobra()) await m.getByLabel('Incluir ' + n, { exact: true }).uncheck();
  await m.getByLabel('Corridas de Corto de Broca').selectOption('2');
  await m.locator('#rutinaAgregar').selectOption({ label: 'Sin regiones' });
  await m.getByLabel('Subir Corto de Broca').click();
  while (await m.evaluate(() => plan.fmri.filter((f) => !f.omitida)[0].par.nombre) !== 'Corto de Broca') await m.getByLabel('Subir Corto de Broca').click();
  const act = await m.evaluate(() => plan.fmri.filter((f) => !f.omitida).map((f) => [f.par.nombre, f.corridas, f.segundos]));
  // 2 s de tarea con TR de 3 s son 1 dinámica: 3 s más 12 de arranque y 60 de pausa, dos veces.
  assert.deepEqual(act[0], ['Corto de Broca', 2, 150]);
  assert.deepEqual(act.map((x) => x[0]).sort(), ['Corto de Broca', 'Motor · mano derecha (20/20)', 'Sin regiones'].sort());
  await m.locator('#menuPlan > summary').click(); await m.locator('#guardarPlan').click(); await m.locator('#tituloPlan').fill('Broca breve'); await m.locator('#confirmarPlan').click();
  const orden = act.map((x) => x[0]);
  await m.locator('#nuevoPlan').click();
  await expect(m.locator('#rutinaVacia')).toContainText('Marca un punto'); await expect(m.locator('#atlasTareas [data-tarea]')).toHaveCount(0); await expect(m.locator('#bRutina')).toBeDisabled();
  await m.locator('#misProtocolos').selectOption({ label: 'Broca breve' });
  assert.deepEqual(await m.evaluate(() => plan.fmri.filter((f) => !f.omitida).map((f) => f.par.nombre)), orden);
  ok('Quitar, repetir, mover y agregar se guardan con el protocolo y vuelven igual');

  // ---------- cargarla y correrla ----------
  const archivo = await m.evaluate(async () => {
    const crear = URL.createObjectURL, clic = HTMLAnchorElement.prototype.click; let b, n;
    URL.createObjectURL = (x) => { b = x; return 'blob:prueba'; }; HTMLAnchorElement.prototype.click = function () { n = this.download; };
    document.getElementById('bRutinaArchivo').click(); URL.createObjectURL = crear; HTMLAnchorElement.prototype.click = clic;
    return { n, texto: await b.text() };
  });
  assert.equal(archivo.n, 'Broca_breve.json');
  await m.locator('#bRutina').click();
  await expect(consola.locator('#protocolo')).toBeHidden();
  await expect(consola.locator('#rutina .grupo-l')).toHaveText('Rutina: Broca breve');
  assert.deepEqual(await nombres(), orden); assert.deepEqual((await estados())[0], '0 de 2');
  await expect(consola.locator('#nombre')).toHaveText('Corto de Broca'); await expect(consola.locator('#aTr')).toHaveValue('3'); await expect(consola.locator('#aRun')).toHaveValue('1');
  ok('La rutina completa queda en Paradigmas, en su orden, con el TR del equipo y la primera tarea lista');

  const nueva = aplicacion.waitForEvent('window');
  await consola.locator('#bAbrir').click(); const paciente = await nueva; paciente.on('pageerror', (e) => errores.push(e.message));
  await correr();
  assert.equal((await estados())[0], '1 de 2'); await expect(consola.locator('#sigue')).toContainText('Falta otra corrida');
  await consola.locator('#bSiguiente').click(); await expect(consola.locator('#aRun')).toHaveValue('2');
  await correr();
  assert.equal((await estados())[0], 'hecha'); await expect(consola.locator('#sigue')).toContainText('Sigue «' + await titulo(orden[1]) + '»');
  assert.deepEqual(await consola.evaluate(() => JSON.parse(localStorage.getItem('pf_corridas')).map((c) => [c.nombre, c.run, c.dominio])), [['Corto de Broca', 2, 'lenguaje'], ['Corto de Broca', 1, 'lenguaje']]);
  ok('Cada corrida avanza la rutina, sube el número de corrida y dice cuál sigue');

  await consola.locator('#aSujeto').fill('002'); await consola.locator('#aSujeto').dispatchEvent('change');
  assert.equal((await estados())[0], '0 de 2');
  await consola.locator('#aSujeto').fill(''); await consola.locator('#aSujeto').dispatchEvent('change');
  assert.equal((await estados())[0], 'hecha');
  await consola.locator('#aSimular').check();
  const iCorto = orden.indexOf('Sin regiones');
  await consola.locator('#rutina button.par').nth(iCorto).click();
  await consola.waitForFunction(() => conectada && ultimoEstado?.estado === 'listo' && actual().nombre === 'Sin regiones');
  await consola.locator('#bArmar').click();
  await consola.waitForFunction(() => ultimoEstado?.estado === 'terminado' && !corriendo);
  assert.equal((await estados())[iCorto], 'simulada');
  await consola.locator('#aSimular').uncheck();
  ok('El avance es de cada participante y una corrida simulada no cuenta como hecha');

  // ---------- archivos ----------
  const antes = await consola.evaluate(() => propios.length);
  await abrirArchivo(archivo.texto);
  await expect.poll(() => consola.avisos.join(), 'Debe avisar antes de cambiar una rutina a medias').toContain('va a medias');
  await expect.poll(async () => (await estados())[0]).toBe('0 de 2');
  assert.equal(await consola.evaluate(() => propios.length), antes, 'Reabrir la misma rutina no duplica paradigmas');
  for (const [datos, dice] of [['{', 'dañado'], [{ a: 1 }, 'ninguno de los dos'], [{ fmri: [] }, 'ninguna tarea'], [{ fmri: [{ id: 'propio_x', nombre: 'Perdido' }] }, '«Perdido» no viene'], [{ nombre: 'X', secuencia: [bloque('a', 0)] }, 'mayor que 0']]) {
    await abrirArchivo(datos); await consola.waitForFunction(() => true); await expect.poll(() => consola.avisos.join()).toContain(dice);
  }
  assert.deepEqual(await nombres(), orden, 'Un archivo malo no cambia la rutina');
  // Un plan de la 0.8.1: sin paradigmas dentro, con sus corridas y su TR.
  await abrirArchivo({ creado: '2026-12-20', caso: {}, sesion: [], procesamiento: { equipo: 'Ingenia 3T' }, fmri: [{ id: 'cl_motor_pie', nombre: 'Motor', dinamicas: 104, tr: 2.5, corridas: 2 }, { id: 'cl_leng_rimas', nombre: 'Rimas', tr: 2.5, corridas: 1 }] });
  await expect(consola.locator('#nombre')).toHaveAttribute('title', 'Motor · pies (20/20)'); assert.equal((await nombres()).length, 2); await expect(consola.locator('#aTr')).toHaveValue('2.5');
  // Regiones inventadas en un archivo ajeno no llegan al plan.
  await abrirArchivo({ ...corto('Ajeno'), clinico: { dominio: 'xx', regiones: ['broca', 'inventada', 5], requiere: 'lee' } });
  await expect(consola.locator('#nombre')).toHaveText('Ajeno');
  assert.deepEqual(await consola.evaluate(() => [actual().clinico.regiones, actual().clinico.requiere, PF.dominio(actual())]), [['broca'], [], 'motor']);
  await consola.locator('#rutina button', { hasText: 'Quitar' }).click();
  await consola.locator('#rutina select').selectOption({ label: 'Broca breve' });
  assert.deepEqual(await nombres(), orden);
  ok('Se abren rutinas nuevas, planes de la versión anterior y protocolos guardados; los archivos malos se explican');
  await aplicacion.close();

  // ---------- otra computadora ----------
  await abrirApp();
  assert.equal(await consola.evaluate(() => propios.length), 0);
  await abrirArchivo(archivo.texto);
  await expect(consola.locator('#rutina .grupo-l')).toHaveText('Rutina: Broca breve');
  assert.deepEqual(await nombres(), orden);
  assert.deepEqual((await consola.evaluate(async () => (await Almacen.todos()).map((p) => p.nombre))).sort(), ['Corto de Broca', 'Sin regiones']);
  ok('El archivo lleva los paradigmas propios a una computadora que no los tenía');

  // ---------- tiempos y parámetros ----------
  m = await protocolo();
  await m.locator('#equipo').selectOption('ingenia3'); await m.locator('#regiones input[value="motor"]').check();
  const seg = (texto) => m.evaluate((t) => { const s = plan.sesion.find((x) => x.paso.includes(t)); return [s.seg, s.estimado]; }, texto);
  assert.deepEqual(await seg('sin contraste'), [300, true]);
  await expect(m.locator('#eSesion')).toHaveText('minutos de sesión, estimados');
  const tr = m.locator('[data-tiempo="tr"]');
  await m.locator('#dTiempos > summary').click();
  await tr.fill('2'); await tr.press('Enter');
  assert.deepEqual(await m.evaluate(() => { const f = plan.fmri.find((x) => x.id === 'cl_motor_mano_der'); return [plan.equipo.tr, f.dinamicas, f.analisis.nvol, plan.equipo.bold.tr]; }), [2, 130, 130, '2000 ms']);
  await expect(m.locator('#tablaTiempos tr').first()).toContainText('Lo pusiste tú');
  const t1 = m.locator('[data-tiempo="t1"]'); await t1.fill('nada'); await t1.press('Enter');
  await expect(m.locator('#estadoDicom')).toContainText('no se entendió'); assert.deepEqual(await seg('sin contraste'), [300, true]);
  await t1.fill('4:30'); await t1.press('Enter'); assert.deepEqual(await seg('sin contraste'), [270, false]);
  await m.locator('#bRutina').click(); await expect(consola.locator('#aTr')).toHaveValue('2'); // antes el plan regresaba el TR al de fábrica
  m = await protocolo();
  ok('Un TR o un tiempo corregido a mano cambia dinámicas, minutos y la consola, y dice que lo pusiste tú');

  await m.locator('#carpetaDicom').setInputFiles(estudio(3));
  await expect(m.locator('#dDicom')).toBeVisible();
  assert.deepEqual(await m.locator('#dicomSeries b').allInnerTexts(), ['DTI_64dir', 'FE_EPI tarea', 'sT1W_3D_TFE']);
  assert.deepEqual(await m.locator('#dicomSeries select').evaluateAll((l) => l.map((s) => s.value)), ['dti', 'bold', 't1']);
  await expect(m.locator('#dicomSeries')).toContainText('dura 3:09'); // 188.99 s, como lo redondea la consola
  await m.locator('#dicomUsar').click();
  assert.deepEqual(await seg('sin contraste'), [189, false]); assert.deepEqual(await seg('DTI'), [381, false]);
  // 120 dinámicas de 3 s son 360 s y la serie duró 368.96: el arranque es de 9 s.
  assert.deepEqual(await m.evaluate(() => [plan.equipo.tr, plan.equipo.tiempos.arranque.valor, plan.equipo.bold.te, plan.equipo.bold.voxel]), [3, 9, '35 ms', '2 × 2 × 3 mm']);
  assert.ok(!(await m.evaluate(() => JSON.stringify({ ...localStorage }))).match(/INVENTADO/), 'No se guarda nada del paciente');
  await m.locator('#carpetaDicom').setInputFiles(estudio(1.5));
  await expect(m.locator('#dicomNota')).toContainText('es de 1.5 T'); await m.locator('#dicomCerrar').click();
  await m.locator('#bFabrica').click(); assert.deepEqual(await seg('sin contraste'), [300, true]); await expect(m.locator('#bFabrica')).toBeDisabled();
  ok('Un DICOM da TR, arranque y duraciones reales sin guardar datos del paciente, y avisa si es de otro campo');

  const cargar = (texto) => m.locator('#archivoFicha').setInputFiles({ name: 'prueba.ExamCard', mimeType: 'application/octet-stream', buffer: Buffer.from(texto) });
  await cargar(examcard('30', FICHA));
  await expect(m.locator('#dicomTitulo')).toHaveText('ExamCard «Inventada»');
  assert.deepEqual(await m.locator('#dicomSeries b').allInnerTexts(), ['Tarea', 'T1W_3D_TFE', 'DTI_x', 'Survey']);
  assert.deepEqual(await m.locator('#dicomSeries select').evaluateAll((l) => l.map((s) => s.value)), ['bold', 't1', 'dti', 'localizador']);
  await expect(m.locator('#dicomSeries')).toContainText('dura 5:09, TR 2.00 s, TE 40 ms, 150 dinámicas, 16 cortes, está 2 veces');
  await expect(m.locator('#dicomSeries .aviso')).toContainText('no habrá trigger'); await expect(m.locator('#dicomSeries .aviso')).toContainText('cubren 64 mm');
  await expect(m.locator('#dicomSeries .aviso')).toContainText('caben unos 32'); // 1000 ms entre 16 cortes son 62.5 ms por corte
  await m.locator('#dicomUsar').click();
  assert.deepEqual(await m.evaluate(() => { const T = plan.equipo.tiempos; return [T.tr.valor, T.arranque.valor, T.t1.valor, T.dti.valor, T.localizador.valor, T.asl.origen, Equipo.origen(T.tr), plan.equipo.bold.te, plan.equipo.bold.acel, plan.equipo.bold.voxel]; }),
    [2, 9, 261, 367, 18, 'estimado', 'ExamCard, «Tarea»', '40 ms', 'SENSE 1.8', '3.5 × 3.5 × 4 mm, matriz 64 × 62']);
  await cargar(examcard('15', FICHA)); await expect(m.locator('#dicomNota')).toContainText('es de 1.5 T'); await m.locator('#dicomCerrar').click();
  for (const malo of ['hola', '<a/>', examcard('30', []), examcard('30', FICHA).replace(/<Array id="ref-50">[^<]{200}/, '<Array id="ref-50">AAAA')]) {
    await cargar(malo); await expect(m.locator('#estadoDicom')).toContainText(/No se pudo leer|no trae secuencias/); await expect(m.locator('#dDicom')).toBeHidden();
  }
  // El perfil de 1.5 T sale de la ExamCard de ese equipo; lo que la ficha no trae sigue siendo estimado.
  await m.locator('#equipo').selectOption('ambition15');
  assert.deepEqual(await m.evaluate(() => { const T = plan.equipo.tiempos; return ['tr', 'arranque', 'localizador', 't1', 'dti', 'dsc', 't1c'].map((k) => [T[k].valor, T[k].origen]); }),
    [[3, 'examcard'], [9, 'examcard'], [18, 'examcard'], [308, 'examcard'], [367, 'examcard'], [180, 'estimado'], [360, 'estimado']]);
  ok('Una ExamCard da TR, arranque, duraciones y avisos de sincronía y cobertura; los archivos ajenos se rechazan');

  assert.deepEqual(errores, []); assert.deepEqual(red, []);
  await aplicacion.close(); console.log('RUTINA OK', salida);
})().catch(async (e) => {
  console.error(e.stack || e); console.error('avisos:', consola?.avisos, 'errores:', errores);
  await consola?.screenshot({ path: path.join(salida, 'fallo.png') }).catch(() => {}); console.error(salida);
  await aplicacion?.close().catch(() => {}); process.exitCode = 1;
});

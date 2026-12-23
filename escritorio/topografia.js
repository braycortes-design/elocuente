// Revisión anatómica en escritorio. No lee estudios previos ni envía archivos al elegirlos.
(() => {
  'use strict';
  const raiz = document.getElementById('topografia');
  if (!raiz) return;
  const regionesPlan = window.Copiloto?.REGIONES || {};
  const roles = ['t1', 'flair', 't1c', 't2'];
  const vaciar = () => Object.fromEntries(roles.map(r=>[r,[]]));
  const activas = () => el("tgMetodo").value.startsWith("glioma_") ? roles : roles.slice(0,2);
  let archivos = vaciar(), revision = 0, ocupado = false;
  let temporizador = null, resultado = null, trabajo = null, aplicando = false;
  let candidatas = [], vistaPrevia = 'candidatas';
  window.revisionAbierta = () => !!resultado || ocupado; // la app lo pregunta antes de reiniciarse
  raiz.innerHTML = `
    <details class="tg-panel pliegue" id="tgPanel">
      <summary>Planear desde la RM previa <span class="q">T1 y FLAIR</span></summary>
      <div class="tg-contenido">
        <div id="tgModos">
          <label>Método para delimitar la lesión
            <select id="tgMetodo">
              <option value="p8">Hiperintensidad FLAIR · foco unilateral</option>
              <option value="glioma_adulto_previo">Glioma adulto antes del tratamiento · BraTS 2021</option>
              <option value="glioma_adulto_tratado">Glioma adulto después del tratamiento · BraTS 2024</option>
              <option value="manual">Dibujar a mano sobre T1 y FLAIR</option>
            </select>
          </label>
          <p class="tg-nota" id="tgPerfil"></p>
          <details><summary>Extracción cerebral y corteza</summary>
            <label>Extracción<select id="tgExtraccion"><option value="auto">Automática · SynthStrip, HD-BET o BET</option>
              <option value="synthstrip">SynthStrip</option><option value="hdbet">HD-BET</option><option value="bet">FSL BET</option>
            </select></label>
            <label><input type="checkbox" id="tgComparar"> Comparar SynthStrip y HD-BET con Dice</label>
            <label><input type="checkbox" id="tgCorteza"> Reconstruir la corteza individual con FastSurfer</label>
            <p class="tg-nota">FastSurfer añade varios minutos en CPU. Genera una superficie de las etiquetas corticales DKT. Sin esta opción se muestra el contorno de intensidad T1.</p>
          </details>
        </div>
        <div class="tg-entradas" id="tgEntradas"></div>
        <p class="tg-nota">Al pulsar Enviar, las series elegidas y sus cabeceras viajan a la Spark vinculada. Usa sólo estudios autorizados del mismo paciente y adquisición.</p>
        <div class="tg-acciones">
          <button type="button" class="b prim" id="tgEnviar" disabled>Enviar a Spark</button>
          <button type="button" class="b" id="tgLimpiar">Limpiar</button>
        </div>
        <progress id="tgAvance" max="100" value="0" aria-label="Avance del envío y análisis" hidden></progress>
        <p id="tgEstado" class="tg-estado" role="status" aria-live="polite">Elige las dos series del mismo estudio.</p>
        <div id="tgRevisionMascaras" hidden>
          <button type="button" class="b prim" id="tgEditar">Revisar y editar en cortes</button>
          <button type="button" class="b" id="tgGuardarRM" hidden>Guardar RM revisada para otra sesión</button>
        </div>
        <div id="tgResultado" hidden>
          <div id="tgMetodoActual"></div>
          <h3>Propuesta para la próxima sesión</h3>
          <p id="tgMensaje"></p>
          <div class="tg-vista-anatomica" id="tgVistaAnatomica">
            <div id="tgEscena"></div>
            <div id="tgZonasResumen"></div>
          </div>
          <section id="tgPlanPrevio" aria-labelledby="tgTituloPlan">
            <h4 id="tgTituloPlan">Tareas y haces antes de adquirir BOLD</h4>
            <div class="tg-vistas" aria-label="Regiones usadas en la vista previa">
              <button type="button" data-vista="candidatas" aria-pressed="true">Candidatas del atlas</button>
              <button type="button" data-vista="seleccion" aria-pressed="false">Tu selección (0)</button>
            </div>
            <p id="tgBasePlan" class="tg-nota" aria-live="polite"></p>
            <div id="tgSugerencias"></div>
            <p class="tg-nota">Vista previa con las reglas del Copiloto y los datos actuales del formulario.
              No cambia el plan ni añade puntos al atlas. Revisa y confirma las regiones para trasladarla.</p>
          </section>
          <fieldset id="tgRevision">
            <legend>Regiones que aceptas para planear</legend>
            <p class="tg-nota">Revisa la máscara y el registro antes de aceptar las regiones. La hiperintensidad FLAIR puede incluir edema u otras alteraciones. Las sugerencias pueden omitir focos o equivocarse de lado.</p>
            <label class="tg-lado" for="tgHemisferio">Hemisferio de la lesión
              <select id="tgHemisferio"><option value="">Revisar hemisferio</option>
                <option value="izq">Izquierdo</option><option value="der">Derecho</option>
                <option value="medial">Línea media / bilateral</option></select>
            </label>
            <div id="tgPropuestas"></div>
            <div id="tgPrecentral" hidden>
              <h4>Giro precentral: precisa el segmento</h4>
              <p class="tg-nota">La parcela 7 de Harvard–Oxford no distingue mano, cara ni pie.
                Estas opciones son manuales: márcalas sólo si la revisión de la RM las justifica.
                El pie está disponible en «Otras regiones».</p>
              <div id="tgSegmentos"></div>
            </div>
            <details id="tgOtras"><summary>Otras regiones del formulario</summary><div id="tgManuales"></div></details>
            <figure id="tgFigura" hidden>
              <button id="tgAmpliar" type="button" aria-label="Ampliar mosaico de revisión">
                <img id="tgMosaico" alt="Mosaico anatómico para revisar el registro y la máscara propuesta de la lesión">
                <span>Revisar registro y máscara · ampliar ↗</span>
              </button>
              <figcaption id="tgPie"></figcaption>
            </figure>
            <p id="tgSinMosaico" class="tg-nota" hidden>No se recibió un mosaico válido. No se puede trasladar este borrador al plan.</p>
            <label class="tg-confirmacion"><input type="checkbox" id="tgConfirmar">
              <span>Revisé el registro, la máscara, el hemisferio y las regiones seleccionadas.
                Acepto trasladarlas como orientación anatómica al plan.</span></label>
            <button type="button" class="b prim" id="tgAplicar" disabled>Usar regiones revisadas en el plan</button>
          </fieldset>
          <dialog id="tgDetalle" aria-label="Revisión del registro y la máscara">
            <form method="dialog"><button class="b chico">Cerrar</button></form>
            <img id="tgGrande" alt="T1, FLAIR y control del registro ampliados">
          </dialog>
          <details class="tg-evidencia">
            <summary>Solapamiento anatómico y fuentes</summary>
            <p class="tg-nota" id="tgVolumen"></p>
            <p class="tg-nota">Los porcentajes se calculan en el espacio del T1. «% máscara» usa como denominador
              la máscara completa y «% región» la parcela dentro del cerebro extraído. No miden función ni riesgo quirúrgico.</p>
            <div class="tg-tabla-scroll"><table>
              <caption>Solapamientos calculados por el servidor</caption>
              <thead><tr><th>Región del atlas</th><th>Lado</th><th>mL</th><th>% máscara</th><th>% región</th><th>Fuente</th></tr></thead>
              <tbody id="tgSolapamientos"></tbody>
            </table></div>
            <ul id="tgFuentes"></ul>
            <h4>Controles técnicos del registro y la máscara</h4>
            <ul id="tgControles"></ul>
          </details>
          <details id="tgAdvertencias"><summary>Limitaciones del método</summary><div id="tgLimites"></div></details>
        </div>
      </div>
    </details>`;
  const el = id => raiz.querySelector('#' + id);
  const texto = valor => typeof valor === 'string' ? valor : '';
  const listado = valor => Array.isArray(valor) ? valor.filter(x => typeof x === 'string') : [];
  const vigente = token => token === revision;
  const lado = valor => ({ izq: 'Izquierdo', der: 'Derecho', medial: 'Medial / bilateral' }[valor] || 'Sin determinar');
  const numero = (valor, decimales) => typeof valor === 'number' && Number.isFinite(valor)
    ? valor.toLocaleString('es-MX', { minimumFractionDigits: decimales, maximumFractionDigits: decimales }) : '—';

  function estado(mensaje, error = false) {
    el('tgEstado').textContent = mensaje;
    el('tgEstado').classList.toggle('tg-error', error);
  }
  function seleccionadas() {
    return [...el('tgRevision').querySelectorAll('input[data-region]:checked')].map(input => input.dataset.region);
  }
  function calcularPrevia() {
    const regiones = vistaPrevia === 'seleccion' ? seleccionadas() : [...candidatas];
    const hemisferio = el('tgHemisferio').value;
    const previa = { regiones, hemisferio, aceptadas: vistaPrevia === 'seleccion', plan: null, haces: [], adicionales: [] };
    if (!resultado || !regiones.length || !hemisferio) return previa;
    if (typeof window.Copiloto?.planear !== 'function' || typeof leerCaso !== 'function') {
      previa.error = 'Las reglas del Copiloto no están disponibles en esta ventana.';
      return previa;
    }
    try {
      const caso = { ...leerCaso(), hemisferio, regiones };
      // Los puntos de otro atlas o una revisión anterior nunca entran en esta propuesta.
      delete caso.atlas; delete caso.topografia;
      previa.plan = window.Copiloto.planear(caso);
      const dti = previa.plan.dti;
      const relacionadas = h => (h.regiones || []).some(id => regiones.includes(id))
        || (h.id === 'CST' && ['tumor', 'mav'].includes(caso.indicacion));
      previa.haces = [
        ...(dti?.haces || []).filter(relacionadas).map(h => ({ ...h, externo: false })),
        ...(dti?.externos || []).map(h => ({ ...h, externo: true })),
      ];
      previa.adicionales = (dti?.haces || []).filter(h => !relacionadas(h));
    } catch (_) {
      previa.error = 'No se pudo calcular la vista previa. Revisa los datos del formulario; el plan no ha cambiado.';
    }
    return previa;
  }
  // El visor consulta este resumen al abrirse; no incluye imágenes, identificadores ni datos del formulario.
  window.resumenPrebold = () => {
    if (!resultado) return { regiones: [], hemisferio: '', aceptadas: false, tareas: [], haces: [] };
    const previa = calcularPrevia();
    return {
      regiones: [...previa.regiones], hemisferio: previa.hemisferio, aceptadas: previa.aceptadas,
      precentral: !el('tgPrecentral').hidden,
      tareas: (previa.plan?.fmri || []).filter(t => !t.omitida).map(t => ({ nombre: texto(t.par?.nombre), motivo: texto(t.motivo) })),
      haces: previa.haces.map(h => ({ nombre: texto(h.nombre), externo: h.externo })),
    };
  };
  function parrafo(contenedor, contenido, clase = '') {
    const p = document.createElement('p'); p.textContent = contenido;
    if (clase) p.className = clase;
    contenedor.append(p); return p;
  }
  function conMotivo(contenedor, nombre, motivo, nota = '') {
    const detalle = document.createElement('details'); detalle.className = 'tg-porque';
    const titulo = document.createElement('summary'); titulo.textContent = nombre; detalle.append(titulo);
    parrafo(detalle, motivo || 'Revisa la pertinencia de esta propuesta con el equipo.');
    if (nota) parrafo(detalle, nota, 'tg-nota');
    contenedor.append(detalle);
  }
  function resumirZonas() {
    const contenedor = el('tgZonasResumen'); contenedor.replaceChildren();
    if (!resultado) return;
    const regiones = Array.isArray(resultado.regiones) ? resultado.regiones : [];
    const nombres = [...new Set(regiones.map(r => texto(r?.nombre)).filter(Boolean))];
    const zonas = nombres.slice(0, 3).join(' · ') + (nombres.length > 3 ? ` · y ${nombres.length - 3} más` : '');
    parrafo(contenedor, `${lado(el('tgHemisferio').value)} · ${zonas || 'Sin parcela cortical identificada'}`, 'tg-zonas');
    parrafo(contenedor, candidatas.length
      ? 'Candidatas para el plan: ' + candidatas.map(id => regionesPlan[id]).join(' · ')
      : 'La anatomía detectada no tiene una correspondencia automática con las regiones del formulario.', 'tg-nota');
    const elegidas = seleccionadas();
    parrafo(contenedor, elegidas.length
      ? 'Marcadas para revisar: ' + elegidas.map(id => regionesPlan[id]).join(' · ')
      : 'Todavía no has aceptado regiones.', 'tg-nota');
  }
  function actualizarPrevia() {
    if (!resultado) return;
    resumirZonas();
    const previa = calcularPrevia(), destino = el('tgSugerencias'); destino.replaceChildren();
    raiz.querySelectorAll('[data-vista]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.dataset.vista === vistaPrevia));
      if (b.dataset.vista === 'seleccion') b.textContent = `Tu selección (${seleccionadas().length})`;
    });
    el('tgBasePlan').textContent = previa.aceptadas
      ? 'Según las regiones que has marcado. Cualquier cambio requiere revisión y confirmación antes de trasladarse al plan.'
      : 'Según las candidatas de Harvard–Oxford, aún sin aceptar. No demuestra función ni dominancia.';
    if (!previa.regiones.length) {
      parrafo(destino, previa.aceptadas
        ? 'Marca las regiones que consideres pertinentes para ver las tareas y los haces que propondría el Copiloto.'
        : 'No hay regiones candidatas con correspondencia directa. Revisa el solapamiento y elige regiones manualmente si procede.');
      return;
    }
    if (!previa.hemisferio) { parrafo(destino, 'Revisa el hemisferio para calcular las tareas y los haces.'); return; }
    if (previa.error || !previa.plan) { parrafo(destino, previa.error || 'La vista previa no está disponible.', 'tg-error'); return; }
    const columnas = document.createElement('div'); columnas.className = 'tg-plan-columnas';
    const tareas = document.createElement('div'), tractos = document.createElement('div');
    const tituloTareas = document.createElement('h5'); tituloTareas.textContent = 'BOLD propuesto'; tareas.append(tituloTareas);
    const activas = previa.plan.fmri.filter(t => !t.omitida);
    for (const tarea of activas) conMotivo(tareas, texto(tarea.par?.nombre), texto(tarea.motivo), texto(tarea.adaptacion));
    if (!activas.length) parrafo(tareas, 'No se propone una tarea de la biblioteca con esta selección.', 'tg-nota');
    const omitidas = previa.plan.fmri.filter(t => t.omitida);
    if (omitidas.length) conMotivo(tareas, `Opcionales omitidas por tiempo (${omitidas.length})`, omitidas.map(t => texto(t.par?.nombre)).join(' · '));
    const tituloHaces = document.createElement('h5'); tituloHaces.textContent = 'Haces de interés'; tractos.append(tituloHaces);
    for (const haz of previa.haces) {
      const relacionadas = (haz.regiones || []).filter(id => previa.regiones.includes(id)).map(id => regionesPlan[id]);
      const motivo = relacionadas.length
        ? 'Regla del Copiloto para ' + relacionadas.join(' · ') + '.'
        : 'Incluido por la regla del Copiloto para la indicación del formulario.';
      conMotivo(tractos, texto(haz.nombre) + (haz.externo ? ' · segunda opinión' : ''), motivo,
        haz.externo ? 'Lo sigue DSI Studio en una capa aparte del reporte, sin validar. Elocuente no lo dibuja por su cuenta.' : texto(previa.plan.dti?.motivo));
    }
    if (!previa.haces.length) parrafo(tractos, 'Sin haces de interés específicos en las reglas para esta selección.', 'tg-nota');
    if (previa.adicionales.length) parrafo(tractos,
      'El procesamiento base incluye también ' + previa.adicionales.map(h => texto(h.nombre)).join(' · ')
      + '; no se añade por el solapamiento de estas regiones.', 'tg-nota');
    parrafo(tractos, 'Son objetivos para planear la futura difusión. La RM previa no muestra los haces ni confirma su afectación.', 'tg-nota');
    columnas.append(tareas, tractos); destino.append(columnas);
    const avisos = (previa.plan.avisos || []).map(a => texto(a.txt)).filter(Boolean);
    if (avisos.length) {
      const detalle = document.createElement('details'); detalle.className = 'tg-avisos';
      const titulo = document.createElement('summary'); titulo.textContent = 'Consideraciones de las reglas'; detalle.append(titulo);
      listaTexto(detalle, avisos); destino.append(detalle);
    }
  }
  function controles() {
    el('tgEnviar').disabled = ocupado || aplicando || !activas().every(rol => archivos[rol].length);
    raiz.querySelectorAll('#tgModos select, #tgModos input').forEach(c=>c.disabled=ocupado||aplicando);
    raiz.querySelectorAll('[data-elegir]').forEach(b => { b.disabled = ocupado || aplicando; });
    el('tgAplicar').disabled = ocupado || aplicando || !resultado || el('tgFigura').hidden || !el('tgMosaico').naturalWidth
      || !el('tgHemisferio').value || !seleccionadas().length || !el('tgConfirmar').checked;
  }
  function descartarResultado() {
    revision++;
    clearTimeout(temporizador); temporizador = null;
    resultado = null; trabajo = null; ocupado = false; aplicando = false;
    candidatas = []; vistaPrevia = 'candidatas';
    window.mostrarEscenaPrevia?.(null);
    document.getElementById("edDialogo")?.close();
    el("tgRevisionMascaras").hidden=true;el("tgGuardarRM").hidden=true;
    el("tgEditar").onclick=el("tgGuardarRM").onclick=null;el("tgMetodoActual").replaceChildren();
    el('tgResultado').hidden = true;
    el('tgDetalle').close();
    el('tgGrande').removeAttribute('src');
    el('tgAdvertencias').open = false;
    el('tgAdvertencias').hidden = false;
    el('tgRevision').hidden = false;
    raiz.querySelector('.tg-evidencia').hidden = false;
    raiz.querySelector('#tgResultado h3').textContent = 'Propuesta para la próxima sesión';
    el('tgMosaico').removeAttribute('src');
    el('tgFigura').hidden = true;
    el('tgSinMosaico').hidden = true;
    el('tgConfirmar').checked = false;
    el('tgHemisferio').value = '';
    for (const id of ['tgPropuestas', 'tgManuales', 'tgSegmentos', 'tgZonasResumen', 'tgSugerencias', 'tgBasePlan', 'tgSolapamientos', 'tgFuentes', 'tgLimites', 'tgControles', 'tgVolumen', 'tgMensaje', 'tgPie']) el(id).replaceChildren();
    el('tgVistaAnatomica').hidden = false;
    el('tgPlanPrevio').hidden = false;
    el('tgPrecentral').hidden = true;
    el('tgOtras').open = false;
    el('tgAvance').hidden = true;
    el('tgAvance').value = 0;
    el('tgRevision').disabled = false;
    el('tgAplicar').textContent = 'Usar regiones revisadas en el plan';
  }
  function limpiar() {
    const enCurso = ocupado;
    descartarResultado();
    archivos = vaciar();
    el("tgMetodo").value="p8";el("tgExtraccion").value="auto";
    el("tgCorteza").checked=el("tgComparar").checked=false;perfil();
    raiz.querySelectorAll('input[type=file]').forEach(input => { input.value = ''; });
    roles.forEach(resumenArchivos);
    controles();
    estado(enCurso ? 'Se descartó la revisión local. El trabajo ya enviado puede continuar en Spark.' : 'Elige las dos series del mismo estudio.');
  }
  // El contenedor llama a esta función al cambiar o crear un protocolo.
  window.limpiarTopografia = limpiar;

  function resumenArchivos(rol) {
    const lista = archivos[rol];
    const peso = lista.reduce((s, f) => s + f.archivo.size, 0) / (1024 * 1024);
    el('tgArchivos-' + rol).textContent = lista.length
      ? `${lista.length} archivo${lista.length === 1 ? '' : 's'} · ${numero(peso, 1)} MiB · ${lista[0].extension === '.dcm' ? 'DICOM' : 'NIfTI'}`
      : 'Sin elegir';
  }
  function prepararArchivos(lista, carpeta) {
    const utiles = [...lista].filter(f => {
      const partes = (f.webkitRelativePath || f.name).split('/');
      return !partes.some(p => p.startsWith('.')) && f.name.toUpperCase() !== 'DICOMDIR';
    });
    if (!utiles.length) throw new Error('No se encontraron imágenes en la selección.');
    const preparados = utiles.map(archivo => {
      const nombre = archivo.name.toLowerCase();
      let extension;
      if (!carpeta && nombre.endsWith('.nii.gz')) extension = '.nii.gz';
      else if (!carpeta && nombre.endsWith('.nii')) extension = '.nii';
      else if (nombre.endsWith('.dcm') || nombre.endsWith('.ima') || !nombre.includes('.')) extension = '.dcm';
      else return null;
      if (!archivo.size) throw new Error('La selección contiene un archivo vacío. Revisa la serie.');
      return { archivo, extension };
    }).filter(Boolean);
    if (!preparados.length) throw new Error('Elige una carpeta DICOM o un archivo NIfTI (.nii o .nii.gz).');
    if (preparados.some(f => f.extension !== '.dcm') && preparados.length !== 1)
      throw new Error('Para cada serie elige un solo NIfTI, o los DICOM de una sola adquisición.');
    if (!carpeta && preparados.length !== utiles.length)
      throw new Error('La selección contiene formatos no admitidos. Elige DICOM o un solo NIfTI.');
    return preparados;
  }
  for (const rol of roles) {
    const fila = document.createElement('div');
    fila.className = 'tg-serie';
    const titulo = document.createElement('strong'); titulo.textContent = ({t1:"T1 3D sin contraste",flair:"FLAIR 3D",t1c:"T1 con contraste",t2:"T2"})[rol];
    fila.dataset.serie=rol;
    fila.append(titulo);
    const acciones = document.createElement('div'); acciones.className = 'tg-selector';
    for (const carpeta of [true, false]) {
      const input = document.createElement('input'); input.type = 'file'; input.hidden = true; input.multiple = true;
      if (carpeta) input.setAttribute('webkitdirectory', '');
      else input.accept = '.dcm,.ima,.nii,.nii.gz';
      input.setAttribute('aria-label', `${rol.toUpperCase()} ${carpeta ? 'carpeta DICOM' : 'archivos DICOM o NIfTI'}`);
      const boton = document.createElement('button'); boton.type = 'button'; boton.className = 'b chico';
      boton.dataset.elegir = rol;
      boton.textContent = carpeta ? 'Carpeta DICOM' : 'DICOM o NIfTI';
      boton.addEventListener('click', () => input.click());
      input.addEventListener('change', () => {
        if (!input.files.length) return;
        descartarResultado();
        archivos[rol] = [];
        try {
          archivos[rol] = prepararArchivos(input.files, carpeta);
          estado('Selección local. Todavía no se ha enviado ningún archivo.');
        } catch (error) { estado(error.message, true); }
        resumenArchivos(rol); controles(); input.value = '';
      });
      acciones.append(boton, input);
    }
    const resumen = document.createElement('span'); resumen.id = 'tgArchivos-' + rol; resumen.className = 'tg-nota';
    resumen.textContent = 'Sin elegir'; acciones.append(resumen);
    fila.append(acciones); el('tgEntradas').append(fila);
  }

  function perfil() {
    const red=activas().length===4;
    for(const fila of raiz.querySelectorAll('[data-serie]')) fila.hidden=!activas().includes(fila.dataset.serie);
    el('tgPerfil').textContent=red
      ? "Usa las cuatro secuencias del mismo estudio sólo si el perfil indicado corresponde al paciente. nnU-Net v2 usa la partición 0. Verifica las etiquetas y el registro en cortes."
      : el('tgMetodo').value==="manual" ? "Traza la máscara corte por corte y calcula qué regiones abarca."
      : "Con T1 y FLAIR puedes planear antes del BOLD. El método busca una zona de señal alta en un hemisferio. Para varios focos puedes dibujar a mano.";
  }
  el("tgModos").addEventListener("change",()=>{
    descartarResultado();perfil();controles();
    estado("Revisa las series seleccionadas para este método antes de enviar.");
  });
  perfil();

  function editar(datos) {
    if (!datos.editor) return;
    const token=revision;
    el("tgRevisionMascaras").hidden=false;
    el("tgEditar").textContent=datos.estado==="dibujo_manual"?"Dibujar en los cortes":"Revisar y editar en cortes";
    el("tgEditar").onclick=()=>{
      try {
        window.revisarMascara(datos.editor,m=>{
          if(!vigente(token))return;
          enviarSeries({mascara:m,huella:datos.editor.huella});
        });
      } catch {estado("No se pudieron abrir los cortes de revisión.",true);}
    };
    el("tgGuardarRM").onclick=async()=>{
      if(!vigente(token))return;
      const r=await window.descargarPrevia(datos.editor).catch(()=>"error");
      if(!vigente(token))return;
      const aviso={lista:"RM revisada guardada. En Resultados elige el T1 actual y el archivo .eloc.",existe:"Ya existe ese archivo. Elige un nombre nuevo.",cancelada:"No se guardó el archivo."};
      estado(aviso[r]||"No se pudo guardar la RM. Usa un archivo nuevo con extensión .eloc.",r==="existe"||r==="error");
    };
  }

  function listaTexto(contenedor, elementos) {
    const ul = document.createElement('ul');
    elementos.forEach(t => { const li = document.createElement('li'); li.textContent = t; ul.append(li); });
    contenedor.append(ul);
  }
  function opcionRegion(id, propuesta, contenedor) {
    const fila = document.createElement('label'); fila.className = 'tg-region';
    const input = document.createElement('input'); input.type = 'checkbox'; input.dataset.region = id;
    const cuerpo = document.createElement('span');
    const nombre = document.createElement('strong'); nombre.textContent = regionesPlan[id]; cuerpo.append(nombre);
    if (propuesta) {
      const origen = document.createElement('small'); origen.textContent = 'Candidata del atlas · marca para incluirla'; cuerpo.append(origen);
      const motivo = document.createElement('span'); motivo.className = 'tg-motivo';
      motivo.textContent = texto(propuesta.motivo) || 'Propuesta por correspondencia anatómica con el atlas. Requiere revisión.';
      cuerpo.append(motivo);
      if (typeof propuesta.solapamiento_ml === 'number' || texto(propuesta.fuente)) {
        const fuente = document.createElement('small');
        const medidas = typeof propuesta.solapamiento_ml === 'number'
          ? `${numero(propuesta.solapamiento_ml, 2)} mL de solapamiento (${numero(propuesta.fraccion_lesion_pct, 1)} % de la máscara). ` : '';
        fuente.textContent = medidas + (texto(propuesta.fuente) || 'Cálculo del servidor a partir de la máscara y el atlas.');
        cuerpo.append(fuente);
      }
    } else {
      const nota = document.createElement('small'); nota.textContent = 'Selección manual, sin propuesta automática para esta región.'; cuerpo.append(nota);
    }
    fila.append(input, cuerpo); contenedor.append(fila);
  }
  function mostrarBorrador(datos, id) {
    resultado = datos; trabajo = id;
    editar(datos);
    const a=datos.anatomia;
    if (a) {
      const dice=Number.isFinite(a.dice_synthstrip_hdbet)?" · Dice entre máscaras SynthStrip y HD-BET "+numero(a.dice_synthstrip_hdbet,3):"";
      parrafo(el('tgMetodoActual'),[datos.metodo,a.metodo,a.superficie==="fastsurfer"?"Corteza FastSurfer":"Superficie por intensidad"].join(" · ")+dice);
      for (const aviso of a.avisos||[]) parrafo(el('tgMetodoActual'),aviso,"tg-nota");
    }
    if (datos.subregiones?.length) {
      if (datos.metodo?.includes("BAMF")) parrafo(el("tgMetodoActual"),"Las zonas 1 y 2 de BAMF conservan su número porque las fuentes discrepan en la identificación de edema y núcleo sin realce.");
      parrafo(el('tgMetodoActual'),datos.subregiones.map(v=>v.nombre+" "+numero(v.volumen_ml,2)+" mL").join(" · "));
      parrafo(el('tgMetodoActual'),"Volúmenes por recuento de vóxeles de cada etiqueta en el T1 a 2 mm. La máscara global excluye la cavidad.","tg-nota");
    }
    el('tgMensaje').textContent = texto(datos.mensaje) || 'Borrador para revisión humana. El solapamiento anatómico orienta la selección; no demuestra función.';
    const png = texto(datos.mosaico_png);
    const imagenValida = png.length < 24 * 1024 * 1024 && /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/.test(png);
    if (imagenValida) {
      el('tgMosaico').src = png;
      el('tgFigura').hidden = false;
      el('tgPie').textContent = texto(datos.orientacion) || 'Mosaico generado por Spark a partir del T1, el FLAIR y la máscara propuesta. Comprueba la alineación y la extensión de la lesión.';
    }
    if (datos.lesion) {
      el('tgVolumen').textContent = `Máscara propuesta de ${numero(datos.lesion.volumen_ml, 2)} mL. Quedan ${numero(datos.lesion.sin_etiqueta_cortical_ml, 2)} mL fuera de las parcelas corticales. ` + texto(datos.lesion.fuente);
    }
    for (const control of datos.controles || []) {
      const li = document.createElement('li');
      li.textContent = [texto(control.nombre).replaceAll('_',' '), control.valor, control.criterio].join(' · ');
      el('tgControles').append(li);
    }
    el('tgSinMosaico').hidden = imagenValida;
    el('tgHemisferio').value = ['izq', 'der', 'medial'].includes(datos.hemisferio) ? datos.hemisferio : '';
    const propuestas = new Map();
    for (const propuesta of Array.isArray(datos.propuestas) ? datos.propuestas : []) {
      if (propuesta && Object.hasOwn(regionesPlan, propuesta.id)) propuestas.set(propuesta.id, propuesta);
    }
    candidatas = [...propuestas.keys()]; vistaPrevia = 'candidatas';
    const regionesAtlas = Array.isArray(datos.regiones) ? datos.regiones : [];
    const precentral = regionesAtlas.some(r => r && Number(r.atlas_codigo) === 7);
    el('tgPrecentral').hidden = !precentral;
    if (!propuestas.size) {
      const p = document.createElement('p'); p.className = 'tg-nota';
      p.textContent = 'No hay una correspondencia suficientemente directa para proponer regiones. Revisa la anatomía y, si procede, elige regiones manualmente.';
      el('tgPropuestas').append(p); el('tgOtras').open = true;
    }
    for (const id of Object.keys(regionesPlan)) {
      const destino = propuestas.has(id) ? 'tgPropuestas'
        : precentral && ['motor', 'motor_lateral'].includes(id) ? 'tgSegmentos' : 'tgManuales';
      opcionRegion(id, propuestas.get(id), el(destino));
    }
    const codigosPropuestos = new Set([...propuestas.values()].flatMap(p => Array.isArray(p.atlas_codigos) ? p.atlas_codigos.map(Number) : []));
    const sinCorrespondencia = [...new Set(regionesAtlas
      .filter(r => r && !codigosPropuestos.has(Number(r.atlas_codigo)))
      .map(r => texto(r.nombre)).filter(Boolean))];
    if (sinCorrespondencia.length) parrafo(el('tgPropuestas'),
      'Sin correspondencia automática: ' + sinCorrespondencia.join(' · ')
      + '. Ese solapamiento se conserva como evidencia anatómica; no añade regiones ni tareas por sí solo.', 'tg-nota tg-sin-correspondencia');
    for (const region of regionesAtlas) {
      if (!region || typeof region !== 'object') continue;
      const tr = document.createElement('tr');
      const valores = [texto(region.nombre), lado(region.hemisferio), numero(region.solapamiento_ml, 2),
        numero(region.fraccion_lesion_pct, 1), numero(region.fraccion_region_pct, 1), texto(region.fuente) || 'No indicada'];
      valores.forEach((valor, i) => { const td = document.createElement('td'); td.textContent = valor; if (i > 1 && i < 5) td.className = 'tg-numero'; tr.append(td); });
      el('tgSolapamientos').append(tr);
    }
    listado(datos.fuentes).forEach(f => { const li = document.createElement('li'); li.textContent = f; el('tgFuentes').append(li); });
    listaTexto(el('tgLimites'), [
      ...listado(datos.limitaciones),
      'La máscara automática y el registro requieren revisión. Una región no propuesta puede seguir siendo relevante.',
      'Al aplicar, se reemplazan el hemisferio, las regiones y los puntos actuales. Revisa los demás datos del caso.',
    ]);
    el('tgResultado').hidden = false;
    actualizarPrevia();
    window.mostrarEscenaPrevia?.(datos.escena3d || null, datos);
    estado('Propuesta lista para preparar la sesión. Revisa la anatomía, las tareas y los haces; confirma las regiones antes de trasladarlas al plan.');
    controles();
  }
  el('tgMosaico').addEventListener('load', () => {
    controles();
    if (resultado && el('tgPanel').open && document.visibilityState === 'visible')
      el('tgResultado').scrollIntoView({block:'start'});
  });
  el('tgAmpliar').onclick = () => {
    if (resultado && el('tgMosaico').naturalWidth) {
      el('tgGrande').src = el('tgMosaico').src;
      el('tgDetalle').showModal();
    }
  };
  el('tgMosaico').addEventListener('error', () => {
    if (!resultado) return;
    el('tgFigura').hidden = true; el('tgSinMosaico').hidden = false; controles();
  });

  async function consultar(id, token) {
    if (!vigente(token)) return;
    try {
      const datos = await window.apiTopografia(`/api/topografias/${id}/estado`, { method: 'GET' });
      if (!vigente(token)) return;
      if(datos.estado==="dibujo_manual"){
        ocupado=false;el("tgAvance").hidden=true;estado(datos.mensaje);editar(datos);controles();return;
      }
      if (datos.estado === 'borrador_revision') {
        ocupado = false; el('tgAvance').hidden = true;
        mostrarBorrador(datos, id); return;
      }
      if (datos.estado === 'bloqueado' || datos.estado === 'error') {
        ocupado = false; el('tgAvance').hidden = true;
        estado(texto(datos.mensaje) || 'El estudio requiere revisión antes de proponer regiones.', true);
        raiz.querySelector('#tgResultado h3').textContent = 'El plan sigue sin cambios';
        el('tgMensaje').textContent = 'Revisa las series y su cobertura. Puedes elegir el trazado manual o marcar regiones en el atlas.';
        const fallos = (datos.controles || []).filter(c => !c.aceptado);
        el('tgAdvertencias').hidden = !fallos.length;
        el('tgAdvertencias').open = !!fallos.length;
        if (fallos.length) listaTexto(el('tgLimites'), fallos.map(c =>
          [texto(c.nombre).replaceAll('_',' '), c.valor, c.criterio].join(' · ')));
        raiz.querySelector('.tg-evidencia').hidden = true;
        el('tgVistaAnatomica').hidden = true;
        el('tgPlanPrevio').hidden = true;
        el('tgResultado').hidden = false;
        el('tgRevision').disabled = true; el('tgRevision').hidden = true;
        controles(); return;
      }
      if (!['en_cola', 'procesando'].includes(datos.estado)) throw new Error('El servidor devolvió un estado de revisión no reconocido.');
      estado(texto(datos.mensaje) || (datos.estado === 'en_cola' ? 'En cola en Spark.' : 'Spark está preparando el registro y el borrador anatómico.'));
      el('tgAvance').removeAttribute('value');
      temporizador = setTimeout(() => consultar(id, token), 2000);
    } catch (error) {
      if (!vigente(token)) return;
      ocupado = false; el('tgAvance').hidden = true;
      estado(error instanceof Error ? error.message : 'No se pudo consultar el progreso.', true); controles();
    }
  }

  el('tgEnviar').addEventListener('click', () => enviarSeries());
  async function enviarSeries(correccion=null) {
    if (ocupado || !activas().every(rol => archivos[rol].length)) return;
    descartarResultado();
    const token = revision;
    const pendientes = activas().flatMap(rol => archivos[rol].map((f, i) => ({ ...f, rol, nombre: String(i + 1).padStart(6, '0') + f.extension })));
    const config={metodo:el("tgMetodo").value,extraccion:el("tgExtraccion").value,
      corteza:el("tgCorteza").checked,comparar:el("tgComparar").checked,huella:correccion?.huella};
    pendientes.push({rol:"opciones",nombre:"1.json",archivo:new Blob([JSON.stringify(config)])});
    if(correccion) pendientes.push({rol:"correccion",nombre:"1.bin",archivo:new Blob([correccion.mascara])});
    ocupado = true; controles(); estado('Preparando el envío a Spark…');
    el('tgAvance').hidden = false; el('tgAvance').value = 0;
    try {
      if (typeof window.apiTopografia !== 'function') throw new Error('La conexión con Spark no está disponible en esta ventana.');
      const nuevo = await window.apiTopografia('/api/topografias', { method: 'POST' });
      if (!vigente(token)) return;
      if (!nuevo || typeof nuevo.id !== 'string' || !/^[a-f0-9]{16,64}$/i.test(nuevo.id)) throw new Error('El servidor no devolvió una referencia válida para este estudio.');
      const id = nuevo.id;
      const total = pendientes.reduce((s, f) => s + f.archivo.size, 0);
      let siguiente = 0, enviados = 0, bytes = 0, fallo = false;
      const enviar = async () => {
        while (vigente(token) && !fallo && siguiente < pendientes.length) {
          const f = pendientes[siguiente++];
          try { await window.apiTopografia(`/api/topografias/${id}/archivos/${f.rol}/${f.nombre}`, { method: 'PUT', body: f.archivo }); }
          catch (error) { fallo = true; throw error; }
          if (!vigente(token) || fallo) return;
          bytes += f.archivo.size; enviados++;
          el('tgAvance').value = 100 * bytes / total;
          estado(`Enviando a Spark: ${enviados} de ${pendientes.length} archivos · ${numero(bytes / (1024 * 1024), 1)} de ${numero(total / (1024 * 1024), 1)} MiB.`);
        }
      };
      await Promise.all(Array.from({ length: Math.min(4, pendientes.length) }, enviar));
      if (!vigente(token)) return;
      estado('Series enviadas. Solicitando el borrador anatómico…');
      el('tgAvance').removeAttribute('value');
      await window.apiTopografia(`/api/topografias/${id}/analizar`, { method: 'POST' });
      if (vigente(token)) await consultar(id, token);
    } catch (error) {
      if (!vigente(token)) return;
      ocupado = false; el('tgAvance').hidden = true;
      estado(error instanceof Error ? error.message : 'No se pudieron enviar las series.', true); controles();
    }
  }
  el('tgLimpiar').addEventListener('click', limpiar);
  raiz.querySelectorAll('[data-vista]').forEach(boton => boton.addEventListener('click', () => {
    vistaPrevia = boton.dataset.vista;
    actualizarPrevia();
  }));
  el('tgRevision').addEventListener('change', event => {
    el('tgAplicar').textContent = 'Usar regiones revisadas en el plan';
    if (event.target !== el('tgConfirmar')) el('tgConfirmar').checked = false;
    if (event.target.matches('input[data-region]') || event.target === el('tgConfirmar')) vistaPrevia = 'seleccion';
    actualizarPrevia();
    controles();
  });
  document.getElementById('caso')?.addEventListener('change', () => {
    if (!resultado || aplicando) return;
    el('tgConfirmar').checked = false;
    actualizarPrevia(); controles();
  });
  el('tgAplicar').addEventListener('click', async () => {
    controles(); if (el('tgAplicar').disabled) return;
    const token = revision, id = trabajo;
    const propuesta = {
      hemisferio: el('tgHemisferio').value, regiones: seleccionadas(),
      procedencia: { tipo: 'topografia_anatomica_revisada', version: 1, topografia_id: id,
        revision_humana: true, metodo:resultado.metodo, fuentes: listado(resultado.fuentes), limitaciones: listado(resultado.limitaciones) },
    };
    aplicando = true; controles(); el('tgRevision').disabled = true;
    try {
      if (typeof window.aplicarTopografia !== 'function') throw new Error('No está disponible la transferencia al plan.');
      const aceptado = await window.aplicarTopografia(propuesta);
      if (!vigente(token)) return;
      if (aceptado) {
        estado('Regiones revisadas trasladadas al plan. Comprueba las tareas propuestas y las características del caso.');
        el('tgAplicar').textContent = 'Regiones trasladadas al plan';
        el('tgGuardarRM').hidden=!resultado.editor;
        if(resultado.editor)estado("Regiones trasladadas. Puedes guardar la RM revisada para registrarla con el T1 de la sesión BOLD.");
        el('tgConfirmar').checked = false;
      } else estado('El plan no se modificó. Revisa su estado antes de intentarlo de nuevo.', true);
    } catch (error) {
      if (vigente(token)) estado(error instanceof Error ? error.message : 'No se pudo trasladar la selección al plan.', true);
    } finally {
      if (vigente(token)) { aplicando = false; el('tgRevision').disabled = false; controles(); }
    }
  });
  window.addEventListener('pagehide', () => { revision++; clearTimeout(temporizador); });
})();

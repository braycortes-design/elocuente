// La misma ventana abre una RM previa, el reporte de un solo estudio o el ejemplo local.
// Las referencias de una fase se descartan al cerrar. No se combinan estudios por nombre.
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const tipos = {
    cerebro:["Anatomía",["#edf2f4"]], lesion:["Máscara",["#ff4a32"]],
    subregion:["Subregiones estimadas",["#60cfeb","#eeae66","#fc5481","#b49df8"]],
    parcela:["Atlas registrado",["#36d8d2","#e3b860","#b59cff","#84beee","#8ac269","#e980b1"]],
    tracto:["Tractografía",["#44ecd4","#51b6ff","#f6c34e","#fa8e49"]],
    fmri:["fMRI de tareas",["#db7dff","#ffff79","#ff7ab7","#9ffe88","#a5aeff","#ffa332"]],
    reposo:["Reposo",["#9fb7ff","#ffa264"]]
  };
  const nodo = (tipo, texto, clase) => {
    const el=document.createElement(tipo);
    if (texto) el.textContent=texto;
    if (clase) el.className=clase;
    return el;
  };
  function fuentes(contenedor,capas,avisos) {
    const detalles=nodo("details",null,"v3Fuentes");
    detalles.append(nodo("summary","Datos y método"));
    for (const c of capas) {
      detalles.append(nodo("strong",c.nombre),nodo("p",c.fuente));
      if (c.alineacion) detalles.append(nodo("p",c.alineacion));
    }
    for (const aviso of avisos || []) detalles.append(nodo("p",aviso));
    contenedor.append(detalles);
  }
  function propuesta(contenedor,p,dialogo) {
    const plan=nodo("div",null,"v3Plan");
    plan.append(nodo("h3",p.aceptadas?"Según tu selección":"Propuesta antes del BOLD"));
    if (!p.regiones.length) plan.append(nodo("p","Revisa la anatomía y selecciona las regiones para calcular las tareas."));
    else {
      const lado={izq:"Izquierdo",der:"Derecho",medial:"Medial / bilateral"}[p.hemisferio];
      plan.append(nodo("p",[lado,...p.regiones.map(id=>window.Copiloto.REGIONES[id])].filter(Boolean).join(" · ")));
      for (const t of p.tareas) {
        const d=nodo("details");
        d.append(nodo("summary",t.nombre),nodo("p",t.motivo));plan.append(d);
      }
      if (!p.tareas.length) plan.append(nodo("p","Sin tareas propuestas. Revisa los datos y las limitaciones del caso."));
      if (p.haces.length) {
        plan.append(nodo("h3","Tractos a evaluar"));
        for (const h of p.haces) plan.append(nodo("div",h.nombre+(h.externo?" · externo":""),"v3Haz"));
        plan.append(nodo("p","Sugerencias por topografía. Para reconstruir fibras hace falta difusión."));
      }
    }
    if (p.precentral && !p.aceptadas) plan.append(nodo("p","El giro precentral también se superpone con la máscara. Revisa si corresponde explorar mano o cara."));
    const revisar=nodo("button","Revisar propuesta","v3Aplicar");
    revisar.onclick=()=>{dialogo.close();$("tgPlanPrevio")?.scrollIntoView({block:"start"});};
    plan.append(revisar);contenedor.append(plan);
  }
  function abrir(escena,previa=false) {
    if (!escena || escena.version!==1 || escena.espacio!=="T1-RAS-mm" || !Array.isArray(escena.capas) ||
        !escena.capas.some(c=>c.tipo==="cerebro")) throw Error("Modelo incompleto");
    if ($("v3Dialogo")) return;
    const demo=escena.demo===true, simulada=escena.capas.some(c=>c.simulada);
    const lesion=escena.capas.find(c=>c.tipo==="lesion");
    const dlg=nodo("dialog");
    dlg.id="v3Dialogo";
    if (previa) dlg.dataset.previa="1";
    dlg.setAttribute("aria-labelledby","v3Titulo");
    dlg.innerHTML=`
      <div class="v3Cabecera">
        <div><span id="v3Fase"></span><h2 id="v3Titulo"></h2></div>
        <button id="v3Salir" autofocus>Cerrar visor <span aria-hidden="true">×</span></button>
      </div>
      <div class="v3Espacio">
        <div class="v3Vista">
          <div class="v3Barra">
            <select id="v3Vista" aria-label="Orientación del modelo">
              <option value="libre" disabled>Vista libre</option>
              <option value="izq">Izquierda</option><option value="der">Derecha</option>
              <option value="anterior">Anterior</option><option value="posterior">Posterior</option>
              <option value="superior">Superior</option><option value="inferior">Inferior</option>
            </select>
            <button id="v3Foco">Centrar lesión</button>
            <button id="v3Reset">Restablecer</button>
            <div class="v3Zoom">
              <button id="v3Menos" aria-label="Alejar">−</button>
              <output id="v3Escala"></output><button id="v3Mas" aria-label="Acercar">+</button>
            </div>
          </div>
          <div class="v3Fondo">
            <canvas id="v3Canvas" tabindex="0" aria-label="Modelo cerebral. Arrastra o usa las flechas para girar. Mantén Mayús y arrastra para desplazar."></canvas>
            <div id="v3Hover"></div>
            <div id="v3Referencia"></div>
          </div>
          <div class="v3Controles">
            <label>Opacidad T1<input type="range" id="v3Opacidad" min="0" max="100" value="42"><output id="v3Valor"></output></label>
            <label title="Retira la parte de la anatomía más cercana a la cámara, sin cortar los mapas ni las fibras.">Recorte frontal<input type="range" id="v3Corte" min="0" max="100" value="0"><output id="v3Prof"></output></label>
          </div>
          <div class="v3Pie">Arrastra para girar · Mayús y arrastre para desplazar · Rueda para acercar</div>
        </div>
        <aside class="v3Panel">
          <div class="v3Grupo"><h3>Capas del estudio</h3><button id="v3Solo">Sólo T1</button></div>
          <div id="v3Capas"></div>
          <div id="v3Notas"></div>
        </aside>
      </div>`;
    const cuenta={};
    const inicial=(demo && escena.capas.find(c=>c.tipo==="fmri" && c.nombre==="Dedos"))
      || escena.capas.find(c=>c.tipo==="fmri") || escena.capas.find(c=>c.tipo==="reposo");
    const activaAlAbrir=c=>["fmri","reposo"].includes(c.tipo)?c.id===inicial.id:!["parcela","subregion"].includes(c.tipo);
    const capas=escena.capas.map((c,i)=>{
      if (!Object.hasOwn(tipos,c.tipo) || (previa && !["cerebro","parcela","lesion","subregion"].includes(c.tipo)))
        throw Error("Capa ajena a este estudio");
      const paleta=tipos[c.tipo][1];
      cuenta[c.tipo]=(cuenta[c.tipo]||0)+1;
      const color=paleta[((c.tipo==="subregion"?c.codigo:cuenta[c.tipo])-1)%paleta.length];
      const rgb=color.match(/\w\w/g).map(x=>parseInt(x,16));
      return {...c,color,rgb,indice:i+1,activa:activaAlAbrir(c)};
    });
    let motor;
    document.body.append(dlg);
    $("v3Titulo").textContent=simulada?"Cerebro 3D · Lesión simulada":previa?"Cerebro 3D de la RM previa":"Reconstrucción 3D del estudio";
    $("v3Fase").textContent=demo?"DEMOSTRACIÓN · DATOS PÚBLICOS":previa?"PLANEACIÓN ANTES DEL BOLD":"POSTPROCESO";
    $("v3Referencia").textContent=demo?"ds000114 · Lesión simulada":simulada?"Lesión simulada":previa?"T1 y FLAIR · Borrador para revisión":"Espacio T1 · RAS en mm";
    const panel=$("v3Capas"), notas=$("v3Notas");
    const opciones=[];
    function sincronizar() {
      opciones.forEach(({casilla,c})=>{casilla.checked=c.activa;});
      motor.actualizar();
    }
    for (const [tipo,[titulo]] of Object.entries(tipos)) {
      const grupo=capas.filter(c=>c.tipo===tipo);
      if (!grupo.length) continue;
      if (tipo!=="cerebro" && tipo!=="lesion") panel.append(nodo("h4",titulo));
      for (const c of grupo) {
        const etiqueta=nodo("label",null,"v3Opcion");
        const casilla=nodo("input");casilla.type="checkbox";casilla.checked=c.activa;
        casilla.dataset.capa=c.id;casilla.dataset.tipo=c.tipo;casilla.style.accentColor=c.color;
        const marca=nodo("i");marca.style.backgroundColor=c.color;
        const rotulo=nodo("span",c.nombre);
        if (tipo==="fmri") rotulo.append(nodo("small","t > "+c.umbral+" · umbral del reporte"));
        if (tipo==="tracto") rotulo.append(nodo("small",c.fibras_mostradas+" de "+c.fibras_originales+" fibras del TCK"));
        if (tipo==="lesion" && !c.simulada && !previa) rotulo.append(nodo("small",c.metodo==="previa_registrada_revisada"?"Registro aceptado por el operador":c.borrador?"Borrador automático":"Máscara aportada"));
        if (tipo==="subregion") rotulo.append(nodo("small",c.volumen_ml.toFixed(2)+" mL · volumen por etiqueta"));
        if (tipo==="parcela" && Number.isFinite(c.solapamiento_ml)) {
          rotulo.append(nodo("small",c.solapamiento_ml.toFixed(2)+" mL de intersección con la máscara"));
        }
        etiqueta.append(casilla,marca,rotulo);
        etiqueta.title=c.fuente;
        casilla.onchange=()=>{
          c.activa=casilla.checked;
          if(c.activa && (tipo==="subregion" || tipo==="lesion")){
            const otro=tipo==="subregion"?"lesion":"subregion";
            for(const opcion of capas)if(opcion.tipo===otro)opcion.activa=false;
            sincronizar();
          }
          if (c.activa && tipo!=="cerebro" && +alfa.value===100) {alfa.value=42;ajustar();}
          motor.actualizar();
        };
        opciones.push({casilla,c});panel.append(etiqueta);
      }
    }
    if (previa) {
      if (escena.capas.some(c=>c.tipo==="subregion" && c.nombre.includes("BAMF")))
        panel.append(nodo("p","Zonas BAMF 1 y 2 sin clasificación de tejido por discrepancia entre etiquetas.","v3Precaucion"));
      if (cuenta.parcela) panel.append(nodo("p","Las parcelas son referencias del atlas Harvard-Oxford registrado al T1. No muestran actividad funcional."));
      propuesta(notas,window.resumenPrebold(),dlg);
    } else {
      if (!lesion) notas.append(nodo("p","Sin máscara de lesión en este reporte."));
      if (!cuenta.tracto) notas.append(nodo("p","Sin tractos utilizables en este reporte."));
      if (!cuenta.fmri) notas.append(nodo("p","Sin mapas de fMRI de tareas disponibles."));
    }
    notas.append(nodo("p","Uso de investigación. Confirma la orientación, el registro y los hallazgos en los cortes originales.","v3Precaucion"));
    for (const aviso of escena.avisos||[]) {
      if (/rechaz|exclu|omitid|incompatibl|no se genera|no coincide/i.test(aviso)) notas.append(nodo("p",aviso,"v3Precaucion"));
    }
    fuentes(notas,capas,escena.avisos);
    dlg.addEventListener("close",()=>{motor?.cerrar();dlg.remove();},{once:true});
    $("v3Salir").onclick=()=>dlg.close();
    dlg.showModal();
    try {
      motor=window.MotorEstudio3D.crear($("v3Canvas"),capas,(vista,zoom)=>{
        $("v3Vista").value=vista;
        $("v3Escala").textContent=Math.round(100*zoom)+" %";
      },nombre=>{$("v3Hover").textContent=nombre;});
    } catch (error) {dlg.close();throw error;}
    const alfa=$("v3Opacidad"), corte=$("v3Corte");
    function ajustar() {
      $("v3Valor").textContent=alfa.value+" %";$("v3Prof").textContent=corte.value+" %";
      motor.atenuar(+alfa.value/100);motor.recortar(+corte.value/100);
    }
    alfa.oninput=corte.oninput=ajustar;
    $("v3Foco").hidden=!lesion;
    $("v3Foco").onclick=()=>{
      if(!capas.some(c=>c.tipo==="subregion" && c.activa)) capas.find(c=>c.tipo==="lesion").activa=true;
      sincronizar();
      alfa.value=Math.min(35,+alfa.value);ajustar();motor.centrar();
    };
    $("v3Solo").onclick=()=>{
      capas.forEach(c=>c.activa=c.tipo==="cerebro");
      alfa.value=100;corte.value=0;ajustar();sincronizar();
    };
    $("v3Vista").onchange=()=>motor.orientar($("v3Vista").value);
    $("v3Reset").onclick=()=>{
      capas.forEach(c=>c.activa=activaAlAbrir(c));
      alfa.value=42;corte.value=0;ajustar();sincronizar();motor.restablecer();
    };
    $("v3Mas").onclick=()=>motor.acercar(1.2);
    $("v3Menos").onclick=()=>motor.acercar(1/1.2);
    ajustar();
  }

  function aviso(boton,texto) {
    let nota=$(boton.id+"Aviso");
    if (!nota) {
      nota=nodo("div",null,"v3Aviso");nota.id=boton.id+"Aviso";
      nota.setAttribute("role","status");boton.after(nota);
    }
    nota.textContent=texto;nota.hidden=!texto;
  }
  $("bDemo3D").onclick=async function() {
    this.disabled=true;aviso(this,"");
    try {
      const modelo=await parent.proyeccion.demo3d();
      if (modelo?.demo!==true) throw Error();
      if (!window.frameElement.hidden) abrir(modelo);
    } catch { aviso(this,"No se pudo abrir el ejemplo 3D en esta instalación."); }
    finally { this.disabled=false; }
  };
  window.mostrarEscenaPrevia=(escena,datos)=>{
    const host=$("tgEscena");
    if (!host) return;
    if ($("v3Dialogo")?.dataset.previa) $("v3Dialogo").close();
    host.replaceChildren();
    if (!datos) return;
    if (!escena?.capas?.some(c=>c.tipo==="lesion")) {
      host.append(nodo("p","Sin modelo 3D de la lesión. Revisa el borrador en los cortes."));
      return;
    }
    const b=nodo("button","Ver cerebro y lesión en 3D","b prim");
    b.id="tgAbrir3D";
    b.onclick=()=>{
      try { abrir(escena,true); }
      catch { aviso(b,"No se pudo abrir el modelo. Puedes revisar los cortes."); }
    };
    host.append(b);
  };
  window.habilitarEstudio3D=async id=>{
    const b=$("bEstudio3D");
    b.hidden=true;aviso(b,"");
    const vigente=()=>id===caso && !ocupado && !$("fin").hidden;
    if (!(await parent.estadoSpark)?.personal || !vigente()) return;
    b.disabled=false;b.hidden=false;b.textContent="Ver estudio en 3D";
    b.onclick=async()=>{
      b.disabled=true;b.textContent="Preparando modelo…";aviso(b,"");
      try {
        const modelo=await (await api("/api/casos/"+id+"/escena")).json();
        if (vigente() && !window.frameElement.hidden) abrir(modelo);
      } catch { if (vigente()) aviso(b,"Sin modelo 3D disponible. Comprueba el reporte y la conexión con la Spark."); }
      finally {
        if (vigente()) { b.disabled=false;b.textContent="Ver estudio en 3D"; }
      }
    };
  };
})();

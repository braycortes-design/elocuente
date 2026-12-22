// Revisión local en la rejilla RAS isotrópica de 2 mm preparada por la Spark.
(() => {
  "use strict";
  const decodificar = s => Uint8Array.fromBase64 ? Uint8Array.fromBase64(s) :
    Uint8Array.from(atob(s), c=>c.charCodeAt(0));
  const nombres = {t1:"T1",flair:"FLAIR",t2:"T2",t1c:"T1 con contraste",previa:"T1 previo",damero:"Comparar T1"};
  const planos = [[0,1,2,"I","D","A","P"], [0,2,1,"I","D","S","Inf"], [1,2,0,"P","A","S","Inf"]];
  const $ = id => document.getElementById(id);
  function abrir(datos, aplicar, registro=false) {
    if ($("edDialogo")) return;
    const {dim, paso}=datos;
    const n = dim[0]*dim[1]*dim[2], pasoEje=[1,dim[0],dim[0]*dim[1]];
    if (paso!==2 || dim.length!==3 || !dim.every(v=>Number.isInteger(v)&&v>=16&&v<=252)||n>16000000) throw Error();
    const series=Object.fromEntries(Object.entries(datos.series).map(([k,v])=>[k,decodificar(v)]));
    const colores=[[255,58,20],[96,207,235],[238,174,102],[252,84,129],[180,157,248]];
    const etiquetas=datos.etiquetas?decodificar(datos.etiquetas):null;
    const inicial=decodificar(datos.mascara), m=inicial.slice(), cerebro=decodificar(datos.cerebro);
    if (!series.t1 || !(registro?series.previa:series.flair) ||
        [...Object.values(series),inicial,cerebro].some(a=>a.length!==n)) throw Error();
    const dlg=document.createElement("dialog");
    dlg.id="edDialogo";dlg.setAttribute("aria-labelledby","edTitulo");
    dlg.innerHTML=`
      <div class="edBarra"><div><span>REVISIÓN ANATÓMICA</span>
        <h2 id="edTitulo">${registro?"Comparar la RM previa con el T1 actual":"Revisar y corregir la máscara"}</h2></div>
        <button id="edCerrar">Cerrar ×</button></div>
      <div class="edTrabajo">
        <div class="edImagen"><div class="edFondo">
          <canvas id="edLienzo" tabindex="0" aria-label="Cortes de resonancia. Rueda para desplazarse y arrastre para dibujar."></canvas>
          <b id="edIzq"></b><b id="edDer"></b><b id="edArriba"></b><b id="edAbajo"></b>
        </div><div class="edPie"><button id="edMenos" aria-label="Corte anterior">−</button>
          <input type="range" id="edCorte" min="0" aria-label="Corte">
          <button id="edMas" aria-label="Corte siguiente">+</button><output id="edPos"></output></div>
        </div>
        <aside><label>Serie<select id="edSerie"></select></label>
          <label>Plano<select id="edPlano"><option>Axial</option><option>Coronal</option><option>Sagital</option></select></label>
          <button id="edCentro">Ir al centro de la máscara</button>
          <label>Opacidad de la máscara<input type="range" min="0" max="100" id="edOpacidad" value="48"></label>
          <div id="edCapas" hidden><label><input type="checkbox" id="edClase" checked> Ver subregiones originales</label>
            <div id="edLeyenda"></div></div>
          <section id="edHerramientas">
            <h3>Corrección por corte</h3><div class="edPar">
              <button id="edPintar" aria-pressed="true">Pincel</button><button id="edBorrar" aria-pressed="false">Borrador</button>
            </div>
            <label>Radio <output id="edMm"></output><input type="range" id="edRadio" min="1" max="10" value="2"></label>
            <div class="edPar"><button id="edDeshacer">Deshacer</button><button id="edRehacer">Rehacer</button></div>
          </section>
          <p id="edVol"></p><p>Volumen por recuento de vóxeles de 2 × 2 × 2 mm. Usa la rueda o las flechas para recorrer los cortes.</p>
          <p id="edNota"></p><label id="edVerificar"><input type="checkbox" id="edConfirmar"> Verifiqué la identidad, el registro y la máscara en el T1 actual.</label>
          <button id="edAplicar">${registro?"Usar máscara en este análisis":"Recalcular en Spark"}</button>
        </aside>
      </div>`;
    document.body.append(dlg);
    if (etiquetas) {
      $("edCapas").hidden=false;
      for(const region of datos.regiones){
        const item=document.createElement("div");
        item.style.color="rgb("+colores[region.codigo].join(",")+")";
        item.textContent=region.nombre+" · "+region.volumen_ml.toFixed(2)+" mL";$("edLeyenda").append(item);
      }
      $("edClase").onchange=dibujar;
    }
    $("edHerramientas").hidden=registro;
    $("edVerificar").hidden=!registro;
    $("edNota").textContent=registro?"Revisa la superposición en los tres planos. Si la anatomía cambió o el registro falla, descarta esta máscara.":
      "Recalcular vuelve a enviar las series elegidas y tu máscara global. Se renuevan las regiones, el registro y el modelo 3D. Las etiquetas internas anteriores se retiran.";
    const sl=$("edSerie"), cv=$("edLienzo"), ctx=cv.getContext("2d");
    for (const key of Object.keys(nombres)) if (series[key] || (registro&&key==="damero"))
      sl.add(new Option(nombres[key],key));
    sl.value=registro?"damero":"flair";
    let plano=0,z=0,pintar=1,trazo=null,anterior=null,cursor=null;
    let nh=0, cambios=0;
    const historial=[], futuro=[];
    const posicion=dim.map(x=>Math.floor(x/2));
    function centrar() {
      const sum=[0,0,0];nh=0;
      for(let i=0;i<n;i++) if(m[i]){
        nh++;
        for(let e=0;e<3;e++)sum[e]+=Math.floor(i/pasoEje[e])%dim[e];
      }
      if(nh)for(let e=0;e<3;e++)posicion[e]=Math.round(sum[e]/nh);
      orientar();
    }
    function orientar() {
      plano=$("edPlano").selectedIndex;
      const [a,b,c,i,d,s,f]=planos[plano];
      cv.width=dim[a];cv.height=dim[b];
      $("edIzq").textContent=i;$("edDer").textContent=d;$("edArriba").textContent=s;$("edAbajo").textContent=f;
      $("edCorte").max=dim[c]-1;
      ajustarTamano();
      corte(posicion[c]);
    }
    function ajustarTamano(){
      const r=cv.parentElement.getBoundingClientRect();
      const escala=Math.min((r.width-66)/cv.width,(r.height-60)/cv.height);
      cv.style.width=Math.max(1,cv.width*escala)+"px";cv.style.height=Math.max(1,cv.height*escala)+"px";
    }
    function corte(k){if(trazo)return;
      const c=planos[plano][2];
      z=posicion[c]=Math.max(0,Math.min(dim[c]-1,k));
      $("edCorte").value=z;$("edPos").textContent=(z+1)+" / "+dim[c];dibujar();
    }
    function dibujar() {
      const [a,b,c]=planos[plano], w=cv.width,h=cv.height;
      const imagen=ctx.createImageData(w,h), px=imagen.data, s=sl.value;
      const alpha=+$("edOpacidad").value/100;
      $("edClase").disabled=!!cambios;
      if(cambios)$("edClase").checked=false;
      const clases=etiquetas&&$("edClase").checked;
      $("edLeyenda").hidden=!clases;
      for(let y=0,j=0;y<h;y++)for(let x=0;x<w;x++,j+=4){
        const i=x*pasoEje[a]+(h-1-y)*pasoEje[b]+z*pasoEje[c];
        const v=s==="damero"?series[((x>>3)+(y>>3))%2?"previa":"t1"][i]:series[s][i];
        const f=(clases?etiquetas[i]:m[i])?alpha:0;
        const color=colores[clases?etiquetas[i]:0];
        for(let canal=0;canal<3;canal++)px[j+canal]=v*(1-f)+color[canal]*f;
        px[j+3]=255;
      }
      ctx.putImageData(imagen,0,0);
      if(cursor && !registro){
        ctx.strokeStyle=pintar?"#72ffda":"#ffda7a";ctx.lineWidth=.42;
        ctx.beginPath();ctx.arc(cursor[0]+.5,cursor[1]+.5,+$("edRadio").value,0,Math.PI*2);ctx.stroke();
      }
      $("edVol").textContent=(nh*.008).toFixed(3)+" mL · "+nh+" vóxeles";
      $("edMm").textContent=(+$("edRadio").value*paso)+" mm";
      $("edDeshacer").disabled=!historial.length;
      $("edRehacer").disabled=!futuro.length;
      $("edAplicar").disabled=!!trazo || !nh || (registro?!$("edConfirmar").checked:!cambios);
      $("edCentro").disabled=!nh;
    }
    function modificar(i,v) {
      if(m[i]===v)return;
      cambios+=v===inicial[i]?-1:1;nh+=v?1:-1;m[i]=v;
    }
    function punto(e){
      const r=cv.getBoundingClientRect();
      return [Math.floor((e.clientX-r.left)*cv.width/r.width),Math.floor((e.clientY-r.top)*cv.height/r.height)];
    }
    function pintarHasta(e){
      cursor=punto(e);
      if(!trazo||registro||trazo.id!==e.pointerId){dibujar();return;}
      const [a,b,c]=planos[plano], r=+$("edRadio").value, [x,y]=cursor;
      const [u,v]=anterior||cursor, pasos=Math.max(1,Math.abs(x-u),Math.abs(y-v));
      for(let p=1;p<=pasos;p++){
        const xx=Math.round(u+(x-u)*p/pasos),yy=Math.round(v+(y-v)*p/pasos);
        for(let j=Math.max(0,yy-r);j<=Math.min(cv.height-1,yy+r);j++){
          for(let k=Math.max(0,xx-r);k<=Math.min(cv.width-1,xx+r);k++){
            if((k-xx)**2+(j-yy)**2>r*r)continue;
            const i=k*pasoEje[a]+(cv.height-1-j)*pasoEje[b]+z*pasoEje[c];
            if(cerebro[i]&&m[i]!==pintar){trazo.indices.push(i);modificar(i,pintar);}
          }
        }
      }
      anterior=cursor;dibujar();
    }
    cv.onpointerdown=e=>{
      if(registro||!e.isPrimary||e.button!==0)return;
      cv.setPointerCapture(e.pointerId);trazo={id:e.pointerId,indices:[],plano,z,pintar};anterior=null;pintarHasta(e);
    };
    cv.onpointermove=pintarHasta;
    cv.onpointerleave=()=>{cursor=null;dibujar();};
    cv.onpointerup=cv.onpointercancel=cv.onlostpointercapture=e=>{
      if(trazo?.id!==e.pointerId)return;
      if(trazo.indices.length){historial.push(trazo);if(historial.length>100)historial.shift();futuro.length=0;}
      trazo=null;anterior=null;dibujar();
    };
    function revertir(desde,hacia,invertir){
      if(trazo||!desde.length)return;
      const t=desde.pop();hacia.push(t);
      for(const i of t.indices)modificar(i,invertir?1-t.pintar:t.pintar);
      $("edPlano").selectedIndex=t.plano;posicion[planos[t.plano][2]]=t.z;orientar();
    }
    $("edDeshacer").onclick=()=>revertir(historial,futuro,true);
    $("edRehacer").onclick=()=>revertir(futuro,historial,false);
    for(const id of ["edPintar","edBorrar"])$(id).onclick=()=>{
      pintar=+(id==="edPintar");
      for(const key of ["edPintar","edBorrar"])$(key).setAttribute("aria-pressed",String(id===key));
    };
    $("edPlano").onchange=orientar;
    $("edCentro").onclick=centrar;
    $("edCorte").oninput=e=>corte(+e.target.value);
    $("edMas").onclick=()=>corte(z+1);$("edMenos").onclick=()=>corte(z-1);
    $("edRadio").oninput=$("edOpacidad").oninput=sl.onchange=$("edConfirmar").onchange=dibujar;
    cv.onwheel=e=>{e.preventDefault();corte(z+Math.sign(e.deltaY));};
    cv.onkeydown=e=>{
      if(["ArrowRight","ArrowUp","ArrowDown","ArrowLeft"].includes(e.key)){
        e.preventDefault();corte(z+(["ArrowRight","ArrowUp"].includes(e.key)?1:-1));
      }
    };
    const salir=()=>{if(!cambios||confirm("¿Descartar las correcciones de esta revisión?"))dlg.close();};
    $("edCerrar").onclick=salir;dlg.oncancel=e=>{e.preventDefault();salir();};
    const tamano=new ResizeObserver(ajustarTamano);
    dlg.onclose=()=>{tamano.disconnect();dlg.remove();};
    $("edAplicar").onclick=()=>{if(!$("edAplicar").disabled){dlg.close();aplicar(m);}};
    dlg.showModal();centrar();tamano.observe(cv.parentElement);cv.focus();
  }
  window.revisarMascara=abrir;
  // Un archivo de sesión sólo contiene el T1 de visualización sin cráneo y la máscara binaria.
  window.descargarPrevia = async datos=>{
    const {dim,paso,origen,series,mascara}=datos;
    return parent.proyeccion.guardarPrevia(JSON.stringify({version:"elocuente-rm-1",dim,paso,origen,t1:series.t1,mascara}));
  };
  if (!$("sLesion"))return;
  const div=document.createElement("div");
  div.id="registroRM";
  div.innerHTML=`<h3>Máscara de una RM previa</h3>
    <p class="nota">Elige el T1 de hoy y abre el archivo .eloc guardado al planear. Revisa el registro antes de incorporar la máscara.</p>
    <input id="regArchivo" type="file" accept=".eloc" aria-label="Archivo de la RM previa">
    <label><input type="checkbox" id="regMismo"> He comprobado que ambos estudios son del mismo paciente.</label>
    <button class="b" id="regIniciar">Enviar y comparar los T1</button>
    <button class="b" id="regDescartar" hidden>Quitar máscara previa</button>
    <p role="status" id="regEstado" class="nota"></p>`;
  $("sLesion").after(div);
  let revision=0, incorporada=null, enRegistro=false;
  const mensaje=s=>{$("regEstado").textContent=s;};
  const adjuntar=lista=>{
    elegidos.lesion=lista;
    mostrar(document.querySelector('[data-rol="lesion"]'),"lesion");
    revisar();
  };
  const limpiar=(cambio)=>{
    revision++;
    if(incorporada && elegidos.lesion?.[0]===incorporada)adjuntar([]);
    incorporada=null;enRegistro=false;$("regIniciar").disabled=false;
    $("regDescartar").hidden=true;$("regMismo").checked=false;mensaje("");
    $("edDialogo")?.close();
    if(cambio==="t1"||cambio==="lesion")$("regArchivo").value="";
  };
  $("regDescartar").onclick=()=>limpiar("lesion");
  div.querySelector("#regArchivo").onchange=()=>limpiar("previa");
  document.addEventListener("change",e=>{
    const rol=e.target.closest(".elegir")?.dataset.rol;
    if(rol==="t1"||rol==="lesion")limpiar(rol);
  });
  window.mascaraRegistrada=()=>!!incorporada && elegidos.lesion?.[0]===incorporada;
  $("regIniciar").onclick=async()=>{
    if(ocupado||enRegistro)return;
    const previo=$("regArchivo").files[0], t1=elegidos.t1;
    if(!t1?.length||!previo||!$("regMismo").checked)return mensaje("Selecciona ambos estudios y comprueba la identidad.");
    if(previo.size>46000000||!previo.name.toLowerCase().endsWith(".eloc"))return mensaje("Este archivo de planeación no es válido.");
    if(elegidos.lesion?.length)return mensaje("Hay una máscara seleccionada. Retírala antes de comparar.");
    const token=++revision;
    const vigente=()=>token===revision && !ocupado && elegidos.t1===t1 && $("regMismo").checked;
    const peticion=async(ruta,method="GET",body)=>{
      if(!vigente()||!(await parent.estadoSpark)?.personal)throw Error();
      return await (await api(ruta,{method,body})).json();
    };
    enRegistro=true;$("regIniciar").disabled=true;
    try {
      mensaje("Enviando el T1 actual y la revisión guardada a tu Spark…");
      const nuevo=await peticion("/api/topografias","POST");
      const base="/api/topografias/"+nuevo.id;
      const config={metodo:"registrada",extraccion:"auto"};
      await peticion(base+"/archivos/opciones/1.json","PUT",new Blob([JSON.stringify(config)]));
      await peticion(base+"/archivos/anterior/1.eloc","PUT",previo);
      let i=0;
      for(const archivo of t1){
        if(archivo.name.startsWith(".")||archivo.name==="DICOMDIR"||archivo.name.endsWith(".json"))continue;
        const ext=archivo.name.toLowerCase().match(/\.nii(?:\.gz)?$/)?.[0]||".dcm";
        await peticion(base+"/archivos/t1/"+(++i)+ext,"PUT",archivo);
      }
      await peticion(base+"/analizar","POST");
      mensaje("Registrando ambos T1. Espera para verificar el resultado antes de analizar.");
      while(vigente()){
        await new Promise(res=>setTimeout(res,1800));
        const r=await peticion(base+"/estado");
        if(!vigente())break;
        if(["procesando","en_cola"].includes(r.estado))continue;
        if(r.estado!=="registro_revision")return mensaje(r.mensaje||"Registro no disponible.");
        mensaje("Resultado pendiente de aceptación. Si no coincide, elige una máscara de la sesión actual.");
        abrir(r.editor,()=>{
          if(!vigente()||elegidos.lesion?.length)return;
          incorporada=new File([decodificar(r.mascara_nii)],"mascara_revisada.nii",{type:"application/octet-stream"});
          adjuntar([incorporada]);$("regDescartar").hidden=false;
          mensaje("Máscara previa registrada y revisada. Se usará en el T1 actual al pulsar Analizar.");
        },true);
        $("edNota").textContent+=" "+r.controles.map(c=>c.nombre.replaceAll("_"," ")+" "+c.valor).join(" · ");
        return;
      }
    }catch{if(token===revision)mensaje("No se pudo registrar la RM. Comprueba el archivo, el T1 y la conexión personal.");}
    finally{if(token===revision){enRegistro=false;$("regIniciar").disabled=false;}}
  };
})();

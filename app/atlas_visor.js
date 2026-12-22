// Visor ortográfico de una superficie RAS. Funciona sin red ni aceleración gráfica.
// La imagen y la selección usan los mismos triángulos y el mismo búfer de profundidad.
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const pi = Math.PI;
  function decodificar(texto, tipo) {
    const raw = atob(texto);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    return new tipo(bytes.buffer);
  }

  function superficie(datos, inflada) {
    const xyz = decodificar(inflada ? datos.inflada : datos.pial, Int16Array);
    const caras = decodificar(datos.caras, Uint16Array);
    const etiquetas = decodificar(datos.etiquetas, Uint8Array);
    const surcos = decodificar(datos.surcos, Int8Array);
    const n = etiquetas.length;
    if (!n || xyz.length !== n * 3 || surcos.length !== n || !caras.length || caras.length % 3)
      throw new Error("Superficie incompleta");
    const normales = new Float32Array(n * 3);
    for (let f = 0; f < caras.length; f += 3) {
      const a = 3 * caras[f], b = 3 * caras[f+1], c = 3 * caras[f+2];
      const ux = xyz[b]-xyz[a], uy = xyz[b+1]-xyz[a+1], uz = xyz[b+2]-xyz[a+2];
      const vx = xyz[c]-xyz[a], vy = xyz[c+1]-xyz[a+1], vz = xyz[c+2]-xyz[a+2];
      const x = uy*vz-uz*vy, y = uz*vx-ux*vz, z = ux*vy-uy*vx;
      for (let k = 0; k < 3; k++) {
        const j = 3 * caras[f+k];
        normales[j] += x;
        normales[j+1] += y;
        normales[j+2] += z;
      }
    }
    for (let j = 0; j < normales.length; j += 3) {
      const m = Math.hypot(normales[j], normales[j+1], normales[j+2]) || 1;
      normales[j] /= m; normales[j+1] /= m; normales[j+2] /= m;
    }
    const vector = () => new Float32Array(n);
    return { xyz, caras, etiquetas, surcos, normales, x:vector(), y:vector(), z:vector(), luz:vector() };
  }

  // Ejes de la cámara en surface RAS. En lateral izquierda, anterior queda a la izquierda.
  function camara(giro, elevacion) {
    const s = Math.sin(giro), c = Math.cos(giro), t = Math.sin(elevacion), u = Math.cos(elevacion);
    return [[s, -c, 0], [c*t, s*t, u], [-c*u, -s*u, t]];
  }
  function proyectar(m, ejes, ancho, alto, zoom, inflada) {
    const { xyz, normales, surcos, x, y, z, luz } = m;
    const [d, arriba, ojo] = ejes;
    let izq = Infinity, der = -Infinity, sup = Infinity, inf = -Infinity;
    for (let i = 0, j = 0; i < x.length; i++, j += 3) {
      const a = xyz[j], b = xyz[j+1], c = xyz[j+2];
      x[i] = a*d[0] + b*d[1];
      y[i] = -(a*arriba[0] + b*arriba[1] + c*arriba[2]);
      z[i] = a*ojo[0] + b*ojo[1] + c*ojo[2];
      izq = Math.min(izq, x[i]); der = Math.max(der, x[i]);
      sup = Math.min(sup, y[i]); inf = Math.max(inf, y[i]);
      const nx = normales[j], ny = normales[j+1], nz = normales[j+2];
      const r = nx*d[0]+ny*d[1], h = nx*arriba[0]+ny*arriba[1]+nz*arriba[2];
      const v = Math.max(0, nx*ojo[0]+ny*ojo[1]+nz*ojo[2]);
      const clave = Math.max(0, -.39*r + .55*h + .74*v);
      const borde = (1-v)*(1-v);
      const fondo = Math.max(0, .68*r + .55*h - .44*v);
      const surco = Math.max(-1, Math.min(1, surcos[i]/28));
      const oclusion = inflada ? .72 - .28*surco : .90 - .125*surco;
      luz[i] = (49 + 124*clave + 44*v + 32*fondo + 30*borde + 18*clave**12) * oclusion;
    }
    const escala = zoom * Math.min(.91*ancho/(der-izq), .875*alto/(inf-sup));
    for (let i = 0; i < x.length; i++) {
      x[i] = (x[i] - (der+izq)/2)*escala + ancho/2;
      y[i] = (y[i] - (inf+sup)/2)*escala + alto/2;
    }
  }

  function trama(ctx, ancho, alto) {
    const n = ancho * alto;
    return { ancho, alto, pixels:ctx.createImageData(ancho, alto),
      profundidad:new Float32Array(n), indices:new Int32Array(n), gris:new Uint8ClampedArray(n) };
  }
  // Interpolación baricéntrica de la luz y la profundidad. Las etiquetas son discretas.
  function rasterizar({x,y,z,caras,luz,etiquetas}, {ancho,alto,profundidad,indices,gris}) {
    profundidad.fill(-Infinity);
    indices.fill(-1);
    for (let f = 0; f < caras.length; f += 3) {
      const a = caras[f], b = caras[f+1], c = caras[f+2];
      const ax = x[a], ay = y[a], bx = x[b], by = y[b], cx = x[c], cy = y[c];
      const abx = bx-ax, aby = by-ay, acx = cx-ax, acy = cy-ay;
      const area = abx*acy - aby*acx;
      if (area >= 0) continue;
      const xmin = Math.max(0, Math.ceil(Math.min(ax,bx,cx)));
      const xmax = Math.min(ancho-1, Math.floor(Math.max(ax,bx,cx)));
      const ymin = Math.max(0, Math.ceil(Math.min(ay,by,cy)));
      const ymax = Math.min(alto-1, Math.floor(Math.max(ay,by,cy)));
      const du = acy/area, dv = -aby/area;
      const ab = etiquetas[a] === etiquetas[b], ac = etiquetas[a] === etiquetas[c], bc = etiquetas[b] === etiquetas[c];
      for (let j = ymin; j <= ymax; j++) {
        let u = ((xmin-ax)*acy - (j-ay)*acx)/area;
        let v = ((j-ay)*abx - (xmin-ax)*aby)/area;
        for (let i = xmin, k = j*ancho+xmin; i <= xmax; i++, k++, u+=du, v+=dv) {
          const w = 1-u-v;
          if (u < 0 || v < 0 || w < 0) continue;
          const p = w*z[a] + u*z[b] + v*z[c];
          if (p <= profundidad[k]) continue;
          profundidad[k] = p;
          gris[k] = w*luz[a] + u*luz[b] + v*luz[c];
          // Si dos vértices comparten parcela, combinar sus pesos hasta la frontera entre etiquetas.
          if (ab && !ac) indices[k] = v >= .5 ? c : w >= u ? a : b;
          else if (ac && !ab) indices[k] = u >= .5 ? b : w >= v ? a : c;
          else if (bc && !ab) indices[k] = w >= .5 ? a : u >= v ? b : c;
          else indices[k] = w >= u && w >= v ? a : u >= v ? b : c;
        }
      }
    }
  }
  function colorear({indices, gris, pixels}, etiquetas, marcada, marcadas, hover) {
    const rgba = pixels.data;
    for (let i = 0, j = 0; i < indices.length; i++, j+=4) {
      const id = indices[i];
      if (id < 0) { rgba[j+3] = 0; continue; }
      const l = gris[i], etiqueta = etiquetas[id];
      if (etiqueta === marcada) {
        rgba[j] = 75 + l*1.06; rgba[j+1] = 18 + l*.67; rgba[j+2] = 7 + l*.26;
      } else if (marcadas.has(etiqueta)) {
        rgba[j] = 42 + l*.94; rgba[j+1] = 31 + l*.77; rgba[j+2] = 10 + l*.42;
      } else if (etiqueta === hover) {
        rgba[j] = 7 + l*.32; rgba[j+1] = 51 + l*.94; rgba[j+2] = 59 + l*.93;
      } else {
        rgba[j] = 1.05*l-14; rgba[j+1] = 1.01*l; rgba[j+2] = .98*l+10;
      }
      rgba[j+3] = 255;
    }
  }
  // Brújula anatómica. Sólo rotula los ejes con proyección suficiente en pantalla.
  function brujula(ctx, [d, arriba], escala) {
    ctx.save();
    ctx.scale(escala, escala);
    ctx.translate(42, 43);
    ctx.font = "bold 11px system-ui";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (let i = 0; i < 3; i++) {
      const x = d[i], y = -arriba[i];
      if (Math.hypot(x,y) < .55) continue;
      ctx.strokeStyle = "#57747c";
      ctx.beginPath(); ctx.moveTo(-x*15,-y*15); ctx.lineTo(x*15,y*15); ctx.stroke();
      ctx.fillStyle = "#a9c6ca";
      ctx.fillText(["D","A","S"][i], x*24, y*24);
      ctx.fillText(["I","P","Inf"][i], -x*24, -y*24);
    }
    ctx.restore();
  }

  window.crearVisorAtlas = function(datos, alPasar, alMarcar) {
    const cv = $("atlasLienzo"), ctx = cv.getContext("2d"), pin = $("atlasMarca");
    const vista = $("atlasVista"), inflar = $("atlasInflar");
    const cache = new Map();
    let m, frame, lado, giro, elevacion, ejes, zoom = 1, inflada = false;
    let arrastre, turno = 0, hover = -1, vertice = -1;
    let puntos = [], activo = null, marcas = [];
    function modelo(hemisferio, expandida = inflada) {
      const id = hemisferio + expandida;
      if (!cache.has(id)) cache.set(id, superficie(datos[hemisferio], expandida));
      return cache.get(id);
    }
    function abrir() {
      m = modelo(lado);
      vertice = puntos.find(p => p.id === activo && p.lado === lado)?.vertice ?? -1;
    }
    function color() {
      if (!frame || !m) return;
      const marcadas = new Set(puntos.filter(p => p.lado === lado).map(p => m.etiquetas[p.vertice]));
      colorear(frame, m.etiquetas, m.etiquetas[vertice], marcadas, hover);
      ctx.putImageData(frame.pixels, 0, 0);
      brujula(ctx, ejes, cv.width / (cv.clientWidth || cv.width));
    }
    function dibujar() {
      if (turno) cancelAnimationFrame(turno);
      turno = 0;
      if (!m || !cv.clientWidth || !cv.clientHeight) return;
      const escala = arrastre?.gira ? 1 : Math.min(2, Math.sqrt(2200000/(cv.clientWidth*cv.clientHeight)));
      const w = Math.round(cv.clientWidth*escala), h = Math.round(cv.clientHeight*escala);
      if (!frame || w !== cv.width || h !== cv.height) {
        cv.width = w; cv.height = h; frame = trama(ctx,w,h);
      }
      ejes = camara(giro, elevacion);
      proyectar(m, ejes, w, h, zoom, inflada);
      rasterizar(m, frame);
      color();
      posicionar();
    }
    function posicionar() {
      pin.hidden = true;
      for (const { punto, elemento } of marcas) {
        elemento.hidden = true;
        if (!frame || punto.lado !== lado) continue;
        const posicion = ubicar(punto.vertice);
        if (!posicion) continue;
        elemento.style.left = 100*posicion.x/cv.width + "%";
        elemento.style.top = 100*posicion.y/cv.height + "%";
        elemento.hidden = false;
      }
    }
    function ubicar(vertice) {
      // Situar la marca sobre un píxel del vértice visible, incluso junto al borde de un pliegue.
      // Si queda oculto al girar el hemisferio, ocultar también la marca.
      const cx = Math.round(m.x[vertice]), cy = Math.round(m.y[vertice]);
      let x, y, mejor = Infinity;
      const radio = Math.ceil(cv.height/35);
      for (let j = Math.max(0,cy-radio); j <= Math.min(cv.height-1,cy+radio); j++) {
        for (let i = Math.max(0,cx-radio); i <= Math.min(cv.width-1,cx+radio); i++) {
          if (frame.indices[j*cv.width+i] !== vertice) continue;
          const distancia = (i-cx)**2 + (j-cy)**2;
          if (distancia < mejor) { mejor = distancia; x = i; y = j; }
        }
      }
      return x === undefined ? null : { x, y };
    }
    function marcarPuntos(lista, elegido) {
      puntos = lista.map(p => ({ id:p.id, lado:p.lado, vertice:p.vertice }));
      activo = elegido;
      vertice = puntos.find(p => p.id === activo && p.lado === lado)?.vertice ?? -1;
      for (const { elemento } of marcas) if (elemento !== pin) elemento.remove();
      marcas = puntos.map(punto => {
        const elemento = punto.id === activo ? pin : document.createElement("span");
        elemento.dataset.punto = punto.id;
        if (elemento !== pin) {
          elemento.className = "atlasMarcaSecundaria";
          elemento.setAttribute("aria-hidden", "true");
          cv.parentElement.append(elemento);
        }
        return { punto, elemento };
      });
      posicionar(); color();
    }
    function indice(x,y) {
      if (!frame) return -1;
      const i = Math.floor(x*cv.width), j = Math.floor(y*cv.height);
      if (i < 0 || j < 0 || i >= cv.width || j >= cv.height) return -1;
      return frame.indices[j*cv.width+i];
    }
    function bajoPuntero(e) {
      const r = cv.getBoundingClientRect();
      return indice((e.clientX-r.left)/r.width, (e.clientY-r.top)/r.height);
    }
    function pasar(i) {
      const nueva = m.etiquetas[i] ?? -1;
      if (nueva === hover) return;
      hover = nueva;
      alPasar(hover);
      color();
    }
    function marcar(i) {
      if (i < 0) return;
      pasar(-1);
      alMarcar(i);
    }
    function girar(horizontal, vertical) {
      giro -= horizontal;
      elevacion = Math.min(pi/2, Math.max(-pi/2, elevacion + vertical));
      vista.value = "libre";
      if (!turno) turno = requestAnimationFrame(dibujar);
    }
    function orientar(v) {
      vista.value = v;
      giro = (lado === "izq") === (v === "lateral") ? 0 : pi;
      elevacion = 0;
      if (v === "superior" || v === "inferior") {
        giro = v === "superior" ? pi/2 : -pi/2;
        elevacion = v === "superior" ? pi/2 : -pi/2;
      }
      zoom = 1;
      dibujar();
    }
    function acercar(factor) {
      zoom = Math.max(.7, Math.min(2.8, zoom*factor));
      if (!turno) turno = requestAnimationFrame(dibujar);
    }
    vista.onchange = () => orientar(vista.value);
    inflar.onclick = () => {
      inflada = !inflada;
      inflar.setAttribute("aria-pressed", String(inflada));
      inflar.textContent = inflada ? "Pial" : "Inflar";
      inflar.title = inflada ? "Volver a la superficie pial" : "Desplegar los surcos para explorar la ínsula";
      abrir(); dibujar();
    };
    $("atlasMenos").onclick = () => acercar(1/1.2);
    $("atlasMas").onclick = () => acercar(1.2);
    $("atlasInicio").onclick = () => orientar("lateral");
    cv.addEventListener("wheel", e => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      acercar(Math.exp(-e.deltaY*.01));
    }, {passive:false});
    cv.onkeydown = e => {
      switch (e.key) {
        case "ArrowLeft": girar(-.12,0); break;
        case "ArrowRight": girar(.12,0); break;
        case "ArrowUp": girar(0,-.12); break;
        case "ArrowDown": girar(0,.12); break;
        case "Enter": marcar(indice(.5,.5)); break;
        case "+": case "=": acercar(1.2); break;
        case "-": acercar(1/1.2); break;
        case "Home": orientar("lateral"); break;
        default: return;
      }
      e.preventDefault();
    };
    cv.onpointerdown = e => {
      if (!e.isPrimary || e.button !== 0) return;
      cv.setPointerCapture(e.pointerId);
      arrastre = {id:e.pointerId,x:e.clientX,y:e.clientY,gira:false};
    };
    cv.onpointermove = e => {
      if (!arrastre) { pasar(bajoPuntero(e)); return; }
      if (e.pointerId !== arrastre.id) return;
      const dx = e.clientX-arrastre.x, dy = e.clientY-arrastre.y;
      if (!arrastre.gira && Math.hypot(dx,dy) < 4) return;
      arrastre.gira = true;
      cv.style.cursor = "grabbing";
      pasar(-1);
      arrastre.x = e.clientX; arrastre.y = e.clientY;
      girar(dx*.008,dy*.008);
    };
    cv.onpointerleave = () => pasar(-1);
    cv.onpointerup = cv.onlostpointercapture = e => {
      if (arrastre?.id !== e.pointerId) return;
      const gira = arrastre.gira;
      arrastre = null; cv.style.cursor = "";
      if (gira) dibujar();
      else if (e.type === "pointerup") marcar(bajoPuntero(e));
    };
    new ResizeObserver(dibujar).observe(cv);
    return {
      cambiarLado(nuevo) {
        vertice = hover = -1;
        alPasar(-1);
        lado = nuevo;
        abrir();
        orientar("lateral");
      },
      etiqueta: (i, hemisferio = lado) => modelo(hemisferio).etiquetas[i],
      marcar(i) { marcarPuntos(i >= 0 ? [{ id:"individual", lado, vertice:i }] : [], "individual"); },
      marcarPuntos,
      // La dirección de cámara se guarda para encontrar la marca en pliegues o caras mediales.
      vista: () => ({ giro, elevacion, inflada, zoom, nombre:vista.value }),
      restaurar(v) {
        if (!v || ![v.giro, v.elevacion, v.zoom].every(Number.isFinite)) return;
        if (v.inflada !== inflada) inflar.click();
        giro = v.giro; elevacion = Math.max(-pi/2, Math.min(pi/2,v.elevacion));
        zoom = Math.max(.7, Math.min(2.8,v.zoom));
        vista.value = [...vista.options].some(o => o.value === v.nombre) ? v.nombre : "libre";
        dibujar();
      }
    };
  };
})();

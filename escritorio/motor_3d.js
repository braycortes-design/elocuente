// Motor ortográfico para una única escena T1 en RAS (mm). Dos planos de profundidad
// permiten atenuar la anatomía sin proyectar las activaciones sobre la corteza.
(() => {
  "use strict";
  const PI = Math.PI;
  const limitar = (x,a,b) => Math.min(b,Math.max(a,x));
  function vector(s, tipo) {
    if (typeof s !== "string" || !s.length || s.length > 32000000) throw Error("Capa incompleta");
    const raw = atob(s), bytes = new Uint8Array(raw.length);
    for (let i=0;i<raw.length;i++) bytes[i] = raw.charCodeAt(i);
    return new tipo(bytes.buffer);
  }
  function caja(v) {
    const min=[Infinity,Infinity,Infinity], max=min.map(x=>-x);
    for (let i=0;i<v.length;i++) {
      const x=v[i], k=i%3;
      if (!Number.isFinite(x) || Math.abs(x)>1e5) throw Error("Coordenada inválida");
      min[k]=Math.min(min[k],x); max[k]=Math.max(max[k],x);
    }
    return {centro:min.map((a,i)=>(a+max[i])/2), medidas:min.map((a,i)=>max[i]-a)};
  }
  function geometria(c) {
    const v=vector(c.vertices,Float32Array);
    if (v.length%3) throw Error("Se esperaban coordenadas 3D");
    const n=v.length/3;
    const m={...c, v, caja:caja(v), pantalla:new Float32Array(v.length), luz:new Float32Array(n)};
    if (c.tipo==="tracto") {
      m.largos=vector(c.longitudes,Uint32Array);
      if (m.largos.reduce((s,k)=>s+k,0)!==n || m.largos.some(k=>k<2)) throw Error("Fibras incompletas");
      return m;
    }
    const f=m.f=vector(c.caras,Uint32Array);
    if (f.length%3 || f.some(i=>i>=n)) throw Error("Índice fuera de la malla");
    const normal=m.normal=new Float32Array(v.length);
    for (let i=0;i<f.length;i+=3) {
      const a=3*f[i], b=3*f[i+1], d=3*f[i+2];
      const ux=v[b]-v[a], uy=v[b+1]-v[a+1], uz=v[b+2]-v[a+2];
      const vx=v[d]-v[a], vy=v[d+1]-v[a+1], vz=v[d+2]-v[a+2];
      const x=uy*vz-uz*vy, y=uz*vx-ux*vz, z=ux*vy-uy*vx;
      for (let k=i;k<i+3;k++) {
        const j=3*f[k];
        normal[j]+=x; normal[j+1]+=y; normal[j+2]+=z;
      }
    }
    for (let i=0;i<normal.length;i+=3) {
      const norma=Math.hypot(normal[i],normal[i+1],normal[i+2])||1;
      normal[i]/=norma; normal[i+1]/=norma; normal[i+2]/=norma;
    }
    return m;
  }
  // La izquierda de la imagen es anterior en vista lateral izquierda.
  function camara(giro,elevacion) {
    const s=Math.sin(giro),c=Math.cos(giro),u=Math.cos(elevacion),t=Math.sin(elevacion);
    return [[s,-c,0],[c*t,s*t,u],[-c*u,-s*u,t]];
  }
  function proyectar({v,pantalla,normal,luz},[r,h,o],centro,escala,cx,cy) {
    for (let i=0,j=0;i<v.length;i+=3,j++) {
      const x=v[i]-centro[0],y=v[i+1]-centro[1],z=v[i+2]-centro[2];
      pantalla[i]=cx+escala*(x*r[0]+y*r[1]);
      pantalla[i+1]=cy-escala*(x*h[0]+y*h[1]+z*h[2]);
      pantalla[i+2]=x*o[0]+y*o[1]+z*o[2];
      if (!normal) continue;
      const a=normal[i],b=normal[i+1],c=normal[i+2];
      const derecha=a*r[0]+b*r[1], arriba=a*h[0]+b*h[1]+c*h[2], vista=Math.max(0,a*o[0]+b*o[1]+c*o[2]);
      const clave=Math.max(0,-.43*derecha+.52*arriba+.73*vista);
      luz[j]=.22+.51*clave+.23*vista+.14*(1-vista)**3+.12*clave**14;
    }
  }

  function plano(n) {
    return {z:new Float32Array(n), id:new Uint16Array(n), luz:new Float32Array(n)};
  }
  function malla(m,b,w,h,corte) {
    const {f,pantalla:p,luz,indice}=m;
    for (let k=0;k<f.length;k+=3) {
      const i=f[k],j=f[k+1],l=f[k+2],a=i*3,d=j*3,c=l*3;
      const ax=p[a],ay=p[a+1],az=p[a+2],dx=p[d],dy=p[d+1],dz=p[d+2],cx=p[c],cy=p[c+1],cz=p[c+2];
      if (az>corte && dz>corte && cz>corte) continue;
      const ux=dx-ax,uy=dy-ay,vx=cx-ax,vy=cy-ay,area=ux*vy-uy*vx;
      if (area>=-1e-6) continue;
      const izq=Math.max(0,Math.ceil(Math.min(ax,cx,dx))),der=Math.min(w-1,Math.floor(Math.max(ax,cx,dx)));
      const sup=Math.max(0,Math.ceil(Math.min(ay,dy,cy))),inf=Math.min(h-1,Math.floor(Math.max(ay,dy,cy)));
      const du=vy/area,dv=-uy/area;
      for (let y=sup;y<=inf;y++) {
        let u=((izq-ax)*vy-(y-ay)*vx)/area,v=((y-ay)*ux-(izq-ax)*uy)/area;
        for (let x=izq,q=y*w+izq;x<=der;x++,q++,u+=du,v+=dv) {
          const t=1-u-v;
          if (t<0 || u<0 || v<0) continue;
          const z=az*t+dz*u+cz*v;
          if (z>corte || z<=b.z[q]) continue;
          b.z[q]=z; b.id[q]=indice; b.luz[q]=luz[i]*t+luz[j]*u+luz[l]*v;
        }
      }
    }
  }
  // Cada polilínea conserva los puntos RAS y el orden del TCK. El ancho es sólo gráfico.
  function fibras(m,b,w,h,doble) {
    const {largos,pantalla:p,indice}=m;
    let pos=0;
    for (let lin=0;lin<largos.length;lin++) {
      const fin=pos+largos[lin]*3;
      const brillo=.65+.34*((lin*47)%101)/100;
      for (let i=pos+3;i<fin;i+=3) {
        const x0=p[i-3],y0=p[i-2],z0=p[i-1],dx=p[i]-x0,dy=p[i+1]-y0,dz=p[i+2]-z0;
        const n=Math.max(1,Math.ceil(Math.max(Math.abs(dx),Math.abs(dy))));
        if (n>w+h) continue;
        const luz=brillo*(1-.22*Math.abs(dz)/(Math.abs(dz)+n));
        for (let j=0;j<=n;j++) {
          const a=j/n,x=Math.round(x0+dx*a),y=Math.round(y0+dy*a);
          if (x<0||x>=w-1||y<0||y>=h-1) continue;
          const q=y*w+x,z=z0+dz*a;
          if (z>b.z[q]) {b.z[q]=z;b.id[q]=indice;b.luz[q]=luz;}
          if (doble) {
            const r=q+(Math.abs(dx)>Math.abs(dy)?w:1);
            if (z>b.z[r]) {b.z[r]=z;b.id[r]=indice;b.luz[r]=luz*.89;}
          }
        }
      }
      pos=fin;
    }
  }
  function componer(buf,capas,opacidad) {
    const {anatomia:a,interior:b,imagen,visibles}=buf, pixel=imagen.data;
    for (let k=0,i=0;k<a.z.length;k++,i+=4) {
      const t=a.id[k], s=b.id[k];
      if (!t && !s) {pixel[i+3]=0;visibles[k]=0;continue;}
      const frente=t && (!s || a.z[k]>b.z[k]);
      if (!s || frente && opacidad===1) {
        const color=capas[t-1].rgb, luz=a.luz[k];
        pixel[i]=color[0]*luz;pixel[i+1]=color[1]*luz;pixel[i+2]=color[2]*luz;
        pixel[i+3]=opacidad*255; visibles[k]=t;
      } else {
        const color=capas[s-1].rgb, luz=b.luz[k];
        const cubrir=frente?opacidad:0;
        const tono=frente?capas[t-1].rgb:null;
        for (let ch=0;ch<3;ch++) {
          // Sombras saturadas para distinguir la señal del gris del T1.
          const valor=color[ch]*luz+Math.max(0,luz-.82)*120;
          pixel[i+ch]=frente?valor*(1-cubrir)+tono[ch]*a.luz[k]*cubrir:valor;
        }
        pixel[i+3]=255; visibles[k]=s;
      }
    }
  }
  function brujula(ctx,[r,h],relacion) {
    ctx.save(); ctx.scale(relacion,relacion); ctx.translate(58,61);
    ctx.textAlign="center";ctx.textBaseline="middle";ctx.font="600 12px system-ui";
    for (let i=0;i<3;i++) {
      const x=r[i],y=-h[i];
      if (Math.hypot(x,y)<.45) continue;
      ctx.strokeStyle="#63848c";ctx.beginPath();ctx.moveTo(-x*23,-y*23);ctx.lineTo(x*23,y*23);ctx.stroke();
      ctx.fillStyle="#b6ced1";ctx.fillText(["D","A","S"][i],x*34,y*34);
      ctx.fillText(["I","P","Inf"][i],-x*34,-y*34);
    }
    ctx.restore();
  }

  const vistas={izq:[0,0],der:[PI,0],superior:[PI/2,PI/2],inferior:[-PI/2,-PI/2],anterior:[-PI/2,0],posterior:[PI/2,0]};
  function crear(cv,capasVista,cambio,informar) {
    const ctx=cv.getContext("2d"),capas=capasVista.map(geometria);
    const cerebro=capas.find(m=>m.tipo==="cerebro"), lesion=capas.find(m=>m.tipo==="lesion");
    if (!cerebro) throw Error("Falta el T1");
    const base=cerebro.caja;
    const radio=Math.max(...base.medidas)/2;
    if (!(radio>0)) throw Error("Dimensiones de T1 inválidas");
    const inicio=lesion && lesion.caja.centro[0]>base.centro[0] ? PI : 0;
    let centro, giro, alt, zoom, dx, dy, marco, turno=0, drag, esLibre=false;
    let opacidad=.42, corte=0;
    const nombreVista=()=>esLibre?"libre":Object.keys(vistas).find(id=>vistas[id][0]===giro&&vistas[id][1]===alt)||"libre";
    function pedir() {
      if (!turno) turno=requestAnimationFrame(dibujar);
    }
    function dibujar() {
      turno=0;
      if (!cv.clientWidth || !cv.clientHeight) return;
      const factor=Math.min(drag?.activo?1:1.6,Math.sqrt((drag?.activo?440000:1900000)/(cv.clientWidth*cv.clientHeight)));
      const w=Math.round(cv.clientWidth*factor),h=Math.round(cv.clientHeight*factor);
      if (!marco||cv.width!==w||cv.height!==h) {
        cv.width=w;cv.height=h;
        marco={anatomia:plano(w*h),interior:plano(w*h),imagen:ctx.createImageData(w,h),visibles:new Uint16Array(w*h)};
      }
      const ejes=camara(giro,alt);
      const escala=zoom*Math.min(.91*w,.98*h)/(2*radio);
      const cx=w*(.5+dx),cy=h*(.5+dy);
      const {anatomia:a,interior:b}=marco;
      for (const plano of [a,b]) {plano.z.fill(-Infinity);plano.id.fill(0);}
      // El recorte afecta sólo a las superficies anatómicas, nunca a los datos de los mapas.
      const limite=corte>0 ? radio*1.2*(1-2*corte) +
        base.centro.reduce((s,x,i)=>s+(x-centro[i])*ejes[2][i],0) : Infinity;
      for (let i=0;i<capas.length;i++) {
        const m=capas[i];
        if (!capasVista[i].activa) continue;
        const anatomia=m.tipo==="cerebro" || m.tipo==="parcela";
        if (anatomia && !opacidad) continue;
        proyectar(m,ejes,centro,escala,cx,cy);
        if (m.largos) fibras(m,b,w,h,factor>1.15);
        else malla(m,anatomia?a:b,w,h,anatomia?limite:Infinity);
      }
      componer(marco,capas,opacidad);
      ctx.putImageData(marco.imagen,0,0);
      brujula(ctx,ejes,factor);
      cambio(nombreVista(),zoom);
    }
    function restablecer() {
      zoom=1;centro=base.centro;dx=dy=0;
      giro=inicio===PI?PI+.26:-.26;alt=.19;
      esLibre=true;pedir();
    }
    function orientar(id) {
      if (!vistas[id]) return;
      [giro,alt]=vistas[id];esLibre=false;pedir();
    }
    function acercar(factor) {zoom=limitar(zoom*factor,.6,4);pedir();}
    function mover(x,y) {
      giro-=x;alt=limitar(alt+y,-PI/2,PI/2);esLibre=true;pedir();
    }
    cv.onpointerdown=e=>{
      if (!e.isPrimary||e.button!==0) return;
      cv.setPointerCapture(e.pointerId);
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,pan:e.shiftKey,activo:false};
      informar("");
    };
    cv.onpointermove=e=>{
      if (!drag && marco) {
        const r=cv.getBoundingClientRect();
        const x=Math.floor((e.clientX-r.left)*cv.width/r.width);
        const y=Math.floor((e.clientY-r.top)*cv.height/r.height);
        const capa=capas[marco.visibles[y*cv.width+x]-1];
        informar(capa?.nombre||"");
        return;
      }
      if (!drag || e.pointerId!==drag.id) return;
      const x=e.clientX-drag.x, y=e.clientY-drag.y;
      if (!drag.activo && x*x+y*y<4) return;
      drag.activo=true;drag.x=e.clientX;drag.y=e.clientY;
      cv.style.cursor=drag.pan?"move":"grabbing";
      if (drag.pan) {
        dx=limitar(dx+x/cv.clientWidth,-1,1);dy=limitar(dy+y/cv.clientHeight,-1,1);
        pedir();
      } else mover(x*.008,y*.008);
    };
    cv.onpointerup=cv.onpointercancel=cv.onlostpointercapture=e=>{
      if (e.pointerId!==drag?.id) return;
      drag=null;cv.style.cursor="";pedir();
    };
    cv.onpointerleave=()=>informar("");
    cv.onwheel=e=>{e.preventDefault();acercar(Math.exp(-e.deltaY*(e.ctrlKey?.01:.0018)));};
    cv.onkeydown=e=>{
      switch (e.key) {
        case "ArrowLeft": mover(-.12,0); break;
        case "ArrowRight": mover(.12,0); break;
        case "ArrowUp": mover(0,-.12); break;
        case "ArrowDown": mover(0,.12); break;
        case "Home": restablecer(); break;
        case "+": case "=": acercar(1.25);break;
        case "-": acercar(.8);break;
        default:return;
      }
      e.preventDefault();
    };
    const tamano=new ResizeObserver(pedir);
    tamano.observe(cv);
    restablecer();
    return {
      actualizar:pedir, orientar, restablecer, acercar,
      atenuar(a){opacidad=a;pedir();},
      recortar(x){corte=x;pedir();},
      centrar() {
        if (!lesion) return;
        centro=lesion.caja.centro;zoom=2.05;dx=dy=0;pedir();
      },
      cerrar() {
        tamano.disconnect();
        if (turno) cancelAnimationFrame(turno);
        marco=null;
        cv.width=cv.height=1;
      }
    };
  }
  window.MotorEstudio3D={crear};
})();

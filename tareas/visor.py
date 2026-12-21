"""Visor NiiVue autocontenido (un solo .html, funciona sin internet ni servidor).
Cortes manuales: rueda/flechas para moverse, clic para fijar el cursor; botones de plano;
umbral ajustable; mapas con umbral translúcido (lo subumbral se ve tenue)."""
import os, io, gzip, base64, json
import numpy as np, nibabel as nib
from scipy import stats

AQUI = os.path.dirname(os.path.abspath(__file__))
PALETA = ["#ff5a3c", "#3ddc84", "#4aa8ff", "#ffc53d", "#c77dff", "#2ee6d6"]


def _b64(img):
    bio = io.BytesIO()
    bio.write(gzip.compress(img.to_bytes(), compresslevel=6))
    return base64.b64encode(bio.getvalue()).decode()


def _vol3(img):
    a = np.asarray(img.dataobj)
    return a.reshape(img.shape[:3] + (-1,)) if a.ndim > 3 else a[..., None]


def crear(res, salida, conds, df, titulo="", picos=None):
    tthr = float(stats.t.isf(0.001 / 2, df))
    an = nib.load(f"{res}/anat.nii.gz"); A = _vol3(an)[..., 0].astype(np.float32)
    lo, hi = np.percentile(A[A > 0], [1, 99.5]) if (A > 0).any() else (A.min(), A.max())
    A8 = (np.clip((A - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)
    anat = nib.Nifti1Image(A8, an.affine); anat.header.set_xyzt_units("mm")
    st = nib.load(f"{res}/stats.nii.gz"); SD = _vol3(st)
    m = _vol3(nib.load(f"{res}/mascara.nii.gz"))[..., 0] > 0
    capas = []
    for k, c in enumerate(conds):
        t = (SD[..., c["it"]] * m).astype(np.float32)
        img = nib.Nifti1Image(t, st.affine); img.header.set_xyzt_units("mm")
        capas.append(dict(nombre=c["nombre"], color=PALETA[k % len(PALETA)], b64=_b64(img),
                          tmax=float(np.nanmax(t))))
    niivue_js = open(f"{AQUI}/vendor/niivue.umd.js").read()
    # el visor abre centrado en el pico más fuerte (coordenadas del escáner, RAS mm)
    inicio = None
    if picos:
        sig = [p for p in picos.values() if p.get("significativo")]
        if sig:
            inicio = max(sig, key=lambda p: p["t"])["ras_escaner_mm"]
    datos = json.dumps(dict(anat=_b64(anat), capas=capas, umbral=round(tthr, 2), titulo=titulo, inicio=inicio))
    fuentes = "".join(
        f"@font-face{{font-family:'Nunito Sans';font-weight:{w};src:url(data:font/ttf;base64,"
        + base64.b64encode(open(f"{AQUI}/fuentes/NunitoSans-{n}.ttf", "rb").read()).decode() + ")}"
        for n, w in (("Regular", 400), ("Bold", 700)))
    html = PLANTILLA.replace("/*FUENTES*/", fuentes).replace("/*NIIVUE*/", niivue_js).replace("/*DATOS*/", datos)
    open(salida, "w").write(html)


PLANTILLA = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Visor fMRI</title>
<style>/*FUENTES*/
 html,body{margin:0;height:100%;background:#0a0a0b;color:#e6e6e6;font-family:"Nunito Sans",system-ui,sans-serif}
 #barra{display:flex;flex-wrap:wrap;gap:18px;align-items:center;padding:10px 16px;border-bottom:1px solid #1d1d20}
 #barra h1{font-size:15px;font-weight:600;margin:0 8px 0 0;color:#fff}
 .grupo{display:flex;gap:6px;align-items:center}
 button{background:#17171a;color:#ddd;border:1px solid #2a2a2e;border-radius:6px;padding:5px 10px;font:inherit;font-size:13px;cursor:pointer}
 button.on{background:#2a2a2e;color:#fff;border-color:#444}
 label.capa{display:flex;gap:6px;align-items:center;font-size:14px;font-weight:700;cursor:pointer}
 label.capa input{accent-color:currentColor}
 input[type=range]{width:140px}
 #lienzo{position:absolute;top:56px;bottom:30px;left:0;right:0}
 #pie{position:absolute;bottom:0;left:0;right:0;height:30px;display:flex;justify-content:space-between;align-items:center;padding:0 16px;font-size:12px;color:#9a9a9a;border-top:1px solid #1d1d20}
</style></head><body>
<div id="barra">
  <h1 id="titulo"></h1>
  <div class="grupo" id="planos">
    <button data-p="0">Axial</button><button data-p="1">Coronal</button><button data-p="2">Sagital</button><button data-p="3" class="on">Tres planos</button>
  </div>
  <div class="grupo" id="capas"></div>
  <div class="grupo"><span style="font-size:13px">Umbral t</span><input id="umbral" type="range" min="2" max="10" step="0.1"><span id="uval" style="font-size:13px;width:34px"></span></div>
</div>
<div id="lienzo"><canvas id="gl"></canvas></div>
<div id="pie"><span>Convención radiológica: derecha del paciente a la izquierda · rueda o flechas para moverse entre cortes · clic para fijar el cursor</span><span id="cursor"></span></div>
<script>/*NIIVUE*/</script>
<script>
const D = /*DATOS*/;
function blobUrl(b64){const bin=atob(b64);const u=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);return URL.createObjectURL(new Blob([u]));}
function cmap(hex){const r=parseInt(hex.slice(1,3),16),g=parseInt(hex.slice(3,5),16),b=parseInt(hex.slice(5,7),16);
  return {R:[0,Math.round(r*.55),r,255],G:[0,Math.round(g*.55),g,255],B:[0,Math.round(b*.55),b,255],A:[0,255,255,255],I:[0,1,180,255]};}
(async()=>{
  document.getElementById('titulo').textContent=D.titulo;
  const nv=new niivue.Niivue({backColor:[0.04,0.04,0.045,1],crosshairColor:[1,1,1,0.28],crosshairWidth:1,crosshairGap:10,isForceSliceMM:true,
    isOrientationTextVisible:false,isRadiologicalConvention:true,sagittalNoseLeft:true,
    dragMode:0,isColorbar:false,show3Dcrosshair:false,multiplanarShowRender:niivue.SHOW_RENDER.NEVER,multiplanarPadPixels:6});
  await nv.attachTo('gl');
  nv.setRadiologicalConvention(true);
  D.capas.forEach((c,i)=>nv.addColormap('c'+i,cmap(c.color)));
  const vols=[{url:blobUrl(D.anat),name:'anat.nii.gz',colormap:'gray',opacity:1}];
  D.capas.forEach((c,i)=>vols.push({url:blobUrl(c.b64),name:'capa'+i+'.nii.gz',colormap:'c'+i,
    cal_min:D.umbral,cal_max:Math.max(D.umbral+1,Math.min(c.tmax,10)),opacity:0.9}));
  await nv.loadVolumes(vols);
  for(let i=1;i<nv.volumes.length;i++){nv.volumes[i].colormapType=2;nv.volumes[i].isTransparentBelowCalMin=true;}
  nv.setInterpolation(false); nv.updateGLVolume();
  nv.setSliceType(nv.sliceTypeMultiplanar);
  if(D.inicio){nv.scene.crosshairPos=nv.mm2frac(D.inicio);nv.drawScene();nv.createOnLocationChange&&nv.createOnLocationChange();}
  // capas
  const cont=document.getElementById('capas');
  D.capas.forEach((c,i)=>{const l=document.createElement('label');l.className='capa';l.style.color=c.color;
    l.innerHTML=`<input type="checkbox" checked> ${c.nombre}`;l.querySelector('input').onchange=e=>{nv.setOpacity(i+1,e.target.checked?0.9:0);};
    cont.appendChild(l);});
  // planos
  const tipos=[nv.sliceTypeAxial,nv.sliceTypeCoronal,nv.sliceTypeSagittal,nv.sliceTypeMultiplanar];
  document.querySelectorAll('#planos button').forEach(b=>b.onclick=()=>{
    document.querySelectorAll('#planos button').forEach(x=>x.classList.remove('on'));b.classList.add('on');
    nv.setSliceType(tipos[+b.dataset.p]);});
  // umbral
  const u=document.getElementById('umbral'),uv=document.getElementById('uval');u.value=D.umbral;uv.textContent=(+u.value).toFixed(1);
  u.oninput=()=>{uv.textContent=(+u.value).toFixed(1);for(let i=1;i<nv.volumes.length;i++){nv.volumes[i].cal_min=+u.value;
    nv.volumes[i].cal_max=Math.max(+u.value+1,nv.volumes[i].cal_max);}nv.updateGLVolume();};
  // lectura del cursor
  nv.onLocationChange=d=>{const v=d.values||[];let s=`x ${d.mm[0].toFixed(0)}  y ${d.mm[1].toFixed(0)}  z ${d.mm[2].toFixed(0)} mm`;
    D.capas.forEach((c,i)=>{const val=v[i+1]?v[i+1].value:undefined;if(val!==undefined)s+=`   ·   ${c.nombre} t ${val.toFixed(1)}`;});
    document.getElementById('cursor').textContent=s;};
})();
</script></body></html>
"""

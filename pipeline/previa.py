"""Preparación de la RM previa, revisión en cortes y comparación explícita entre sesiones."""
import base64
import hashlib
import json
import sys
import time
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy import ndimage as ndi

if __package__:
    from . import topografia_lesion as t
else:
    import topografia_lesion as t


def opciones(raiz):
    ruta = raiz / "entradas/opciones/1.json"
    if not ruta.exists():
        return {"metodo": "p8", "extraccion": "bet"}
    if ruta.stat().st_size > 2048 or ruta.is_symlink():
        raise t.Bloqueado("opciones")
    o = json.loads(ruta.read_text())
    if (not isinstance(o, dict) or o.get("metodo") not in
            ("p8", "manual", "glioma_adulto_previo", "glioma_adulto_tratado", "registrada")
            or o.get("extraccion") not in ("auto", "bet", "synthstrip", "hdbet")
            or any(type(o.get(k, False)) is not bool for k in ("corteza", "comparar"))):
        raise t.Bloqueado("opciones")
    return o


def anatomia(trabajo, o, env, limite):
    if o["extraccion"] == "bet" and not o.get("corteza") and not o.get("comparar"):
        t._ejecutar(["bet", trabajo / "t1.nii.gz", trabajo / "brain.nii.gz", "-R", "-f", ".35"], env, limite)
        return {"metodo": "bet", "superficie": "intensidad", "avisos": []}
    cmd = [sys.executable, "-B", Path(__file__).with_name("anatomia_individual.py"),
           "--t1", trabajo / "t1.nii.gz", "--salida", trabajo, "--metodo", o["extraccion"]]
    if o.get("corteza"):
        cmd += ["--corteza", "--t1-original", trabajo / "nativo.nii.gz"]
    if o.get("comparar"):
        cmd.append("--comparar")
    t._ejecutar(cmd, env, limite, "cerebro_no_utilizable")
    a = json.loads((trabajo / "anatomia.json").read_text())
    if a["metodo"] not in ("synthstrip", "hdbet", "bet"):
        raise t.Bloqueado("cerebro_no_utilizable")
    return a


def codificar(a):
    return base64.b64encode(a.astype(np.uint8).tobytes(order="F")).decode("ascii")


def editor(brain, imagenes, mascara, huella):
    if not np.allclose(brain.affine[:3, :3], np.eye(3)*2, atol=.001):
        raise t.Bloqueado("imagen_invalida")
    cerebro = brain.get_fdata() > 0
    series = {}
    for nombre, im in {"t1": brain, **imagenes}.items():
        v = im.get_fdata(dtype=np.float32)
        if v.shape != mascara.shape or not np.allclose(im.affine, brain.affine, atol=.001):
            raise t.Bloqueado("imagen_invalida")
        tope = np.percentile(v[cerebro], 99.8)
        if tope <= 0 or not np.isfinite(v).all():
            raise t.Bloqueado("imagen_invalida")
        # El editor sólo recibe copias de visualización sin cráneo. Nunca alimentan el GLM.
        series[nombre] = codificar(np.where(cerebro, np.clip(v*255/tope, 1 if nombre == "t1" else 0, 255), 0))
    return {"dim": list(brain.shape), "origen": brain.affine[:3, 3].tolist(), "paso": 2,
            "series": series, "mascara": codificar(mascara), "cerebro": codificar(cerebro), "huella": huella}


def comprobar_mascara(mascara, cerebro, controles):
    n = np.count_nonzero(mascara)
    if not t._control(controles, "mascara_en_T1_ml", round(n*.008, 3),
                      "Máscara no vacía dentro del cerebro, hasta 300 mL y 25 % del volumen cerebral",
                      0 < n <= min(37500, cerebro.sum()*.25) and not np.any(mascara & ~cerebro)):
        raise t.Bloqueado("segmentacion_no_utilizable")


def corregida(archivo, cerebro, huella, esperada):
    if (huella != esperada or archivo.is_symlink() or archivo.stat().st_size != cerebro.size):
        raise t.Bloqueado("correccion")
    v = np.fromfile(archivo, dtype=np.uint8).reshape(cerebro.shape, order="F")
    if v.max() > 1 or not v.any() or np.any((v > 0) & ~cerebro):
        raise t.Bloqueado("correccion")
    return v.astype(bool)


def alinear(rol, trabajo, brain, env, limite, controles):
    ref = trabajo / "brain.nii.gz"
    destino = trabajo / ("lesion/flair_anat.nii.gz" if rol == "flair" else rol+"_anat.nii.gz")
    t._ejecutar(["flirt", "-in", trabajo / (rol+".nii.gz"), "-ref", ref, "-dof", "6",
                 "-cost", "normmi", "-nosearch", "-out", destino], env, limite, "registro_no_utilizable")
    im = nib.load(destino)
    a, b = brain.get_fdata(), im.get_fdata()
    sol = (a > 0) & (b > 0)
    nmi = t._nmi(a, b, sol)
    if not t._control(controles, "registro_"+rol, {"cobertura": round(float(sol.sum()/(a>0).sum()), 4),
                     "nmi": round(nmi, 4)}, "Cobertura ≥ 95 %, NMI ≥ 0.05",
                     sol.sum() >= .95*(a > 0).sum() and nmi >= .05):
        raise t.Bloqueado("registro_no_utilizable")
    return im


def segmentar(raiz, trabajo, brain, o, env, limite, resultado, roles):
    metodo = o["metodo"]
    cerebro = brain.get_fdata() > 0
    huella = hashlib.sha256()
    for rol in roles:
        im = nib.load(trabajo / (rol + ".nii.gz"))
        huella.update(im.affine.tobytes())
        huella.update(im.get_fdata(dtype=np.float32).tobytes())
    huella.update(cerebro.tobytes())
    huella = huella.hexdigest()
    carpeta = trabajo / "lesion"
    carpeta.mkdir()
    archivo = carpeta / "lesion.nii.gz"
    edicion = raiz / "entradas/correccion/1.bin"
    controles = resultado["controles"]
    tiempos = resultado.setdefault("tiempos", {})
    redes = metodo.startswith("glioma_")
    if metodo == "p8" and not edicion.exists():
        inicio = time.perf_counter()
        t._ejecutar([sys.executable, Path(__file__).with_name("p8_lesion.py"), "--flair", trabajo / "flair.nii.gz",
                     "--anat", trabajo / "brain.nii.gz", "--salida", carpeta], env, limite, "segmentacion_no_utilizable")
        tiempos["p8_con_registro_s"] = round(time.perf_counter() - inicio, 4)
        if not archivo.is_file():
            raise t.Bloqueado("segmentacion_no_utilizable")
        info = json.loads((carpeta / "lesion.json").read_text())
        imagenes = {"flair": nib.load(carpeta / "flair_anat.nii.gz")}
        mascara, _ = t._validar_segmentacion(brain, imagenes["flair"], nib.load(archivo), info, controles)
        origen, etiqueta = "p8", "p8 · FLAIR z > 2, foco unilateral"
    else:
        inicio = time.perf_counter()
        imagenes = {rol: alinear(rol, trabajo, brain, env, limite, controles) for rol in roles if rol != "t1"}
        tiempos["registro_series_s"] = round(time.perf_counter() - inicio, 4)
        if edicion.exists():
            mascara = corregida(edicion, cerebro, huella, o.get("huella"))
            origen = "manual" if metodo == "manual" else "editada"
            etiqueta = "Máscara manual" if origen == "manual" else "Máscara corregida a mano sobre " + {
                "p8":"p8", "glioma_adulto_previo":"BraTS 2021", "glioma_adulto_tratado":"BraTS 2024"}[metodo]
            if redes:
                resultado["limitaciones"].append("La corrección reemplaza la máscara global. Las subregiones originales se retiran para evitar mostrar etiquetas desactualizadas.")
        elif metodo == "manual":
            resultado.update(estado="dibujo_manual", codigo="revision_necesaria", mensaje="Dibuja la máscara en los cortes y solicita el cálculo de la topografía.",
                             editor=editor(brain, imagenes, np.zeros(brain.shape, bool), huella))
            return None
        elif redes:
            if __package__:
                from .tumor_multimodal import segmentar as inferir
            else:
                from tumor_multimodal import segmentar as inferir
            info = inferir(trabajo/"t1.nii.gz", trabajo/"t1c_anat.nii.gz", trabajo/"t2_anat.nii.gz",
                           carpeta/"flair_anat.nii.gz", trabajo/"brain.nii.gz", carpeta,
                           indicacion=metodo, timeout=max(1, int(limite-time.monotonic())-60))
            if info.get("estado") != "borrador" or not archivo.is_file():
                raise t.Bloqueado("tumor")
            im = nib.load(archivo)
            d = im.get_fdata()
            if d.shape != brain.shape or not np.allclose(im.affine, brain.affine) or not np.isin(d,[0,1]).all():
                raise t.Bloqueado("tumor")
            mascara = d > 0
            origen, etiqueta = "brats", info["metodo"]
            if "segundos" in info:
                tiempos["nnunet"] = {k: info[k] for k in
                    ("dispositivo", "segundos", "prediccion_s", "reintento_cpu")}
            resultado["subregiones"] = info.get("regiones", [])
            resultado["modelo"] = info.get("fuente", "")
            resultado["limitaciones"].extend(info.get("limitaciones", []))
            resultado["limitaciones"].append("Segmentación experimental de glioma adulto. Las etiquetas son predicciones del modelo. Confirma su extensión y la alineación de las cuatro secuencias.")
        else:
            raise t.Bloqueado("opciones")
        comprobar_mascara(mascara, cerebro, controles)
        t._guardar(mascara.astype(np.uint8), brain.affine, archivo)
        resultado["fuentes"] = [etiqueta, *resultado["fuentes"][1:4]]
        resultado["limitaciones"] = [resultado["limitaciones"][0], *resultado["limitaciones"][3:]]
        if resultado.get("modelo"):
            resultado["fuentes"].extend([resultado["modelo"], info["volumetria"]])
    (carpeta/"origen.json").write_text(json.dumps({"metodo": origen}))
    resultado["editor"] = editor(brain, imagenes, mascara, huella)
    if origen == "brats":
        labels = nib.load(carpeta / "subregiones.nii.gz")
        sub = np.asanyarray(labels.dataobj)
        if (labels.shape != brain.shape or not np.allclose(labels.affine, brain.affine)
                or not np.isin(sub, [0,1,2,3,4]).all()
                or not np.array_equal(np.isin(sub, [1,2,3]), mascara)):
            raise t.Bloqueado("tumor")
        resultado["editor"]["etiquetas"] = codificar(sub)
        resultado["editor"]["regiones"] = resultado["subregiones"]
    resultado["metodo"] = etiqueta
    resultado["origen"] = origen
    return mascara


def cargar_previa(archivo):
    if archivo.is_symlink() or not 0 < archivo.stat().st_size <= 46_000_000:
        raise ValueError
    p = json.loads(archivo.read_bytes())
    if p.get("version") != "elocuente-rm-1" or p.get("paso") != 2:
        raise ValueError
    dim = p["dim"]
    if len(dim) != 3 or any(type(n) is not int or not 16 <= n <= 252 for n in dim):
        raise ValueError
    origen = np.array(p["origen"], float)
    if origen.shape != (3,) or not np.isfinite(origen).all() or np.max(abs(origen)) > 2000:
        raise ValueError
    afin = np.diag([2., 2., 2., 1.])
    afin[:3,3] = origen
    def volumen(k):
        return np.frombuffer(base64.b64decode(p[k], validate=True), dtype=np.uint8).reshape(dim, order="F")
    a, m = volumen("t1"), volumen("mascara")
    if m.max() > 1 or not m.any() or np.count_nonzero(a) < 1000 or np.any((m>0) & (a==0)):
        raise ValueError
    return a, m, afin

def registrar(archivo, trabajo, brain, env, limite, resultado):
    """T1 previo al T1 actual, con etiqueta discreta. Nunca publica una máscara sin revisión."""
    try:
        a, l, afin = cargar_previa(archivo)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise t.Bloqueado("anterior") from None
    # El registro rígido conserva dimensiones físicas. La máscara no influye en el coste.
    t._guardar(a, afin, trabajo/"previa.nii.gz")
    t._guardar(l, afin, trabajo/"previa_les.nii.gz")
    t._guardar(((a > 0) & (ndi.distance_transform_edt(~l.astype(bool), sampling=2)>4)).astype(np.uint8),
               afin, trabajo/"peso.nii.gz")
    ref = trabajo/"brain.nii.gz"
    mat = trabajo/"previa.mat"
    t._ejecutar(["flirt", "-in", trabajo/"previa.nii.gz", "-ref", ref, "-dof", "6",
                 "-inweight", trabajo/"peso.nii.gz", "-cost", "normmi", "-omat", mat,
                 "-out", trabajo/"ajustada.nii.gz"], env, limite, "anterior")
    t._ejecutar(["flirt", "-in", trabajo/"previa_les.nii.gz", "-ref", ref,
                 "-applyxfm", "-init", mat, "-interp", "nearestneighbour",
                 "-out", trabajo/"mascara.nii.gz"], env, limite, "anterior")
    im = nib.load(trabajo/"ajustada.nii.gz")
    nue = nib.load(trabajo/"mascara.nii.gz")
    m = nue.get_fdata() > .5
    b, p = brain.get_fdata(), im.get_fdata()
    comun = (b > 0) & (p > 0)
    dice = float(2*comun.sum()/((b>0).sum()+(p>0).sum()))
    nmi = t._nmi(b,p,comun)
    matriz = np.loadtxt(mat)
    ok = matriz.shape == (4,4) and np.isclose(np.linalg.det(matriz[:3,:3]),1,atol=.001)
    ok &= t._control(resultado["controles"], "Dice_cerebros", round(dice, 4), "≥ 0.75", dice >= .75)
    ok &= t._control(resultado["controles"], "NMI_T1", round(nmi, 4), "≥ 0.1", nmi >= .1)
    cambio = float(m.sum()/l.sum())
    ok &= t._control(resultado["controles"], "volumen_final_inicial", round(cambio, 4), "0.85–1.15", .85 <= cambio <= 1.15)
    if not ok or not np.allclose(nue.affine, brain.affine):
        raise t.Bloqueado("anterior")
    comprobar_mascara(m, b > 0, resultado["controles"])
    t._guardar(m.astype(np.uint8), brain.affine, trabajo/"resultado.nii")
    resultado.update(estado="registro_revision", codigo="revision_necesaria", editor=editor(brain, {"previa": im}, m, ""),
                     mensaje="Registro rígido FLIRT entre ambos T1. Revisa el damero y el contorno en la RM actual.",
                     mascara_nii=base64.b64encode((trabajo/"resultado.nii").read_bytes()).decode("ascii"),
                     fuentes=["T1 previo sin cráneo a 2 mm. FLIRT rígido de 6 grados de libertad y vecino más próximo para la máscara."],
                     limitaciones=["Las pruebas técnicas no identifican al paciente ni descartan cambios anatómicos."])
    return resultado

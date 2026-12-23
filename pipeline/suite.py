#!/usr/bin/env python3
"""Elocuente: orquestador de la suite prequirúrgica para un caso. Lo lanza el servidor de análisis.

Lee CASO/caso.json, corre las etapas en orden y escribe CASO/estado.json después de cada cambio,
que es lo que la consola consulta para pintar el avance.

Etapas: convertir (DICOM a NIfTI) → calidad (BOLD crudo) → fMRI por corrida (AFNI) → parénquima
(FSL FAST) → lateralidad (FNIRT + LI bootstrap) → segunda vía (FSL FEAT, acuerdo con AFNI) → tractos (DIPY)
→ bisturí virtual (distancias a la lesión) → DICOM → reporte.

Caché: lo caro (GLM, FAST + FNIRT, tractografía) se guarda en ~/casos/suite_cache por huella de la
entrada. Si llega la misma serie otra vez se reutiliza y la etapa lo dice («misma entrada»).

caso.json:
  {"id": "…", "etiqueta": "VOL01", "blur": 4,
   "t1": "entradas/t1",                       carpeta DICOM, zip o NIfTI (rutas relativas al caso o absolutas)
   "corridas": [{"nombre": "Lenguaje · palabras", "dominio": "lenguaje|motor|visual|reposo",
                 "bold": "entradas/bold_0", "events": "entradas/bold_0_events.tsv",
                 "sidecar": opcional .json BIDS, "tr": 2.0, "nombres": {"Task": "Verbos"},
                 "desempeno": {"entrenado": true, "hizo_tarea": "si|parcial|no", "fuente": "observación|botonera|entrevista",
                               "aciertos": 0.85, "nota": "…"}}],          opcional, lo piden ACR, OHBM y el dictado ASFNR
   "orden_cortes": "ascendente|descendente|impares_pares|pares_impares", "multibanda": 1,
                                              opcionales: del ExamCard de Philips, que no guarda el SliceTiming en el DICOM
   "dwi": "entradas/dwi" | {"dwi": …, "bval": …, "bvec": …} | null,
   "b0_inverso": "entradas/b0_pa",            opcional: b0 con la fase invertida, para topup
   "indicacion", "mano_dominante", "estimulos_comprobados": datos clínicos para la hoja de cumplimiento
   "dispensas": {"R12": "motivo"},
   "bold_inverso": "entradas/bold_inv",        opcional: 3–5 dinámicas con la fase invertida (también por corrida);
                                              activa la corrección de distorsión de AFNI (bloque blip)
   corridas[i].physlog: "entradas/SCANPHYSLOG.log"  opcional: registro fisiológico de Philips -> RETROICOR (retroicor.py)
   "mppca": true,                             opcional: MP-PCA sobre el BOLD crudo antes de AFNI (mppca.py)
   "robustez": false,                         opcional: apaga el mapa de robustez (variantes del análisis)           exigencias de las guías que no se cumplen a propósito (cumplimiento.py)
   "segunda_via": false,                      opcional: apaga la segunda vía con FSL FEAT (p9_fsl.py)
   "segunda_tractos": false,                  opcional: apaga la segunda opinión de los tractos con DSI Studio (p10_dsi.py)
   "entre_movimientos": false,                opcional: apaga la capa de cada movimiento contra los otros (entre_movimientos.py)
   "lesion": "entradas/lesion.nii.gz" | "simulada" | "auto",  opcional: máscara de la lesión en el espacio del T1;
                                              "auto" la estima del FLAIR como borrador (p8_lesion.py)
   "flair": "entradas/flair",                 opcional: FLAIR 3D, necesario con "lesion": "auto"
   "corteza": true,                          opcional: corteza individual DKT con FastSurfer en el visor 3D
   "qc_extra": [{"serie": "…", "qc": "ruta a un json de qc_bold"}],   opcional
   "paciente": "ANON^VOL01", "limites": "texto"}                         opcionales

Uso: python suite.py CASO   |   python suite.py --sembrar-demo   (deja en caché la corrida de ds000114)
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
import traceback
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
H = os.path.expanduser("~")
CACHE = os.environ.get("SUITE_CACHE", f"{H}/casos/suite_cache")
# Pipeline de tareas (AFNI) incluido en el repo; si no está, el de la instalación original.
FMRI = os.path.join(os.path.dirname(AQUI), "tareas", "fmri_tareas.py")
if not os.path.exists(FMRI):
    FMRI = f"{H}/proyectos/fmri_tareas/pipeline/fmri_tareas.py"
sys.path.insert(0, os.path.dirname(FMRI))
import diseno
PYA = os.environ.get("SUITE_PYA", f"{H}/miniconda/envs/hippunfold24/bin/python")   # AFNI + nilearn
PYD = os.environ.get("SUITE_PYD", f"{H}/venvs/dipy/bin/python")                    # DIPY, nibabel, scipy
PYH = os.environ.get("SUITE_PYH", f"{H}/venvs/hdlab/bin/python")                   # pydicom
AFNI = os.environ.get("SUITE_AFNI", f"{H}/abin")
FSL = os.environ.get("SUITE_FSL", f"{H}/fsl")
REPORTE = os.path.join(os.path.dirname(AQUI), "demo", "reporte")
HILOS = int(os.environ.get("SUITE_HILOS", "16"))
DEMO_BIDS = os.environ.get("SUITE_DEMO_BIDS", f"{H}/datos/ds000114")   # OpenNeuro ds000114 (CC0)
DEMO_PREVIO = f"{H}/casos/demo_ds000114/blur4"


# ---------------------------------------------------------------- utilidades
def huella(*partes):
    h = hashlib.sha1()
    for p in partes:
        if isinstance(p, str) and os.path.isfile(p):
            with open(p, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
        else:
            h.update(json.dumps(p, sort_keys=True, ensure_ascii=False).encode())
        h.update(b"|")
    return h.hexdigest()[:16]


def huella_volumen(ruta):
    """Huella del contenido (datos + afín), no del archivo: AFNI reescribe el encabezado en cada corrida."""
    import nibabel as nib
    import numpy as np
    img = nib.load(ruta)
    h = hashlib.sha1(np.ascontiguousarray(np.asanyarray(img.dataobj)).tobytes())
    h.update(np.round(img.affine, 4).tobytes())
    return h.hexdigest()[:16]


def etiqueta(s):
    return re.sub(r"[^A-Za-z0-9_]", "_", s)


def bonito(cond):
    s = cond.replace("_", " ").strip()
    return s[:1].upper() + s[1:]


def correr(cmd, log, env=None):
    with open(log, "a") as f:
        f.write(f"\n$ {cmd if isinstance(cmd, str) else ' '.join(cmd)}\n")
        f.flush()
        r = subprocess.run(cmd, shell=isinstance(cmd, str), stdout=f, stderr=subprocess.STDOUT,
                           env=env, executable="/bin/bash" if isinstance(cmd, str) else None)
    if r.returncode:
        raise RuntimeError(f"falló un paso (código {r.returncode}); ver {os.path.basename(log)}")


def env_fsl():
    return dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ",
                PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:{AFNI}:" + os.environ["PATH"])


def enlazar(origen, destino):
    if os.path.lexists(destino):
        os.remove(destino) if not os.path.isdir(destino) or os.path.islink(destino) else shutil.rmtree(destino)
    os.symlink(os.path.abspath(origen), destino)


class Estado:
    def __init__(self, caso, etapas):
        self.ruta = os.path.join(caso, "estado.json")
        self.d = {"estado": "corriendo", "inicio": time.time(), "etapas": etapas, "error": None, "reporte": None}
        self.guardar()

    def guardar(self):
        tmp = self.ruta + ".tmp"
        json.dump(self.d, open(tmp, "w"), indent=1, ensure_ascii=False)
        os.replace(tmp, self.ruta)

    def etapa(self, eid):
        return next(e for e in self.d["etapas"] if e["id"] == eid)

    def poner(self, eid, **kw):
        e = self.etapa(eid)
        if kw.get("estado") == "corriendo":
            e["inicio"] = time.time()
        if kw.get("estado") in ("listo", "error", "omitida", "bloqueada", "aviso"):
            e["fin"] = time.time()
        e.update(kw)
        self.guardar()


# ---------------------------------------------------------------- conversión
def ruta_caso(caso, r):
    return r if os.path.isabs(r) else os.path.join(caso, r)


def a_nifti(entrada, salida, tipo, log):
    """Devuelve (nifti, json_o_None, bval, bvec). Acepta archivo NIfTI, carpeta con NIfTI, carpeta DICOM o zip."""
    import nibabel as nib
    if os.path.isfile(entrada) and entrada.endswith((".nii", ".nii.gz")):
        js = re.sub(r"\.nii(\.gz)?$", ".json", entrada)
        return entrada, js if os.path.exists(js) else None, None, None
    os.makedirs(salida, exist_ok=True)
    carpeta = entrada
    if os.path.isfile(entrada) and entrada.endswith(".zip"):
        carpeta = os.path.join(salida, "zip"); os.makedirs(carpeta, exist_ok=True)
        zipfile.ZipFile(entrada).extractall(carpeta)
    for z in glob.glob(os.path.join(carpeta, "**", "*.zip"), recursive=True):
        zipfile.ZipFile(z).extractall(os.path.dirname(z))
    niis = sorted(glob.glob(os.path.join(carpeta, "**", "*.nii*"), recursive=True))
    if not niis:
        conv = os.path.join(salida, "nii"); os.makedirs(conv, exist_ok=True)
        correr(["dcm2niix", "-z", "y", "-b", "y", "-ba", "y", "-p", "y", "-f", "%s_%p", "-o", conv, carpeta], log)
        niis = sorted(glob.glob(os.path.join(conv, "*.nii.gz")))
    if not niis:
        raise RuntimeError(f"no encontré imágenes en {os.path.basename(entrada)}")

    def bval_de(n):
        b = re.sub(r"\.nii(\.gz)?$", ".bval", n)
        return b if os.path.exists(b) else None
    if tipo == "dwi":
        cands = [n for n in niis if bval_de(n)] or niis
        n = max(cands, key=lambda x: nib.load(x).shape[-1] if len(nib.load(x).shape) == 4 else 0)
        b = bval_de(n) or next(iter(glob.glob(os.path.join(carpeta, "**", "*.bval"), recursive=True)), None)
        v = (re.sub(r"\.bval$", ".bvec", b) if b else None)
        if not (b and v and os.path.exists(v)):
            raise RuntimeError("la difusión no trae .bval/.bvec")
        return n, None, b, v
    if tipo == "bold":
        n = max(niis, key=lambda x: nib.load(x).shape[3] if len(nib.load(x).shape) == 4 else 0)
        if len(nib.load(n).shape) != 4:
            raise RuntimeError("la serie BOLD no es 4D")
    else:  # t1: el 3D con más voxeles
        import numpy as np
        tres = [x for x in niis if len(nib.load(x).shape) == 3] or niis
        n = max(tres, key=lambda x: int(np.prod(nib.load(x).shape[:3])))
    js = re.sub(r"\.nii(\.gz)?$", ".json", n)
    return n, js if os.path.exists(js) else None, None, None


def t1_sin_saturar(t1, carpeta):
    """AFNI guarda el anat como short: si el T1 pasa de 32767 (p. ej. Philips con scl_slope alto) queda recortado,
    el cerebro sale de un solo valor y FAST falla. Se reescala a 0-30000 en int16 sin pendiente."""
    import nibabel as nib
    import numpy as np
    img = nib.load(t1); d = np.asanyarray(img.dataobj).astype(np.float32)
    tope = float(np.percentile(d[d > 0], 99.9)) if (d > 0).any() else 0.0
    if float(d.max()) <= 32000 and tope <= 30000:
        return t1, None
    salida = os.path.join(carpeta, "t1_escalado.nii.gz")
    v = np.clip(d / tope * 30000, 0, 32000).astype(np.int16)
    o = nib.Nifti1Image(v, img.affine, img.header); o.set_data_dtype(np.int16); o.header.set_slope_inter(1, 0)
    nib.save(o, salida)
    js = re.sub(r"\.nii(\.gz)?$", ".json", t1)
    if os.path.exists(js):
        shutil.copy(js, os.path.join(carpeta, "t1_escalado.json"))
    return salida, f"T1 reescalado (máximo {d.max():.0f}, fuera del rango de AFNI)"


# ---------------------------------------------------------------- caso
REG_MNI = ["mni2t1_warp.nii.gz", "t12mni.mat", "t12mni_warp.nii.gz"]


def carpeta_anat(anat):
    """Caché de lo que sale del T1 (FAST y registro al MNI). El sufijo cambia cuando cambia el método: hasta la 0.8.1
    se pasaba BET a un T1 que AFNI ya entrega sin cráneo y se perdía corteza, así que esas máscaras no se reutilizan."""
    CA = os.path.join(CACHE, "anat", huella_volumen(anat) + "-v2")
    os.makedirs(CA, exist_ok=True)
    return CA


def segmentar(anat, CA, log):
    """Sustancia gris y blanca con FAST. El anat de afni_proc ya viene sin cráneo: no se le vuelve a pasar BET."""
    par = os.path.join(CA, "parenquima.nii.gz")
    if os.path.exists(par):
        return par
    shutil.copyfile(anat, os.path.join(CA, "t1_brain.nii.gz"))
    correr(f"fast -t 1 -n 3 -o '{CA}/fast' '{CA}/t1_brain.nii.gz'", log, env_fsl())
    correr([PYD, "-c", f"""
import nibabel as nib, numpy as np
from scipy.ndimage import binary_opening, label
g=nib.load('{CA}/fast_pve_1.nii.gz'); m=(g.get_fdata()+nib.load('{CA}/fast_pve_2.nii.gz').get_fdata())>0.5
m=binary_opening(m); l,n=label(m); m=l==np.argmax(np.bincount(l.ravel())[1:])+1
nib.save(nib.Nifti1Image(m.astype(np.uint8),g.affine),'{par}')"""], log)
    return par


def registro_mni(anat, CA, log, lesion=None):
    """T1 -> MNI152 (FLIRT + FNIRT) y su inversa, en la caché del T1; la comparten lateralidad y reposo.
    El T1 es el de afni_proc, que ya viene sin cráneo.

    Con lesión, la lesión dilatada 4 mm sale de la función de costo (FLIRT -inweight, FNIRT --inmask) para que el
    tumor no deforme el atlas a su alrededor. Ese registro se guarda aparte, con la huella de la lesión.
    Devuelve la carpeta donde quedaron las transformaciones."""
    CR = os.path.join(CA, "reg_lesion_" + huella_volumen(lesion)) if lesion else CA
    os.makedirs(CR, exist_ok=True)
    if all(os.path.exists(os.path.join(CR, r)) for r in REG_MNI):
        return CR
    mni = f"{FSL}/data/standard/MNI152_T1_1mm_brain.nii.gz"
    peso = ""
    if lesion:
        peso = os.path.join(CR, "costo_sin_lesion.nii.gz")
        correr([PYD, "-c", f"""
import nibabel as nib, numpy as np
from scipy.ndimage import map_coordinates, distance_transform_edt
t=nib.load('{anat}'); l=nib.load('{lesion}'); d=np.asanyarray(l.dataobj).astype(np.float32).squeeze()
ijk=np.indices(t.shape[:3]).reshape(3,-1).T
les=map_coordinates(d,nib.affines.apply_affine(np.linalg.inv(l.affine)@t.affine,ijk).T,order=0,mode='constant').reshape(t.shape[:3])>0
nib.save(nib.Nifti1Image((distance_transform_edt(~les,sampling=t.header.get_zooms()[:3])>4).astype(np.uint8),t.affine),'{peso}')
print('lesión excluida del costo del registro:', round(float(les.sum())*float(np.prod(t.header.get_zooms()[:3]))/1000,1), 'mL')"""], log)
    correr(f"flirt -in '{anat}' -ref {mni} -omat '{CR}/t12mni.mat' -dof 12" + (f" -inweight '{peso}'" if peso else "") + " && "
           f"fnirt --in='{anat}' --aff='{CR}/t12mni.mat' --config=T1_2_MNI152_2mm --cout='{CR}/t12mni_warp'"
           + (f" --inmask='{peso}'" if peso else "") + " && "
           f"invwarp -w '{CR}/t12mni_warp' -o '{CR}/mni2t1_warp' -r '{anat}'", log, env_fsl())
    return CR


ORDENES = ("ascendente", "descendente", "impares_pares", "pares_impares")


def tiempos_corte(orden, n, tr, mb=1):
    """SliceTiming (s) a partir del orden declarado en el ExamCard. Supone que los disparos llenan el TR (sin pausa
    entre volúmenes) y, con multibanda, que el corte k comparte disparo con k + n/mb. "impares_pares" es 1, 3, 5…
    (contando desde 1) y luego 2, 4, 6…"""
    if float(mb) != int(mb) or not 1 <= int(mb) <= n or n % int(mb):
        raise ValueError("El factor multibanda debe ser entero positivo y dividir el número de cortes.")
    mb = int(mb)
    disparos = n // mb
    if orden == "ascendente":
        seq = list(range(disparos))
    elif orden == "descendente":
        seq = list(range(disparos))[::-1]
    elif orden == "impares_pares":
        seq = list(range(0, disparos, 2)) + list(range(1, disparos, 2))
    elif orden == "pares_impares":
        seq = list(range(1, disparos, 2)) + list(range(0, disparos, 2))
    else:
        raise ValueError(f"orden de cortes desconocido: {orden}")
    paso = tr / disparos
    t_disparo = {k: i * paso for i, k in enumerate(seq)}
    return [round(t_disparo[k % disparos], 6) for k in range(n)]


def calidad_guardada(res, c, r):
    """Métricas de calidad del modelo y slice timing para un GLM que ya estaba en caché."""
    sys.path.insert(0, os.path.dirname(FMRI))
    import fmri_tareas
    rev = {}
    rv = glob.glob(os.path.join(res, "afni", "out.ss_review.*.txt"))
    if not rv:
        return {}
    for line in open(rv[0]):
        if ":" in line:
            k, v = line.split(":", 1); rev[k.strip()] = v.strip()
    subj = os.path.basename(rv[0])[len("out.ss_review."):-len(".txt")]
    conds = [{"lab": os.path.basename(g)[len("ideal_"):-3]} for g in glob.glob(os.path.join(res, "afni", "ideal_*.1D"))]
    out = fmri_tareas.calidad_modelo(os.path.join(res, "afni"), subj, conds, rev)
    st = c["meta"].get("SliceTiming")
    out["slice_timing"] = {"corregido": bool(st), "fuente": c["meta"].get("SliceTimingFuente") or ("DICOM" if st else None),
                           "motivo": None if st else "el DICOM no trae el orden de cortes y el caso no lo declara"}
    return out


def plan(m):
    etapas = [{"id": "convertir", "nombre": "Recibir y convertir a NIfTI"},
              {"id": "calidad", "nombre": "Control de calidad del BOLD"}]
    for i, c in enumerate(m["corridas"]):
        etapas.append({"id": f"fmri{i}", "nombre": f"fMRI · {c['nombre']}", "dominio": c["dominio"]})
    etapas += [{"id": "inferencia", "nombre": "Inferencia estadística de tarea"},
               {"id": "parenquima", "nombre": "Parénquima y recorte de mapas"},
               {"id": "lateralidad", "nombre": "Lateralidad del lenguaje"},
               {"id": "fsl", "nombre": "Segunda vía: FSL FEAT"},
               {"id": "tractos", "nombre": "Tractografía"},
               {"id": "bisturi", "nombre": "Bisturí virtual: distancias a la lesión"},
               {"id": "dsi", "nombre": "Tractos, segunda opinión: DSI Studio"},
               {"id": "dicom", "nombre": "Series DICOM para PACS y navegación"},
               {"id": "reporte", "nombre": "Reporte"}]
    for e in etapas:
        e.update(estado="pendiente", detalle="", reutilizado=False)
    return etapas


def clave_tarea(c, t1, blur):
    """La anatomía forma parte del registro. Versionar también el código que construye X y los contrastes."""
    return huella("glm-v3", FMRI, diseno.__file__, os.path.join(os.path.dirname(FMRI), "reporte_nilearn.py"),
                  t1, c["bold_nii"], c["events_nii"], blur, c.get("nombres") or {}, c["meta"],
                  *(["blip", c["blip_inverso"]] if c.get("blip_inverso") else []),
                  *(["retroicor", c["retroicor"]] if c.get("retroicor") else []))


def mapas_de(c, i):
    ev = diseno.leer_eventos(c["events_nii"], c["protocolo"]["volumenes"] * c["meta"]["RepetitionTime"])
    plan = diseno.contrastes(diseno.condiciones(ev, c.get("nombres") or {}))
    for mp in plan:
        mp.update(lab=f"c{i + 1:02d}_{mp['lab']}", corrida=i + 1,
                  nombre=(c.get("nombres") or {}).get(mp["cond"]) or bonito(mp["cond"]))
    return plan


def segunda_via(caso, m, mapas, anat, par, CA, lesion, blur, rois, log):
    """FEAT sobre las mismas corridas de tarea y acuerdo con AFNI (p9_fsl.py). Devuelve el resumen, o None si no hay
    ninguna corrida que comparar. Cada corrida se guarda en caché con la huella de todo lo que entra en FEAT."""
    import nibabel as nib
    corridas, omitidas = [], []
    for i, c in enumerate(m["corridas"]):
        propios = [mp for mp in mapas if mp.get("corrida") == i + 1 and mp.get("fuente") != "reposo"]
        if not propios:
            continue
        if c.get("blip_inverso"):   # la segunda vía no corrige distorsión: los milímetros de diferencia parecerían desacuerdo
            omitidas.append({"serie": c["nombre"], "motivo": "AFNI corrigió la distorsión con la fase invertida y FEAT no lo hace todavía"})
            continue
        A = os.path.dirname(propios[0]["stats"])
        with open(os.path.join(os.path.dirname(A), "resumen.json")) as f:
            ndelete = json.load(f)["volumenes_quitados_inicio"]
        censura = glob.glob(os.path.join(A, "censor_*_combined_2.1D"))[0]
        ev = diseno.leer_eventos(c["events_nii"], c["protocolo"]["volumenes"] * c["meta"]["RepetitionTime"])
        conds = diseno.condiciones(ev, c.get("nombres") or {})
        lista = [{k: mp[k] for k in ("lab", "nombre", "pesos", "par", "umbral", "gl", "dominio")} for mp in propios]
        tiempos = diseno.cortes_afni(nib.load(c["bold_nii"]), c["meta"], c["meta"]["RepetitionTime"])   # el mismo orden que usa AFNI
        clave = huella("fsl-v1", c["bold_nii"], c["events_nii"], huella_volumen(anat), blur, c["meta"]["RepetitionTime"], tiempos,
                       ndelete, censura, c.get("retroicor") or "", conds, [[mp["lab"], mp["pesos"]] for mp in lista])
        corridas.append({"clave": clave, "serie": c["nombre"], "bold": c["bold_nii"], "events": c["events_nii"],
                         "tr": c["meta"]["RepetitionTime"], "tiempos": tiempos, "blur": blur, "ndelete": ndelete, "censura": censura,
                         "retroicor": c.get("retroicor"), "condiciones": conds, "mapas": lista,
                         "mascara_afni": os.path.join(A, "mascara.nii.gz"),
                         "epi_afni": glob.glob(os.path.join(A, "final_epi_vr_base*+orig.HEAD"))[0],
                         "cache": os.path.join(CACHE, "fsl", clave)})
    if not corridas:
        return {"corridas": [], "mapas": {}, "omitidas": omitidas} if omitidas else None
    SV = os.path.join(caso, "segunda_via")
    shutil.rmtree(SV, ignore_errors=True); os.makedirs(SV)
    entrada = os.path.join(SV, "entrada.json")
    with open(entrada, "w") as f:
        json.dump({"anat": anat, "parenquima": par, "cerebro": os.path.join(CA, "t1_brain.nii.gz"), "lesion": lesion, "rois": rois,
                   "sustancia_blanca": os.path.join(CA, "fast_pve_2.nii.gz"),
                   "corridas": corridas, "omitidas": omitidas}, f, indent=1, ensure_ascii=False)
    correr([PYD, os.path.join(AQUI, "p9_fsl.py"), entrada, SV], log, env_fsl())
    with open(os.path.join(SV, "segunda_via.json")) as f:
        return json.load(f)


def segunda_tractos(caso, m, trac, dwi, t1, anat, lesion, log):
    """Repite los tractos con DSI Studio y agrega las vías cercanas a la lesión (p10_dsi.py). Devuelve la ruta del json. Lo que sigue
    DSI Studio queda en caché por difusión: si sólo cambia la lesión, nada más se siguen las vías que falten."""
    eddy = os.path.join(trac, "eddy.nii.gz")
    datos = (eddy, os.path.join(trac, "eddy.eddy_rotated_bvecs")) if os.path.exists(eddy) else (dwi[0], dwi[2])
    ST = os.path.join(caso, "segunda_tractos")
    shutil.rmtree(ST, ignore_errors=True); os.makedirs(ST)
    correr([PYD, "-W", "ignore", os.path.join(AQUI, "p10_dsi.py"), "--tractos", trac, "--dwi", datos[0], "--bval", dwi[1], "--bvec", datos[1],
            "--t1", t1, "--marco", anat, "--cache", os.path.join(CACHE, "dsi", huella("dsi-v1", *datos, dwi[1])), "--salida", ST, "--hilos", str(min(HILOS, 12))]
           + (["--lesion", lesion] if lesion else []), log, env_fsl())
    return os.path.join(ST, "dsi.json")


def capa_movimientos(caso, m, mapas, par, cerebro, lesion, log):
    """Cada movimiento contra los otros de su corrida, recortado igual que el mapa oficial. Devuelve la ruta del json o None."""
    import entre_movimientos
    corridas = []
    for i, c in enumerate(m["corridas"]):
        propios = [mp for mp in mapas if mp.get("corrida") == i + 1 and mp.get("fuente") != "reposo"]
        ev = diseno.leer_eventos(c["events_nii"], c["protocolo"]["volumenes"] * c["meta"]["RepetitionTime"]) if propios else []
        if propios and entre_movimientos.aplica(diseno.condiciones(ev, c.get("nombres") or {}), c["dominio"]):
            corridas.append({"serie": c["nombre"], "afni": os.path.dirname(propios[0]["stats"]),
                             "mapas": [{"lab": mp["lab"], "nombre": mp["nombre"], "condicion": mp["subbrick"].split("#")[0]} for mp in propios]})
    EM = os.path.join(caso, "entre_movimientos")
    shutil.rmtree(EM, ignore_errors=True)
    if not corridas:
        return None
    os.makedirs(EM)
    with open(os.path.join(EM, "entrada.json"), "w") as f:
        json.dump({"corridas": corridas}, f, indent=1, ensure_ascii=False)
    correr([PYD, os.path.join(AQUI, "entre_movimientos.py"), os.path.join(EM, "entrada.json"), EM], log)
    ruta = os.path.join(EM, "entre_movimientos.json")
    with open(ruta) as f:
        J = json.load(f)
    por_lab = {mp["lab"]: mp for mp in mapas}
    for lab, d in J["mapas"].items():
        recortado = d["archivo"].replace(".nii.gz", "_par.nii.gz")
        cmd = [PYD, os.path.join(AQUI, "enmascarar.py"), "--tmap", os.path.join(EM, d["archivo"]), "--mascara", par,
               "--salida", os.path.join(EM, recortado), "--umbral", f"{por_lab[lab]['umbral']}"]
        if lesion:
            cmd += ["--lesion", lesion] + (["--cerebro", cerebro] if os.path.exists(cerebro) else [])
        correr(cmd, log)
        d["archivo"] = recortado
    with open(ruta, "w") as f:
        json.dump(J, f, indent=1, ensure_ascii=False)
    return ruta


def nombres_unicos(mapas):
    from collections import Counter
    por_nombre = Counter(mp["nombre"] for mp in mapas)
    for mp in mapas:
        if por_nombre[mp["nombre"]] > 1:
            mp["nombre"] += f" (corrida {mp['corrida']})"


def etiquetas_en_anatomia(t1, referencia, etiquetas):
    """Cambia las etiquetas de la rejilla nativa al T1 de AFNI sólo si conservan sus índices.

    t1 y referencia son rutas. etiquetas es una imagen de nibabel en la rejilla
    de t1. No registra sesiones ni estima una deformación. Los controles de
    señal son salvaguardas de implementación, no umbrales de validación clínica.
    """
    import nibabel as nib
    import numpy as np

    nativa = nib.load(t1)
    ref = nib.load(referencia)
    if etiquetas.shape != nativa.shape or not np.allclose(etiquetas.affine, nativa.affine, rtol=0, atol=.001):
        raise ValueError("La segmentación y el T1 no corresponden a la misma rejilla.")
    # AFNI puede quitar la oblicuidad del encabezado sin interpolar los
    # vóxeles del T1. Exigimos que se conserve la correspondencia por
    # índice. Aplicar el cambio de afín sin comprobarlo desplazaría DKT.
    cambio = nib.orientations.ornt_transform(nib.orientations.io_orientation(nativa.affine),
                                              nib.orientations.io_orientation(ref.affine))
    nativa = nativa.as_reoriented(cambio)
    etiquetas = etiquetas.as_reoriented(cambio)
    if (nativa.shape != ref.shape or not np.allclose(nib.affines.voxel_sizes(nativa.affine),
                                                     nib.affines.voxel_sizes(ref.affine), atol=.001)):
        raise ValueError("El T1 procesado tiene otra rejilla.")
    d = ref.get_fdata(dtype=np.float32)
    # Evaluar el intervalo no saturado, también cuando p5 escala a 8 bits.
    idx = np.flatnonzero((d > 0) & (d < np.max(d)))
    idx = idx[::max(1, len(idx) // 200000)]
    valores = nativa.get_fdata(dtype=np.float32).flat[idx]
    if len(idx) < 1000 or np.ptp(valores) == 0 or np.ptp(d.flat[idx]) == 0:
        raise ValueError("Faltan vóxeles con contraste para comprobar los índices.")
    correlacion = np.corrcoef(d.flat[idx], valores)[0, 1]
    if not np.isfinite(correlacion) or correlacion < .98:
        raise ValueError("No se pudo confirmar la correspondencia por índice entre ambos T1.")
    resultado = nib.Nifti1Image(np.asanyarray(etiquetas.dataobj), ref.affine)
    resultado.header.set_xyzt_units("mm")
    return resultado


def mascara_registrada_afni(t1, referencia, mascara, carpeta):
    """Lleva la máscara revisada en la rejilla RAS de hoy al marco anatómico de AFNI."""
    import nibabel as nib
    import numpy as np
    from nibabel.processing import resample_from_to
    from nibabel.spaces import vox2out_vox

    nativa = nib.load(t1)
    previa = nib.load(mascara)
    forma, affine = vox2out_vox((nativa.shape, nativa.affine), (2., 2., 2.))
    if previa.shape != forma or not np.allclose(affine, previa.affine, rtol=0, atol=.001):
        raise ValueError("La máscara revisada no corresponde al T1 seleccionado. Repite la comparación.")
    valores = np.asanyarray(previa.dataobj)
    if not valores.any() or not np.isin(valores, [0, 1]).all():
        raise ValueError("La revisión requiere una máscara binaria no vacía.")
    nativa_les = resample_from_to(previa, nativa, order=0)
    ajustada = etiquetas_en_anatomia(t1, referencia, nativa_les)
    volumen = np.sum(np.asanyarray(ajustada.dataobj)) * abs(np.linalg.det(ajustada.affine[:3,:3]))
    if not .85 <= volumen / (8 * valores.sum()) <= 1.15:
        raise ValueError("El volumen de la máscara cambió al pasar al marco de AFNI. Revisa el registro.")
    destino = os.path.join(carpeta, "mascara_registrada_afni.nii.gz")
    nib.save(ajustada, destino)
    return destino


def corteza_reporte(t1, datos, log):
    """DKT del T1 actual, sin reutilizar modelos de una sesión anterior."""
    import nibabel as nib

    programa = os.path.join(AQUI, "anatomia_individual.py")
    referencia = os.path.join(datos, "anat.nii.gz")
    clave = huella("corteza-v1", programa, huella_volumen(t1), huella_volumen(referencia))
    cache = os.path.join(CACHE, "corteza", clave)
    os.makedirs(cache, exist_ok=True)
    archivos = ("corteza.nii.gz", "anatomia.json")
    reutilizado = all(os.path.isfile(os.path.join(cache, n)) for n in archivos)
    if not reutilizado:
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            correr([PYD, programa, "--t1", t1, "--salida", temp, "--metodo", "auto", "--corteza"], log)
            meta = os.path.join(temp, "anatomia.json")
            with open(meta) as f:
                info = json.load(f)
            if info.get("superficie") != "fastsurfer":
                raise ValueError("Sin segmentación cortical.")
            etiquetas = nib.load(os.path.join(temp, "corteza.nii.gz"))
            corteza = etiquetas_en_anatomia(t1, referencia, etiquetas)
            nib.save(corteza, os.path.join(temp, "corteza.nii.gz"))
            info["alineacion"] = "Etiquetas corticales trasladadas por índice tras comprobar la orientación y la señal del T1 procesado."
            with open(meta, "w") as f:
                json.dump(info, f, ensure_ascii=False, allow_nan=False)
            for nombre in archivos:
                os.replace(os.path.join(temp, nombre), os.path.join(cache, nombre))
    for nombre in archivos:
        shutil.copyfile(os.path.join(cache, nombre), os.path.join(datos, nombre))
    return reutilizado


def procesar(caso):
    m = json.load(open(os.path.join(caso, "caso.json")))
    E = Estado(caso, plan(m))
    L = os.path.join(caso, "logs"); os.makedirs(L, exist_ok=True)
    blur = float(m.get("blur", 4))
    actual = [None]

    def etapa(eid, nombre_log=None):
        actual[0] = eid
        E.poner(eid, estado="corriendo", log=os.path.join(L, f"{nombre_log or eid}.log"))
        return E.etapa(eid)["log"]

    try:
        # 1) conversión ------------------------------------------------------------
        log = etapa("convertir")
        N = os.path.join(caso, "nifti"); os.makedirs(N, exist_ok=True)
        t1, _, _, _ = a_nifti(ruta_caso(caso, m["t1"]), os.path.join(N, "t1"), "t1", log)
        partes = ["T1"]
        avisos = []
        os.makedirs(os.path.join(N, "t1"), exist_ok=True)
        t1, aviso_t1 = t1_sin_saturar(t1, os.path.join(N, "t1"))
        if aviso_t1:
            avisos.append(aviso_t1)
        sin_orden = []
        for i, c in enumerate(m["corridas"]):
            E.poner("convertir", detalle=f"BOLD {i + 1} de {len(m['corridas'])}")
            b, js, _, _ = a_nifti(ruta_caso(caso, c["bold"]), os.path.join(N, f"bold{i}"), "bold", log)
            c["bold_nii"] = b
            meta = json.load(open(ruta_caso(caso, c["sidecar"]))) if c.get("sidecar") else (json.load(open(js)) if js else {})
            # TR y tiempos de corte del JSON se verifican antes de crear la clave del GLM.
            junto = re.sub(r"\.nii(\.gz)?$", ".json", ruta_caso(caso, c["bold"]))
            extra = json.load(open(junto)) if not meta and junto.endswith(".json") and os.path.exists(junto) else {}
            import nibabel as nib
            bi_ = nib.load(b)
            info = {**extra, **meta}
            tr = diseno.tr_segundos(bi_, info, c.get("tr"))
            c["meta"] = {k: info[k] for k in ("SliceTiming", "SliceEncodingDirection", "EchoTime") if k in info}
            c["meta"]["RepetitionTime"] = tr
            c["revision_pulsos"] = diseno.revisar_pulsos(c.get("sincronia"), bi_.shape[3], tr)
            if c["revision_pulsos"]["estado"] != "cumple":
                avisos.append(f"{c['nombre']}: {c['revision_pulsos']['detalle']}")
            c["protocolo"] = {"tr_s": tr,
                              "te_ms": round(1000 * info["EchoTime"], 1) if info.get("EchoTime") else None,
                              "voxel_mm": [round(float(z), 2) for z in bi_.header.get_zooms()[:3]],
                              "volumenes": int(bi_.shape[3]) if len(bi_.shape) > 3 else 1,
                              "campo_t": info.get("MagneticFieldStrength"),
                              "equipo": " ".join(x for x in (info.get("Manufacturer"), info.get("ManufacturersModelName")) if x) or None}
            if c.get("physlog") and c["dominio"] != "reposo":   # SCANPHYSLOG de Philips -> RETROICOR por volumen
                pl = ruta_caso(caso, c["physlog"])
                n_vol = c["protocolo"]["volumenes"]
                rf = os.path.join(N, f"retroicor{i}.1D")
                correr([PYD, os.path.join(AQUI, "retroicor.py"), "--log", pl, "--volumenes", str(n_vol),
                        "--tr", f"{float(c['meta']['RepetitionTime']):g}", "--salida", rf], log)
                c["retroicor"], c["retroicor_info"] = rf, json.load(open(rf.replace(".1D", ".json")))
                partes.append(f"fisiología {i + 1}")
                if c["retroicor_info"].get("aviso"):
                    avisos.append(f"{c['nombre']}: {c['retroicor_info']['aviso']}")
            inv = c.get("bold_inverso") or m.get("bold_inverso")
            if inv and c["dominio"] != "reposo":
                inv = ruta_caso(caso, inv)
                if not inv.endswith((".nii", ".nii.gz")):
                    inv = a_nifti(inv, os.path.join(N, f"bold_inverso{i}"), "bold", log)[0]
                c["blip_inverso"] = inv
            orden = c.get("orden_cortes") or m.get("orden_cortes")
            if "SliceTiming" not in c["meta"]:
                if orden in ORDENES:
                    mb = c.get("multibanda", m.get("multibanda", 1))
                    c["meta"]["SliceTiming"] = tiempos_corte(orden, bi_.shape[2], tr, mb)
                    c["meta"]["SliceEncodingDirection"] = "k"
                    c["meta"]["SliceTimingFuente"] = f"orden declarado ({orden.replace('_', ' ')})"
                else:
                    sin_orden.append(c["nombre"].split(" · ")[-1])
            tiempos = diseno.cortes_afni(bi_, c["meta"], tr)
            if tiempos:
                c["meta"].update(SliceTiming=tiempos, SliceEncodingDirection="k")
            if c["dominio"] != "reposo":
                if not c.get("events"):
                    raise ValueError(f"{c['nombre']} requiere events.tsv. Revisar la selección de corridas.")
                c["events_nii"] = ruta_caso(caso, c["events"])
                c["plan"] = mapas_de(c, i)
            elif inv or c.get("physlog"):
                avisos.append(f"{c['nombre']}: el preproceso de reposo no aplica blip ni RETROICOR")
            partes.append(f"BOLD {i + 1}")
        dwi = None
        if m.get("dwi"):
            d = m["dwi"]
            if isinstance(d, dict):
                dwi = (ruta_caso(caso, d["dwi"]), ruta_caso(caso, d["bval"]), ruta_caso(caso, d["bvec"]))
            else:
                n, _, b, v = a_nifti(ruta_caso(caso, d), os.path.join(N, "dwi"), "dwi", log)
                dwi = (n, b, v)
            partes.append("difusión")
        b0inv = None
        if m.get("b0_inverso"):
            b0inv = ruta_caso(caso, m["b0_inverso"])
            if not b0inv.endswith((".nii", ".nii.gz")):
                b0inv = a_nifti(b0inv, os.path.join(N, "b0_inverso"), "b0_inverso", log)[0]
        # Lesión real (no la simulada del demo): protege la zona perilesional en el recorte y sale del registro.
        lesion = None
        lesion_auto = m.get("lesion") == "auto"
        if lesion_auto:
            if m.get("flair"):
                partes.append("FLAIR (lesión automática)")
            else:
                lesion_auto = False
                avisos.append("se pidió la lesión automática pero falta el FLAIR")
        elif m.get("lesion") and m["lesion"] != "simulada":
            lesion = ruta_caso(caso, m["lesion"])
            if os.path.isdir(lesion) or not lesion.endswith((".nii", ".nii.gz")):
                lesion, _, _, _ = a_nifti(lesion, os.path.join(N, "lesion"), "t1", log)
            partes.append("lesión")
        elif not m.get("lesion"):
            avisos.append("sin máscara de lesión: no se miden distancias y el recorte usa FAST en todo el cerebro")
        if sin_orden:
            avisos.append("sin orden de cortes (Philips no lo guarda en el DICOM): no se corrige el tiempo de corte en "
                          + ", ".join(sin_orden))
        sin_desempeno = [c["nombre"].split(" · ")[-1] for c in m["corridas"]
                         if c["dominio"] != "reposo" and not (c.get("desempeno") or {}).get("hizo_tarea")]
        if sin_desempeno:
            avisos.append("falta registrar si el paciente hizo la tarea en " + ", ".join(sin_desempeno))
        E.poner("convertir", estado="aviso" if avisos else "listo",
                detalle=" · ".join(partes) + (". " + "; ".join(avisos) if avisos else ""))

        # 2) calidad ---------------------------------------------------------------
        etapa("calidad")
        import qc_bold
        filas_qc, txt = [], []
        for c in m["corridas"]:
            q = qc_bold.metricas(c["bold_nii"], tr=c["meta"]["RepetitionTime"])
            c["qc"] = q
            es_reposo = c["dominio"] == "reposo"
            c["bloqueada"] = es_reposo and not q["apto_reposo"]
            corto = c["nombre"].split(" · ")[0]
            if es_reposo:   # el filtro decide sólo en reposo; en tarea manda el GLM y su control de calidad
                txt.append(f"{corto}: autocorrelación {q['autocorr_lag1']:+.2f}, " + ("bloqueada" if c["bloqueada"] else "apta"))
            else:
                import nibabel as nib
                txt.append(f"{corto}: {nib.load(c['bold_nii']).shape[3]} volúmenes, TR {c['meta']['RepetitionTime']:g} s")
            for av in q.get("avisos_entrada", []):
                txt.append(f"{corto}: {av}")
        bloq = [c for c in m["corridas"] if c["bloqueada"]]
        entrada_mal = any(c["qc"].get("avisos_entrada") for c in m["corridas"])
        E.poner("calidad", estado="bloqueada" if bloq and len(bloq) == len(m["corridas"]) else ("aviso" if bloq or entrada_mal else "listo"),
                detalle=" · ".join(txt))

        # MP-PCA opcional (Ades-Aron 2021), sobre el BOLD crudo y antes de AFNI; se guarda en caché por serie.
        if m.get("mppca"):
            for i, c in enumerate(m["corridas"]):
                if c["dominio"] == "reposo" or c.get("bloqueada"):
                    continue
                CM = os.path.join(CACHE, "mppca", huella_volumen(c["bold_nii"])); os.makedirs(CM, exist_ok=True)
                sal = os.path.join(CM, "bold_mppca.nii.gz")
                if not os.path.exists(sal.replace(".nii.gz", ".json")):
                    E.poner("calidad", detalle=f"MP-PCA en {c['nombre']} (varios minutos)")
                    correr([PYD, os.path.join(AQUI, "mppca.py"), "--bold", c["bold_nii"], "--salida", sal], os.path.join(L, "calidad.log"))
                c["mppca"] = json.load(open(sal.replace(".nii.gz", ".json")))
                c["bold_nii"] = sal
                txt.append(f"{c['nombre'].split(' · ')[-1]}: MP-PCA, tSNR {c['mppca']['tsnr_antes']:g} → {c['mppca']['tsnr_despues']:g}")
            E.poner("calidad", detalle=" · ".join(txt))

        # 3) BIDS mínimo + fMRI por corrida -----------------------------------------
        B = os.path.join(caso, "bids"); os.makedirs(f"{B}/sub-caso/anat", exist_ok=True); os.makedirs(f"{B}/sub-caso/func", exist_ok=True)
        json.dump({"Name": "caso", "BIDSVersion": "1.8.0"}, open(f"{B}/dataset_description.json", "w"))
        enlazar(t1, f"{B}/sub-caso/anat/sub-caso_T1w.nii.gz")
        anat, mapas, resumenes, reposos = None, [], [], []
        for i, c in enumerate(m["corridas"]):
            eid = f"fmri{i}"
            if c["dominio"] == "reposo":
                if c["bloqueada"]:
                    E.poner(eid, estado="bloqueada", detalle="Serie sin fluctuaciones fisiológicas: no se procesa.")
                else:   # después de las tareas: necesita el T1 de AFNI y su registro al MNI
                    reposos.append((i, c))
                    E.poner(eid, detalle="En espera: se procesa después de las tareas.")
                continue
            log = etapa(eid)
            task = f"c{i:02d}{etiqueta(c.get('paradigma') or c['dominio']).replace('_', '')}"[:40]
            f = f"{B}/sub-caso/func/sub-caso_task-{task}"
            enlazar(c["bold_nii"], f + "_bold.nii.gz")
            shutil.copy(c["events_nii"], f + "_events.tsv")
            json.dump(c["meta"], open(f + "_bold.json", "w"))
            nombres = c.get("nombres") or {}
            clave = clave_tarea(c, t1, blur)
            dest = os.path.join(CACHE, "fmri", clave)
            res = os.path.join(dest, "sub-caso")
            if all(os.path.isfile(os.path.join(res, f)) for f in
                   ("resumen.json", "afni/stats.nii.gz", "afni/mascara.nii.gz", "afni/X.xmat.1D", "afni/anat.nii.gz")):
                E.poner(eid, reutilizado=True, detalle="Misma serie ya analizada: se reutiliza el GLM.")
            else:
                E.poner(eid, detalle="afni_proc: corrección de movimiento, registro al T1, GLM REML", log=os.path.join(res, "pipeline.log"))
                os.makedirs(dest, exist_ok=True)
                arg_n = ",".join(f"{k}={v}" for k, v in nombres.items())
                correr([PYA, FMRI, "--bids", B, "--sub", "caso", "--task", task, "--out", dest, "--hilos", str(HILOS),
                        "--blur", f"{blur:g}"] + (["--nombres", arg_n] if arg_n else [])
                       + (["--blip_inverso", c["blip_inverso"]] if c.get("blip_inverso") else [])
                       + (["--retroicor", c["retroicor"]] if c.get("retroicor") else []), log)
            r = json.load(open(os.path.join(res, "resumen.json")))
            if "contrastes" in r and [c["subbrick"] for c in r["contrastes"]] != [p["subbrick"] for p in c["plan"]]:
                raise ValueError("Los contrastes calculados y el plan de la corrida difieren.")
            if "semaforo" not in r:   # GLM en caché de antes de estas métricas: se calculan sobre lo guardado
                r.update(calidad_guardada(res, c, r))
            r["blur_mm"] = blur
            alertas = list(r.get("motivos_calidad") or []) + c["qc"].get("avisos_entrada", [])
            if c["revision_pulsos"]["estado"] != "cumple":
                alertas.append(c["revision_pulsos"]["detalle"])
            if (c.get("desempeno") or {}).get("hizo_tarea") != "si":
                alertas.append("Ejecución de la tarea incompleta, ausente o sin documentar.")
            if (c.get("desempeno") or {}).get("hizo_tarea") == "no" or (c.get("sincronia") or {}).get("detenida"):
                r["semaforo"] = "rojo"
            elif alertas and r.get("semaforo") == "verde":
                r["semaforo"] = "ambar"
            resumenes.append({"serie": c["nombre"], "bold": os.path.basename(f) + "_bold", "resumen": r, "revision_pulsos": c["revision_pulsos"], "desempeno": c.get("desempeno"), "dominio": c["dominio"],
                              "paradigma": c.get("paradigma"), "protocolo": c.get("protocolo"), "sincronia": c.get("sincronia"),
                              "mppca": c.get("mppca"), "retroicor": c.get("retroicor_info"),
                              "tipos": sorted({e["trial_type"] for e in __import__("csv").DictReader(open(c["events_nii"]), delimiter="\t")})})
            anat = anat or os.path.join(res, "afni", "anat.nii.gz")
            M = os.path.join(caso, "mapas"); os.makedirs(M, exist_ok=True)
            from scipy.stats import t as student
            for mp in c["plan"]:
                salida = os.path.join(M, f"t_{mp['lab']}.nii.gz")
                correr([f"{AFNI}/3dAFNItoNIFTI", "-overwrite", "-prefix", salida,
                        f"{res}/afni/stats.nii.gz[{mp['subbrick']}]"], log)
                mapas.append({**mp, "dominio": c["dominio"], "ruta": salida, "umbral": float(student.isf(0.0005, r["gl"])),
                              "gl": r["gl"], "avisos": alertas, "clave_glm": clave,
                              "serie": c["nombre"], "stats": f"{res}/afni/stats.nii.gz"})
            E.poner(eid, estado="aviso" if alertas else "listo", detalle=E.etapa(eid)["detalle"] if E.etapa(eid)["reutilizado"] else
                    f"tSNR {r['tsnr']:.0f} · movimiento medio {r['movimiento_medio_mm']:.2f} mm · "
                    f"{r['volumenes_censurados']} {'volumen censurado' if r['volumenes_censurados'] == 1 else 'volúmenes censurados'}")
        revisar_previa = m.get("origen_lesion") == "previa_registrada_revisada"
        if revisar_previa and anat:
            lesion = mascara_registrada_afni(t1, anat, lesion, N)
            revisar_previa = False
        rep_info = []
        for i, c in reposos:
            eid = f"fmri{i}"
            log = etapa(eid)
            mj = os.path.join(caso, "logs", f"meta_bold{i}.json")
            json.dump(c["meta"], open(mj, "w"))
            dest = os.path.join(CACHE, "reposo", huella(c["bold_nii"], t1, blur, c["meta"], "reposo-v3"))
            if all(os.path.isfile(os.path.join(dest, f)) for f in
                   ("errts.nii.gz", "resumen.json", "afni/censor_reposo_combined_2.1D", "anat.nii.gz", "mascara.nii.gz")):
                E.poner(eid, reutilizado=True, detalle="Misma serie ya preprocesada.")
            else:
                E.poner(eid, detalle="afni_proc: movimiento, registro al T1, sustancia blanca, LCR y pasa altas 0.01 Hz",
                        log=os.path.join(dest, "pipeline.log"))
                correr([PYA, os.path.join(AQUI, "p7_reposo.py"), "preproc", "--bold", c["bold_nii"], "--t1", t1, "--salida", dest,
                        "--meta", mj, "--blur", f"{blur:g}", "--hilos", str(HILOS)], log)
            anat = anat or os.path.join(dest, "anat.nii.gz")
            if revisar_previa:
                lesion = mascara_registrada_afni(t1, anat, lesion, N)
                revisar_previa = False
            E.poner(eid, detalle="Semillas MNI llevadas al paciente (FNIRT inverso); conectividad motor y lenguaje")
            CA = carpeta_anat(anat)
            CR = registro_mni(anat, CA, log, lesion)
            MR = os.path.join(caso, "mapas", f"reposo{i}")
            correr([PYD, "-W", "ignore", os.path.join(AQUI, "p7_reposo.py"), "mapas", "--dir", dest,
                    "--mni2t1", os.path.join(CR, "mni2t1_warp.nii.gz"), "--anat", anat, "--salida", MR], log, env_fsl())
            rj = json.load(open(os.path.join(MR, "reposo.json")))
            r = json.load(open(os.path.join(dest, "resumen.json")))
            resumenes.append({"serie": c["nombre"], "resumen": r, "dominio": "reposo", "protocolo": c["protocolo"],
                              "revision_pulsos": c["revision_pulsos"]})
            suf = "" if len(reposos) == 1 else str(i)
            for red, d in rj["redes"].items():
                mapas.append({"cond": red, "corrida": i + 1, "lab": f"reposo{suf}_{red}", "nombre": d["nombre"], "dominio": red, "fuente": "reposo",
                              "ruta": d["ruta"], "umbral": rj["z_umbral"], "serie": c["nombre"]})
            rep_info.append({"serie": c["nombre"], **{k: rj[k] for k in ("gl", "volumenes_usados", "lateralidad", "control", "z_umbral")},
                             "redes": [{"nombre": d["nombre"], "vol_ml": d["vol_ml"], "r_umbral": d["r_umbral"]} for d in rj["redes"].values()],
                             "tsnr": r["tsnr"], "mov": r["movimiento_medio_mm"], "censurados": r["volumenes_censurados"]})
            li = rj["lateralidad"]["global"]
            E.poner(eid, estado="listo" if rj["control"]["ok"] else "aviso",
                    detalle=(f"{rj['volumenes_usados']} volúmenes útiles · {rj['gl']} gl · LI reposo "
                             + (f"{li:+.2f} ({rj['lateralidad']['lado']})" if li is not None else "sin red suficiente")
                             + f" · manos r {rj['control']['r_manos_homotopica']:.2f}"
                             + ("" if rj["control"]["ok"] else " (baja: revisar movimiento)")))
        if not mapas:
            raise RuntimeError("ninguna corrida produjo mapas")
        nombres_unicos(mapas)
        log = etapa("inferencia")
        import estadistica
        inferencia = estadistica.inferir(mapas, os.path.join(caso, "estadistica"))
        if inferencia:
            E.poner("inferencia", estado="listo", detalle=f"{inferencia['pruebas']} pruebas bilaterales en "
                    f"{len(inferencia['contrastes'])} contrastes. FDR (BY, BH) y FWER (Holm).")
        else:
            E.poner("inferencia", estado="omitida", detalle="Sólo reposo. Las correlaciones son exploratorias.")
        umbral = mapas[0]["umbral"]
        shutil.copy(anat, os.path.join(caso, "anat.nii.gz")); anat = os.path.join(caso, "anat.nii.gz")
        if lesion_auto:   # borrador desde el FLAIR, en el marco del anat; se reutiliza si el FLAIR y el anat no cambian
            log = etapa("convertir")
            fl = ruta_caso(caso, m["flair"])
            if os.path.isdir(fl) or not fl.endswith((".nii", ".nii.gz")):
                fl = a_nifti(fl, os.path.join(N, "flair"), "t1", log)[0]
            CL = os.path.join(CACHE, "lesion", huella(huella_volumen(fl), huella_volumen(anat), "p8-v1"))
            previo = E.etapa("convertir").get("detalle") or ""
            if not os.path.exists(os.path.join(CL, "lesion.json")):
                E.poner("convertir", detalle=previo + ". Haciendo el borrador de la lesión desde el FLAIR")
                correr([PYD, os.path.join(AQUI, "p8_lesion.py"), "--flair", fl, "--anat", anat, "--salida", CL], log)
            info = json.load(open(os.path.join(CL, "lesion.json")))
            if info.get("lesion_ml"):
                lesion = os.path.join(CL, "lesion.nii.gz")
                E.poner("convertir", estado="aviso", detalle=previo
                        + f". Lesión automática desde el FLAIR ({info['lesion_ml']:g} mL, hemisferio {info['hemisferio']}): es un borrador, revisar")
            else:
                E.poner("convertir", estado="aviso", detalle=previo
                        + f". Lesión automática sin resultado: {info.get('motivo')}")

        # 4) parénquima ------------------------------------------------------------
        log = etapa("parenquima")
        CA = carpeta_anat(anat)
        if os.path.exists(os.path.join(CA, "parenquima.nii.gz")):
            E.poner("parenquima", reutilizado=True)
        else:
            E.poner("parenquima", detalle="FSL FAST: sustancia gris y blanca")
        par = segmentar(anat, CA, log)
        rescatado = 0.0
        cerebro = os.path.join(CA, "t1_brain.nii.gz")
        for mp in mapas:
            mp["par"] = mp["ruta"].replace(".nii.gz", "_par.nii.gz")
            cmd = [PYD, os.path.join(AQUI, "enmascarar.py"), "--tmap", mp["ruta"], "--mascara", par,
                   "--salida", mp["par"], "--umbral", f"{mp['umbral']}"]
            if lesion:
                cmd += ["--lesion", lesion] + (["--cerebro", cerebro] if os.path.exists(cerebro) else [])
            out = subprocess.run(cmd, capture_output=True, text=True)
            open(log, "a").write(out.stdout + out.stderr)
            if out.returncode:
                raise RuntimeError("falló el recorte al parénquima")
            r = json.loads(out.stdout.strip().splitlines()[-1])
            mp["recorte"] = r
            rescatado += (r.get("rescatado_fast_ml") or 0) + (r.get("rescatado_cluster_ml") or 0)
        E.poner("parenquima", estado="listo",
                detalle=("Segmentación ya hecha para este T1. " if E.etapa("parenquima")["reutilizado"] else "")
                + f"{len(mapas)} mapas recortados a sustancia gris y blanca"
                + (f"; a 15 mm de la lesión se usa el cerebro entero ({rescatado:.1f} mL conservados)" if lesion else ""))

        # Cada movimiento contra los otros: capa aparte. El mapa oficial, el bisturí y el DICOM no la usan.
        movimientos = None
        if m.get("entre_movimientos", True):
            try:
                movimientos = capa_movimientos(caso, m, mapas, par, cerebro, lesion, log)
            except Exception as e:  # noqa: BLE001  si falla, el reporte sale sin ella
                with open(log, "a") as f:
                    f.write(f"\ncapa entre movimientos omitida: {e}\n")

        # 5) lateralidad -----------------------------------------------------------
        leng = next((mp for mp in mapas if mp["dominio"] == "lenguaje" and mp.get("fuente") != "reposo"), None)
        lat = None
        if not leng and rep_info and rep_info[0]["lateralidad"]["global"] is not None:
            g = rep_info[0]["lateralidad"]
            E.poner("lateralidad", estado="aviso", detalle=f"Sin tarea de lenguaje. LI en reposo {g['global']:+.2f} ({g['lado']}), orientativo")
        elif not leng:
            E.poner("lateralidad", estado="omitida", detalle="No hay corrida de lenguaje.")
        else:
            log = etapa("lateralidad")
            LD = os.path.join(caso, "lateralidad"); os.makedirs(LD, exist_ok=True)
            CR = os.path.join(CA, "reg_lesion_" + huella_volumen(lesion)) if lesion else CA
            if all(os.path.exists(os.path.join(CR, r)) for r in REG_MNI):
                E.poner("lateralidad", reutilizado=True, detalle="Registro al MNI ya hecho; LI con bootstrap")
            else:
                E.poner("lateralidad", detalle="FSL FLIRT + FNIRT al MNI" + (" sin la lesión en la función de costo" if lesion else "")
                        + " y atlas Harvard-Oxford; LI con bootstrap")
            CR = registro_mni(anat, CA, log, lesion)
            for r in REG_MNI:
                enlazar(os.path.join(CR, r), os.path.join(LD, r))
            coef = os.path.join(LD, "coef_lenguaje.nii.gz")
            correr([f"{AFNI}/3dAFNItoNIFTI", "-overwrite", "-prefix", coef,
                    f"{leng['stats']}[{leng['subbrick'].replace('_Tstat', '_Coef')}]"], log)
            correr([PYD, os.path.join(AQUI, "p2_lateralidad.py"), "--tmap", leng["par"], "--t1", anat, "--salida", LD,
                    "--umbral", str(leng["umbral"]), "--coef", coef, "--sin_craneo"] + (["--lesion", lesion] if lesion else []), log)
            lat = os.path.join(LD, "lateralidad.json")
            LJ = json.load(open(lat))
            LJ.update(serie=leng["serie"], mapa=leng["nombre"], umbral=leng["umbral"])
            with open(lat, "w") as f:
                json.dump(LJ, f, ensure_ascii=False, indent=2)
            g = LJ["global"]
            vias = " · ".join(f"{k} {v['lado']}" for k, v in LJ.get("vias", {}).items())
            E.poner("lateralidad", estado="aviso" if g.get("aviso") or g["lado"] == "no evaluable" else "listo",
                    detalle=(f"LI {g['li_bootstrap']:+.2f} · " if g["li_bootstrap"] is not None and g["lado"] != "no evaluable" else "")
                    + g["lado"] + (f" ({g['aviso']})" if g.get("aviso") else "") + (f" · vías: {vias}" if vias else ""))

        # Segunda vía con FSL: capa aparte. El mapa oficial, el bisturí y el DICOM siguen saliendo de AFNI.
        sv = None
        if not m.get("segunda_via", True):
            E.poner("fsl", estado="omitida", detalle="Apagada en el caso.")
        elif not any(mp.get("fuente") != "reposo" for mp in mapas):
            E.poner("fsl", estado="omitida", detalle="No hay corridas de tarea.")
        else:
            log = etapa("fsl")
            E.poner("fsl", detalle="FEAT: MCFLIRT, FILM y registro BBR al T1; después, acuerdo con AFNI")
            try:
                sv = segunda_via(caso, m, mapas, anat, par, CA, lesion, blur,
                                 os.path.join(caso, "lateralidad", "rois_t1.nii.gz") if lat else None, log)
            except Exception as e:  # noqa: BLE001  si FEAT falla, el reporte sale con AFNI y lo dice
                with open(log, "a") as f:
                    f.write(f"\nsegunda vía sin resultado: {e}\n")
                sv = {"error": True, "corridas": [], "mapas": {}, "omitidas": []}
            comp = {k: v for k, v in (sv or {}).get("mapas", {}).items() if v.get("comparable")}
            if sv is None:
                E.poner("fsl", estado="omitida", detalle="Ninguna corrida de tarea dejó un mapa que comparar.")
            elif sv.get("error"):
                E.poner("fsl", estado="aviso", detalle="FEAT no terminó. El reporte usa sólo AFNI.")
            elif not comp:
                E.poner("fsl", estado="aviso", detalle="Sin corridas comparables: " + "; ".join(
                    [o["motivo"] for o in sv["omitidas"]] + [f"{c['serie']}: los registros difieren {c['desfase_mm']:g} mm"
                                                             for c in sv["corridas"] if not c["comparable"]]))
            else:
                parcial = len(comp) < len(sv["mapas"]) or sv["omitidas"]
                discorde = [v["nombre"] for v in comp.values() if v.get("li") and not v["li"]["coinciden"]]
                E.poner("fsl", estado="aviso" if parcial or discorde else "listo",
                        detalle=("Mismas corridas ya analizadas. " if all(c["reutilizada"] for c in sv["corridas"]) else "")
                        + " · ".join(f"{v['nombre']}: ambos {v['ambos_ml']:g} mL, sólo AFNI {v['solo_afni_ml']:g}, sólo FSL {v['solo_fsl_ml']:g}"
                                     for v in comp.values())
                        + (f". Lateralidad distinta en {', '.join(discorde)}" if discorde else ""))

        # 6) tractos ---------------------------------------------------------------
        trac = None
        if not dwi:
            E.poner("tractos", estado="omitida", detalle="Sin difusión en este caso.")
        else:
            log = etapa("tractos")
            clave = huella(dwi[0], dwi[1], dwi[2], t1, huella_volumen(anat), b0inv or "", "eddy-v1")
            trac = os.path.join(CACHE, "tractos", clave)
            mt = os.path.join(trac, "metricas.json")
            # Las corridas previas a los filtros de línea media y de cerebelo se repiten (eddy y el atlas quedan en caché).
            if os.path.exists(mt) and {"linea_media", "cerebelo"} <= set(json.load(open(mt))):
                E.poner("tractos", reutilizado=True)
            else:
                E.poner("tractos", detalle=("FSL topup y eddy" if b0inv else "FSL eddy") + ", luego DIPY: tensor, CSD y seguimiento probabilístico del CST y el arqueado",
                        log=os.path.join(trac, "log.txt"))
                os.makedirs(trac, exist_ok=True)
                correr([PYD, "-W", "ignore", os.path.join(AQUI, "p3_tractos.py"), "--dwi", dwi[0], "--bval", dwi[1],
                        "--bvec", dwi[2], "--t1", t1, "--marco", anat, "--salida", trac, "--hilos", str(HILOS)] + (["--b0_inverso", b0inv] if b0inv else []), log)
            enlazar(trac, os.path.join(caso, "tractos"))
            met = json.load(open(os.path.join(trac, "metricas.json")))["tractos"]
            E.poner("tractos", estado="listo", detalle=(("Misma difusión ya procesada. " if E.etapa("tractos")["reutilizado"] else "")
                    + " · ".join(f"{k.replace('_', ' ')} {v.get('fibras', 0)}" for k, v in met.items())))

        # 7) bisturí virtual -------------------------------------------------------
        log = etapa("bisturi")
        BI = os.path.join(caso, "bisturi"); os.makedirs(BI, exist_ok=True)
        json.dump({"mapas": mapas}, open(os.path.join(BI, "mapas.json"), "w"), ensure_ascii=False)
        args = [PYD, "-W", "ignore", os.path.join(AQUI, "p6_bisturi.py"), "--anat", anat, "--parenquima", par,
                "--entradas", os.path.join(BI, "mapas.json"), "--salida", BI, "--umbral", f"{umbral}"]
        if trac:
            args += ["--tractos", trac]
        if m.get("lesion") == "simulada":
            args += ["--simular"]
        elif lesion:
            args += ["--lesion", lesion]
        correr(args, log)
        bi = json.load(open(os.path.join(BI, "bisturi.json")))
        if bi["lesion"]:
            altos = [e["nombre"] for e in bi["estructuras"] if e["riesgo"] == "alto"]
            E.poner("bisturi", estado="aviso" if altos else "listo",
                    detalle=(f"Lesión {'simulada ' if bi['lesion']['simulada'] else ''}de {bi['lesion']['vol_ml']:g} mL · "
                             + (f"a menos de 5 mm: {', '.join(altos)}" if altos else "sin contactos medidos a menos de 5 mm, sin inferir un margen seguro")))
        else:
            E.poner("bisturi", estado="listo", detalle=f"Sin lesión marcada: {len(bi['estructuras'])} estructuras para medir en vivo en el visor")

        # 7') tractos con DSI Studio: capa aparte, no cambia los tractos, el bisturí ni el DICOM ----
        dsi = None
        import p10_dsi
        puede, falta = p10_dsi.instalado() if trac and m.get("segunda_tractos", True) else (False, "")
        if not trac:
            E.poner("dsi", estado="omitida", detalle="Sin difusión en este caso.")
        elif not m.get("segunda_tractos", True):
            E.poner("dsi", estado="omitida", detalle="Apagada en este caso.")
        elif not puede:
            E.poner("dsi", estado="omitida", detalle=falta[0].upper() + falta[1:] + ".")
        else:
            log = etapa("dsi")
            try:
                dsi = segunda_tractos(caso, m, trac, dwi, t1, anat, os.path.join(BI, bi["lesion"]["archivo"]) if bi["lesion"] else None, log)
                with open(dsi) as f:
                    ds = json.load(f)
                hay = [v for v in ds["vias"] if v["fibras"]]
                flojas = [p10_dsi.minuscula(c["nombre"]) for c in ds["comparacion"] if c.get("acuerdo") != "alto"]
                E.poner("dsi", estado="aviso" if flojas or len(hay) < len(ds["vias"]) else "listo", reutilizado=ds["reutilizado"],
                        detalle=f"{len(hay)} de {len(ds['vias'])} haces con fibras"
                        + (f". No coinciden del todo: {', '.join(flojas)}" if flojas else ". Coinciden con los de Elocuente"))
            except Exception as e:  # noqa: BLE001  es una segunda opinión: si falla, el reporte sale sin ella
                dsi = None
                with open(log, "a") as f:
                    f.write(f"\nsegunda opinión de los tractos omitida: {e}\n")
                E.poner("dsi", estado="aviso", detalle="DSI Studio no terminó. El reporte usa sólo los tractos de Elocuente.")

        # 8) DICOM -----------------------------------------------------------------
        log = etapa("dicom")
        D = os.path.join(caso, "dicom")
        shutil.rmtree(D, ignore_errors=True)
        args = [PYH, os.path.join(AQUI, "p4_dicom.py"), "--t1", anat, "--salida", D, "--cluster_mm3", "0",
                "--paciente", m.get("paciente") or f"ANON^{m.get('etiqueta', 'CASO')}", "--id", m.get("etiqueta", "CASO")]
        for mp in mapas:
            args += ["--mapa", f"{mp['nombre']}={mp['par']}:{mp['umbral']}"]
        if trac:
            met = json.load(open(os.path.join(trac, "metricas.json")))["tractos"]
            for k, v in met.items():
                if v.get("fibras"):
                    args += ["--tracto", f"{k}={trac}/densidad_{k}.nii.gz"]
        if bi["lesion"]:
            args += ["--lesion", os.path.join(BI, bi["lesion"]["archivo"])]
        correr(args, log)
        n = sum(len(os.listdir(os.path.join(D, s))) for s in os.listdir(D))
        E.poner("dicom", estado="listo", detalle=f"{len(os.listdir(D))} series, {n} imágenes")

        # 9) reporte ---------------------------------------------------------------
        log = etapa("reporte")
        R = os.path.join(caso, "reporte"); os.makedirs(R, exist_ok=True)
        shutil.copy(os.path.join(REPORTE, "index.html"), R)
        for extra in ("niivue.umd.js",):
            if os.path.exists(os.path.join(REPORTE, extra)):
                shutil.copy(os.path.join(REPORTE, extra), R)
        qc_extra = []
        for q in m.get("qc_extra", []):
            qc_extra.append({"serie": q["serie"], **json.load(open(ruta_caso(caso, q["qc"])))})
        for c in m["corridas"]:
            if c["dominio"] == "reposo" and c.get("bloqueada"):
                qc_extra.append({"serie": c["nombre"], **c["qc"]})
        mriqc_incompleto = False
        if m.get("mriqc") is True:
            E.poner("reporte", detalle="Calculando métricas de calidad con MRIQC")
            try:
                correr([PYD, os.path.join(AQUI, "mriqc_caso.py"), caso, "--nprocs", "8"], log)
            except RuntimeError:
                mriqc_incompleto = True
        json.dump({"mapas": mapas, "resumenes": resumenes, "qc_extra": qc_extra, "reposo": rep_info, "inferencia": inferencia,
                   "mriqc_incompleto": mriqc_incompleto, "origen_lesion": m.get("origen_lesion")}, open(os.path.join(caso, "para_reporte.json"), "w"),
                  indent=1, ensure_ascii=False)
        args = [PYD, os.path.join(AQUI, "p5_reporte.py"), "--anat", anat, "--entradas", os.path.join(caso, "para_reporte.json"),
                "--parenquima", par, "--dicom", D, "--salida", R, "--umbral", f"{umbral}",
                "--mriqc", os.path.join(caso, "mriqc"),
                "--caso", m.get("descripcion") or f"Caso {m.get('etiqueta', '')}".strip()]
        if lesion_auto and lesion:
            args += ["--lesion_borrador"]
        if sv:
            with open(os.path.join(caso, "segunda_via.json"), "w") as f:
                json.dump(sv, f, indent=1, ensure_ascii=False)
            args += ["--segunda", os.path.join(caso, "segunda_via.json")]
        if movimientos:
            args += ["--movimientos", movimientos]
        # Zonas ciegas: dónde la ausencia de activación no significa nada (caída de señal, tSNR bajo, cavidad).
        dirs_afni = list(dict.fromkeys(os.path.dirname(mp["stats"]) for mp in mapas if mp.get("stats")))
        if dirs_afni:
            ZC = os.path.join(caso, "zonas_ciegas")
            correr([PYD, os.path.join(AQUI, "zonas_ciegas.py"), "--afni", *dirs_afni, "--anat", anat, "--salida", ZC,
                    "--parenquima", par, "--csf", os.path.join(CA, "fast_pve_0.nii.gz"),
                    "--nombres", *[next(mp["serie"] for mp in mapas if os.path.dirname(mp.get("stats", "")) == d) for d in dirs_afni]]
                   + (["--lesion", lesion] if lesion else [])
                   + (["--rois", os.path.join(caso, "lateralidad", "rois_t1.nii.gz")] if lat else []), log)
            args += ["--zonas", ZC]
            # Robustez: variantes del análisis sobre el registro ya hecho (las series quedan en la caché del GLM).
            if m.get("robustez", True) and blur == 4:
                rob = []
                for d in dirs_afni:
                    subs = [mp["subbrick"] for mp in mapas if os.path.dirname(mp.get("stats", "")) == d and mp.get("subbrick")]
                    RB = os.path.join(caso, "robustez", os.path.basename(os.path.dirname(os.path.dirname(d))))
                    E.poner("reporte", detalle=f"Mapa de robustez: 6 variantes del análisis ({len(rob) + 1} de {len(dirs_afni)})")
                    try:
                        correr([PYD, os.path.join(AQUI, "robustez.py"), "--afni", d, "--subbrick", *dict.fromkeys(subs), "--salida", RB]
                               + (["--rois", os.path.join(caso, "lateralidad", "rois_t1.nii.gz")] if lat else []), log)
                        rob.append(RB)
                    except Exception as e:   # la robustez es una capa extra: si falla, el reporte sale sin ella
                        with open(log, "a") as f:
                            f.write(f"\nrobustez omitida en {d}: {e}\n")
                if rob:
                    args += ["--robustez", *rob]
        # Atlas Harvard-Oxford en el paciente para nombrar giros, si ya hay registro al MNI (lo hace la lateralidad).
        RG = os.path.join(CA, "reg_lesion_" + huella_volumen(lesion)) if lesion else CA
        if os.path.exists(os.path.join(RG, "mni2t1_warp.nii.gz")):
            hot = os.path.join(RG, "ho_t1.nii.gz")
            if not os.path.exists(hot):
                correr([PYD, os.path.join(AQUI, "atlas_sujeto.py"), "--t1", anat, "--warp",
                        os.path.join(RG, "mni2t1_warp.nii.gz"), "--salida", hot], log, env_fsl())
            args += ["--atlas", hot]
        if lat:
            args += ["--lat", lat]
        if trac:
            args += ["--tractos", trac]
        if dsi:
            args += ["--segunda_tractos", dsi]
        if m.get("limites"):
            args += ["--limites", m["limites"]]
        args += ["--bisturi", BI, "--manifiesto", os.path.join(caso, "caso.json")]
        correr(args, log)
        detalle = "Visor 3D, bisturí virtual, lateralidad" + (", reposo" if rep_info else "") + " y control de calidad"
        estado_reporte = "aviso" if mriqc_incompleto else "listo"
        if mriqc_incompleto:
            detalle += ". MRIQC no terminó. Revisa el control de calidad de AFNI."
        if m.get("corteza") is True:
            E.poner("reporte", detalle="Preparando la corteza DKT del T1 de esta sesión con FastSurfer")
            try:
                reutilizada = corteza_reporte(t1, os.path.join(R, "datos"), log)
                detalle += ". Corteza individual DKT" + (" recuperada de la caché" if reutilizada else " con FastSurfer")
            except Exception:
                estado_reporte = "aviso"
                detalle += ". No se pudo verificar la corteza DKT. Se conserva la vista de intensidad T1."
        E.poner("reporte", estado=estado_reporte, detalle=detalle)
        E.d.update(estado="listo", fin=time.time(), reporte="reporte/index.html")
        E.guardar()
    except Exception as ex:  # noqa: BLE001
        traceback.print_exc()
        if actual[0]:
            E.poner(actual[0], estado="error", detalle=str(ex))
        E.d.update(estado="error", error=str(ex), fin=time.time())
        E.guardar()
        sys.exit(1)


# ---------------------------------------------------------------- demo
def manifiesto_demo():
    B, s = DEMO_BIDS, "sub-07/ses-test"
    return {
        "etiqueta": "DEMO-DS114-07", "blur": 4, "paciente": "DEMO^DS000114 SUB07",
        "descripcion": "Voluntario sano, OpenNeuro ds000114 sujeto 07, 1.5 T (datos públicos CC0)",
        "t1": f"{B}/{s}/anat/sub-07_ses-test_T1w.nii.gz",
        "corridas": [
            {"nombre": "Lenguaje · generación encubierta de verbos", "dominio": "lenguaje", "paradigma": "verbos",
             "bold": f"{B}/{s}/func/sub-07_ses-test_task-covertverbgeneration_bold.nii.gz",
             "events": f"{B}/task-covertverbgeneration_events.tsv", "sidecar": f"{B}/task-covertverbgeneration_bold.json",
             "tr": 2.5, "nombres": {"Task": "Verbos"}},
            {"nombre": "Motor · dedos, pie y labios", "dominio": "motor", "paradigma": "motor",
             "bold": f"{B}/{s}/func/sub-07_ses-test_task-fingerfootlips_bold.nii.gz",
             "events": f"{B}/task-fingerfootlips_events.tsv", "sidecar": f"{B}/task-fingerfootlips_bold.json",
             "tr": 2.5, "nombres": {"Finger": "Dedos", "Foot": "Pie", "Lips": "Labios"}}],
        "dwi": {"dwi": f"{B}/{s}/dwi/sub-07_ses-test_dwi.nii.gz", "bval": f"{B}/dwi.bval", "bvec": f"{B}/dwi.bvec"},
        "lesion": "simulada",
        # QC de un reposo propio del Ingenia 3T (opcional): un json de qc_bold.py en la caché
        "qc_extra": [{"serie": "Reposo Ingenia 3T (otro caso, anonimizado)", "qc": q} for q in [f"{CACHE}/qc_reposo_ingenia.json"] if os.path.exists(q)],
        "limites": "Datos públicos de un voluntario sano (OpenNeuro ds000114, CC0), adquiridos en 1.5 T fuera de este hospital. "
                   "Sin corrección de corrientes de Foucault ni de distorsión en la difusión. El LI de una sola tarea no sustituye "
                   "el Wada ni el mapeo cortical directo; la ausencia de fibras no prueba la ausencia del haz. "
                   "La lesión es una esfera simulada para demostrar el bisturí virtual; el voluntario no tiene lesión.",
    }


def sembrar_demo():
    """Calienta la caché con las entradas actuales sin atribuir análisis antiguos a otra anatomía."""
    os.makedirs(CACHE, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE, prefix="demo-") as d:
        with open(os.path.join(d, "caso.json"), "w") as f:
            json.dump({**manifiesto_demo(), "robustez": False}, f)
        procesar(d)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sembrar-demo"]:
        sembrar_demo()
    elif len(sys.argv) == 2:
        procesar(os.path.abspath(sys.argv[1]))
    else:
        sys.exit(__doc__)

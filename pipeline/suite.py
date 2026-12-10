#!/usr/bin/env python3
"""Elocuente: orquestador de la suite prequirúrgica para un caso. Lo lanza el servidor de análisis.

Lee CASO/caso.json, corre las etapas en orden y escribe CASO/estado.json después de cada cambio,
que es lo que la consola consulta para pintar el avance.

Etapas: convertir (DICOM a NIfTI) → calidad (BOLD crudo) → fMRI por corrida (AFNI) → parénquima
(FSL FAST) → lateralidad (FNIRT + LI bootstrap) → tractos (DIPY) → bisturí virtual (distancias a la lesión)
→ DICOM → reporte.

Caché: lo caro (GLM, FAST + FNIRT, tractografía) se guarda en ~/casos/suite_cache por huella de la
entrada. Si llega la misma serie otra vez se reutiliza y la etapa lo dice («misma entrada»).

caso.json:
  {"id": "…", "etiqueta": "VOL01", "blur": 4,
   "t1": "entradas/t1",                       carpeta DICOM, zip o NIfTI (rutas relativas al caso o absolutas)
   "corridas": [{"nombre": "Lenguaje · palabras", "dominio": "lenguaje|motor|visual|reposo",
                 "bold": "entradas/bold_0", "events": "entradas/bold_0_events.tsv",
                 "sidecar": opcional .json BIDS, "tr": 2.0, "nombres": {"Task": "Verbos"}}],
   "dwi": "entradas/dwi" | {"dwi": …, "bval": …, "bvec": …} | null,
   "b0_inverso": "entradas/b0_pa",            opcional: b0 con la fase invertida, para topup
   "lesion": "entradas/lesion.nii.gz" | "simulada",  opcional: máscara de la lesión en el espacio del T1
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


# ---------------------------------------------------------------- caso
REG_MNI = ["mni2t1_warp.nii.gz", "t12mni.mat", "t12mni_warp.nii.gz"]


def registro_mni(anat, CA, log):
    """T1 -> MNI152 (BET + FLIRT + FNIRT) y su inversa, en la caché del T1; la comparten lateralidad y reposo."""
    if all(os.path.exists(os.path.join(CA, r)) for r in REG_MNI):
        return
    mni = f"{FSL}/data/standard/MNI152_T1_1mm_brain.nii.gz"
    correr(f"bet '{anat}' '{CA}/t1_brain_mni' -R -f 0.35 && "
           f"flirt -in '{CA}/t1_brain_mni' -ref {mni} -omat '{CA}/t12mni.mat' -dof 12 && "
           f"fnirt --in='{anat}' --aff='{CA}/t12mni.mat' --config=T1_2_MNI152_2mm --cout='{CA}/t12mni_warp' && "
           f"invwarp -w '{CA}/t12mni_warp' -o '{CA}/mni2t1_warp' -r '{anat}'", log, env_fsl())


def plan(m):
    etapas = [{"id": "convertir", "nombre": "Recibir y convertir a NIfTI"},
              {"id": "calidad", "nombre": "Control de calidad del BOLD"}]
    for i, c in enumerate(m["corridas"]):
        etapas.append({"id": f"fmri{i}", "nombre": f"fMRI · {c['nombre']}", "dominio": c["dominio"]})
    etapas += [{"id": "parenquima", "nombre": "Parénquima y recorte de mapas"},
               {"id": "lateralidad", "nombre": "Lateralidad del lenguaje"},
               {"id": "tractos", "nombre": "Tractografía"},
               {"id": "bisturi", "nombre": "Bisturí virtual: distancias a la lesión"},
               {"id": "dicom", "nombre": "Series DICOM para PACS y navegación"},
               {"id": "reporte", "nombre": "Reporte"}]
    for e in etapas:
        e.update(estado="pendiente", detalle="", reutilizado=False)
    return etapas


def mapas_de(c):
    """Condiciones de la corrida que se dibujan, con el sub-brick t de AFNI que corresponde."""
    import csv
    ev = list(csv.DictReader(open(c["events_nii"]), delimiter="\t"))
    tipos = list(dict.fromkeys(e["trial_type"] for e in ev))
    nombres = c.get("nombres") or {}
    tareas = [t for t in tipos if not t.lower().startswith("control")]
    # Tarea contra control activo (p. ej. palabras − símbolo) sólo si hay una tarea y un control; si no,
    # cada condición contra el reposo, que es el mapa motor clínico habitual (también en somatotopía).
    contra_control = len(tareas) == 1 and len(tipos) > 1
    out = []
    for t in tareas:
        lab = etiqueta(nombres.get(t, t)).lower()
        sub = f"{lab}_vs_resto#0_Tstat" if contra_control else f"{lab}#0_Tstat"
        out.append({"cond": t, "lab": lab, "nombre": nombres.get(t) or bonito(t), "subbrick": sub})
    return out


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
        for i, c in enumerate(m["corridas"]):
            E.poner("convertir", detalle=f"BOLD {i + 1} de {len(m['corridas'])}")
            b, js, _, _ = a_nifti(ruta_caso(caso, c["bold"]), os.path.join(N, f"bold{i}"), "bold", log)
            c["bold_nii"] = b
            meta = json.load(open(ruta_caso(caso, c["sidecar"]))) if c.get("sidecar") else (json.load(open(js)) if js else {})
            tr_dicom = meta.get("RepetitionTime")
            if tr_dicom and c.get("tr") and abs(tr_dicom - c["tr"]) / c["tr"] > 0.01:
                avisos.append(f"{c['nombre']}: TR del DICOM {tr_dicom:g} s y de la app {c['tr']:g} s")
            c["meta"] = {k: meta[k] for k in ("RepetitionTime", "SliceTiming", "EchoTime") if k in meta}
            c["meta"].setdefault("RepetitionTime", c.get("tr") or 2.0)
            if c.get("events"):
                c["events_nii"] = ruta_caso(caso, c["events"])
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
        E.poner("convertir", estado="aviso" if avisos else "listo",
                detalle=" · ".join(partes) + (". " + "; ".join(avisos) if avisos else ""))

        # 2) calidad ---------------------------------------------------------------
        etapa("calidad")
        import qc_bold
        filas_qc, txt = [], []
        for c in m["corridas"]:
            q = qc_bold.metricas(c["bold_nii"])
            c["qc"] = q
            es_reposo = c["dominio"] == "reposo"
            c["bloqueada"] = es_reposo and not q["apto_reposo"]
            corto = c["nombre"].split(" · ")[0]
            if es_reposo:   # el filtro decide sólo en reposo; en tarea manda el GLM y su control de calidad
                txt.append(f"{corto}: autocorrelación {q['autocorr_lag1']:+.2f}, " + ("bloqueada" if c["bloqueada"] else "apta"))
            else:
                import nibabel as nib
                txt.append(f"{corto}: {nib.load(c['bold_nii']).shape[3]} volúmenes, TR {c['meta']['RepetitionTime']:g} s")
        bloq = [c for c in m["corridas"] if c["bloqueada"]]
        E.poner("calidad", estado="bloqueada" if bloq and len(bloq) == len(m["corridas"]) else ("aviso" if bloq else "listo"),
                detalle=" · ".join(txt))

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
            if not c.get("events_nii"):
                E.poner(eid, estado="omitida", detalle="Falta el events.tsv de la corrida.")
                continue
            log = etapa(eid)
            task = f"c{i:02d}{etiqueta(c.get('paradigma') or c['dominio']).replace('_', '')}"[:40]
            f = f"{B}/sub-caso/func/sub-caso_task-{task}"
            enlazar(c["bold_nii"], f + "_bold.nii.gz")
            shutil.copy(c["events_nii"], f + "_events.tsv")
            json.dump(c["meta"], open(f + "_bold.json", "w"))
            nombres = c.get("nombres") or {}
            clave = huella(c["bold_nii"], c["events_nii"], blur, nombres, c["meta"])
            dest = os.path.join(CACHE, "fmri", clave)
            res = os.path.join(dest, "sub-caso")
            if os.path.exists(os.path.join(res, "resumen.json")):
                E.poner(eid, reutilizado=True, detalle="Misma serie ya analizada: se reutiliza el GLM.")
            else:
                E.poner(eid, detalle="afni_proc: corrección de movimiento, registro al T1, GLM REML", log=os.path.join(res, "pipeline.log"))
                os.makedirs(dest, exist_ok=True)
                arg_n = ",".join(f"{k}={v}" for k, v in nombres.items())
                correr([PYA, FMRI, "--bids", B, "--sub", "caso", "--task", task, "--out", dest, "--hilos", str(HILOS),
                        "--blur", f"{blur:g}"] + (["--nombres", arg_n] if arg_n else []), log)
            r = json.load(open(os.path.join(res, "resumen.json")))
            resumenes.append({"serie": c["nombre"], "resumen": r})
            anat = anat or os.path.join(res, "afni", "anat.nii.gz")
            M = os.path.join(caso, "mapas"); os.makedirs(M, exist_ok=True)
            for mp in mapas_de(c):
                salida = os.path.join(M, f"t_{mp['lab']}.nii.gz")
                correr([f"{AFNI}/3dAFNItoNIFTI", "-overwrite", "-prefix", salida,
                        f"{res}/afni/stats.nii.gz[{mp['subbrick']}]"], log)
                mapas.append({**mp, "dominio": c["dominio"], "ruta": salida, "umbral": float(r["picos"]["umbral_t"]),
                              "serie": c["nombre"]})
            E.poner(eid, estado="listo", detalle=E.etapa(eid)["detalle"] if E.etapa(eid)["reutilizado"] else
                    f"tSNR {r['tsnr']:.0f} · movimiento medio {r['movimiento_medio_mm']:.2f} mm · "
                    f"{r['volumenes_censurados']} {'volumen censurado' if r['volumenes_censurados'] == 1 else 'volúmenes censurados'}")
        rep_info = []
        for i, c in reposos:
            eid = f"fmri{i}"
            log = etapa(eid)
            mj = os.path.join(caso, "logs", f"meta_bold{i}.json")
            json.dump(c["meta"], open(mj, "w"))
            dest = os.path.join(CACHE, "reposo", huella(c["bold_nii"], t1, blur, c["meta"], "reposo-v2"))
            if os.path.exists(os.path.join(dest, "errts.nii.gz")):
                E.poner(eid, reutilizado=True, detalle="Misma serie ya preprocesada.")
            else:
                E.poner(eid, detalle="afni_proc: movimiento, registro al T1, sustancia blanca, LCR y pasa altas 0.01 Hz",
                        log=os.path.join(dest, "pipeline.log"))
                correr([PYA, os.path.join(AQUI, "p7_reposo.py"), "preproc", "--bold", c["bold_nii"], "--t1", t1, "--salida", dest,
                        "--meta", mj, "--blur", f"{blur:g}", "--hilos", str(HILOS)], log)
            anat = anat or os.path.join(dest, "anat.nii.gz")
            E.poner(eid, detalle="Semillas MNI llevadas al paciente (FNIRT inverso); conectividad motor y lenguaje")
            CA = os.path.join(CACHE, "anat", huella_volumen(anat)); os.makedirs(CA, exist_ok=True)
            registro_mni(anat, CA, log)
            MR = os.path.join(caso, "mapas", f"reposo{i}")
            correr([PYD, "-W", "ignore", os.path.join(AQUI, "p7_reposo.py"), "mapas", "--dir", dest,
                    "--mni2t1", os.path.join(CA, "mni2t1_warp.nii.gz"), "--anat", anat, "--salida", MR], log, env_fsl())
            rj = json.load(open(os.path.join(MR, "reposo.json")))
            r = json.load(open(os.path.join(dest, "resumen.json")))
            resumenes.append({"serie": c["nombre"], "resumen": r})
            suf = "" if len(reposos) == 1 else str(i)
            for red, d in rj["redes"].items():
                mapas.append({"cond": red, "lab": f"reposo{suf}_{red}", "nombre": d["nombre"], "dominio": red, "fuente": "reposo",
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
        umbral = mapas[0]["umbral"]
        shutil.copy(anat, os.path.join(caso, "anat.nii.gz")); anat = os.path.join(caso, "anat.nii.gz")

        # 4) parénquima ------------------------------------------------------------
        log = etapa("parenquima")
        CA = os.path.join(CACHE, "anat", huella_volumen(anat)); os.makedirs(CA, exist_ok=True)
        par = os.path.join(CA, "parenquima.nii.gz")
        if os.path.exists(par):
            E.poner("parenquima", reutilizado=True)
        else:
            E.poner("parenquima", detalle="FSL BET + FAST: sustancia gris y blanca")
            correr(f"bet '{anat}' '{CA}/t1_brain' -R -f 0.35 && fast -t 1 -n 3 -o '{CA}/fast' '{CA}/t1_brain.nii.gz'", log, env_fsl())
            correr([PYD, "-c", f"""
import nibabel as nib, numpy as np
from scipy.ndimage import binary_opening, label
g=nib.load('{CA}/fast_pve_1.nii.gz'); m=(g.get_fdata()+nib.load('{CA}/fast_pve_2.nii.gz').get_fdata())>0.5
m=binary_opening(m); l,n=label(m); m=l==np.argmax(np.bincount(l.ravel())[1:])+1
nib.save(nib.Nifti1Image(m.astype(np.uint8),g.affine),'{par}')"""], log)
        quitado = []
        for mp in mapas:
            mp["par"] = mp["ruta"].replace(".nii.gz", "_par.nii.gz")
            out = subprocess.run([PYD, os.path.join(AQUI, "enmascarar.py"), "--tmap", mp["ruta"], "--mascara", par,
                                  "--salida", mp["par"], "--umbral", f"{mp['umbral']}"], capture_output=True, text=True)
            open(log, "a").write(out.stdout + out.stderr)
            if out.returncode:
                raise RuntimeError("falló el recorte al parénquima")
        E.poner("parenquima", estado="listo",
                detalle=("Segmentación ya hecha para este T1. " if E.etapa("parenquima")["reutilizado"] else "")
                + f"{len(mapas)} mapas recortados a sustancia gris y blanca")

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
            reg = REG_MNI
            if all(os.path.exists(os.path.join(CA, r)) for r in reg):
                for r in reg:
                    enlazar(os.path.join(CA, r), os.path.join(LD, r))
                E.poner("lateralidad", reutilizado=True, detalle="Registro al MNI ya hecho; LI con bootstrap")
            else:
                E.poner("lateralidad", detalle="FSL FLIRT + FNIRT al MNI y atlas Harvard-Oxford; LI con bootstrap")
            correr([PYD, os.path.join(AQUI, "p2_lateralidad.py"), "--tmap", leng["par"], "--t1", anat, "--salida", LD,
                    "--umbral", f"{umbral}"], log)
            for r in reg:
                p = os.path.join(LD, r)
                if os.path.exists(p) and not os.path.islink(p):
                    shutil.copy(p, os.path.join(CA, r))
            lat = os.path.join(LD, "lateralidad.json")
            g = json.load(open(lat))["global"]
            E.poner("lateralidad", estado="listo", detalle=f"LI {g['li_bootstrap']:+.2f} · {g['lado']}")

        # 6) tractos ---------------------------------------------------------------
        trac = None
        if not dwi:
            E.poner("tractos", estado="omitida", detalle="Sin difusión en este caso.")
        else:
            log = etapa("tractos")
            clave = huella(dwi[0], dwi[1], dwi[2], t1, huella_volumen(anat), b0inv or "", "eddy-v1")
            trac = os.path.join(CACHE, "tractos", clave)
            if os.path.exists(os.path.join(trac, "metricas.json")):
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
        les = m.get("lesion")
        if les == "simulada":
            args += ["--simular"]
        elif les:
            ruta = ruta_caso(caso, les)
            if os.path.isdir(ruta) or not ruta.endswith((".nii", ".nii.gz")):
                ruta, _, _, _ = a_nifti(ruta, os.path.join(N, "lesion"), "t1", log)
            args += ["--lesion", ruta]
        correr(args, log)
        bi = json.load(open(os.path.join(BI, "bisturi.json")))
        if bi["lesion"]:
            altos = [e["nombre"] for e in bi["estructuras"] if e["riesgo"] == "alto"]
            E.poner("bisturi", estado="aviso" if altos else "listo",
                    detalle=(f"Lesión {'simulada ' if bi['lesion']['simulada'] else ''}de {bi['lesion']['vol_ml']:g} mL · "
                             + (f"a menos de 5 mm: {', '.join(altos)}" if altos else "nada elocuente a menos de 5 mm")))
        else:
            E.poner("bisturi", estado="listo", detalle=f"Sin lesión marcada: {len(bi['estructuras'])} estructuras para medir en vivo en el visor")

        # 8) DICOM -----------------------------------------------------------------
        log = etapa("dicom")
        D = os.path.join(caso, "dicom")
        shutil.rmtree(D, ignore_errors=True)
        args = [PYH, os.path.join(AQUI, "p4_dicom.py"), "--t1", anat, "--salida", D,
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
        json.dump({"mapas": mapas, "resumenes": resumenes, "qc_extra": qc_extra, "reposo": rep_info}, open(os.path.join(caso, "para_reporte.json"), "w"),
                  indent=1, ensure_ascii=False)
        args = [PYD, os.path.join(AQUI, "p5_reporte.py"), "--anat", anat, "--entradas", os.path.join(caso, "para_reporte.json"),
                "--parenquima", par, "--dicom", D, "--salida", R, "--umbral", f"{umbral}",
                "--caso", m.get("descripcion") or f"Caso {m.get('etiqueta', '')}".strip()]
        if lat:
            args += ["--lat", lat]
        if trac:
            args += ["--tractos", trac]
        if m.get("limites"):
            args += ["--limites", m["limites"]]
        args += ["--bisturi", BI]
        correr(args, log)
        E.poner("reporte", estado="listo", detalle="Visor 3D, bisturí virtual, lateralidad" + (", reposo" if rep_info else "") + " y control de calidad")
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
    """Deja en la caché los resultados ya calculados de ds000114 (blur 4), con las mismas huellas que usaría procesar()."""
    m = manifiesto_demo()
    P = DEMO_PREVIO
    previos = [f"{P}/sub-07_ses-test", f"{P}/motor/sub-07_ses-test"]
    for c, prev in zip(m["corridas"], previos):
        meta = json.load(open(c["sidecar"]))
        meta = {k: meta[k] for k in ("RepetitionTime", "SliceTiming", "EchoTime") if k in meta}
        clave = huella(c["bold"], c["events"], 4.0, c["nombres"], meta)
        d = os.path.join(CACHE, "fmri", clave); os.makedirs(d, exist_ok=True)
        enlazar(prev, os.path.join(d, "sub-caso"))
        print("fmri", c["nombre"], clave)
    anat = f"{previos[0]}/afni/anat.nii.gz"
    CA = os.path.join(CACHE, "anat", huella_volumen(anat)); os.makedirs(CA, exist_ok=True)
    for f in ("t1_brain.nii.gz", "fast_pve_0.nii.gz", "fast_pve_1.nii.gz", "fast_pve_2.nii.gz", "parenquima.nii.gz",
              "mni2t1_warp.nii.gz", "t12mni.mat", "t12mni_warp.nii.gz"):
        if os.path.exists(f"{P}/lateralidad/{f}"):
            shutil.copy(f"{P}/lateralidad/{f}", CA)
    print("anat", CA)
    d = m["dwi"]
    clave = huella(d["dwi"], d["bval"], d["bvec"], m["t1"], huella_volumen(anat))
    os.makedirs(os.path.join(CACHE, "tractos"), exist_ok=True)
    enlazar(os.path.realpath(f"{P}/tractos"), os.path.join(CACHE, "tractos", clave))
    print("tractos", clave)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sembrar-demo"]:
        sembrar_demo()
    elif len(sys.argv) == 2:
        procesar(os.path.abspath(sys.argv[1]))
    else:
        sys.exit(__doc__)

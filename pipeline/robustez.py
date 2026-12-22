#!/usr/bin/env python3
"""Mapa de robustez: en qué fracción de variantes razonables del análisis aparece cada vóxel.

La OHBM pide comparar el mapa con y sin cada corrección (censura, regresión) y considerar retrasos de la respuesta;
ninguna variante es "la correcta". Aquí se rehace sólo la parte final del análisis de AFNI, reutilizando el registro
ya calculado (mat.r01.warp.aff12.1D), con estas variantes:

  oficial          el mapa del reporte (suavizado 4 mm, censura 0.3 mm y 5 % de atípicos)
  suavizado 0 mm   sin suavizar, cerca del tumor la OHBM sugiere mirarlo
  suavizado 6 mm
  censura 0.5 mm   censura más laxa
  sin censura      sólo regresores de movimiento
  derivada         alterna la derivada temporal por condición (la retira si ya está en el modelo)

El modelo se toma del propio proc.afni (el comando 3dDeconvolve con sus GLT), así que sirve para cualquier diseño.
Cada variante se umbraliza a p < 0.001 bilateral con sus propios grados de libertad y clúster mínimo de 160 mm³.
El mapa oficial no cambia: la robustez es una capa más.

Uso: python robustez.py --afni DIR --subbrick 'lab#0_Tstat' [--subbrick ...] --salida DIR [--rois rois_t1.nii.gz]
Salida: DIR/robustez_<lab>.nii.gz (0–100 %, rejilla de 2 mm de AFNI) y DIR/robustez.json
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import nibabel as nib
import numpy as np
from scipy import stats
from scipy.ndimage import label, map_coordinates

AFNI = os.environ.get("SUITE_AFNI", os.path.expanduser("~/abin"))
VARIANTES = {"oficial": (4, 0.3, False), "suavizado 0 mm": (0, 0.3, False), "suavizado 6 mm": (6, 0.3, False),
             "censura 0.5 mm": (4, 0.5, False), "sin censura": (4, None, False), "derivada": (4, 0.3, True)}
P, MIN_MM3 = 0.001, 160


def sh(cmd, cwd, log):
    with open(log, "a") as f:
        f.write(f"\n$ {cmd}\n"); f.flush()
        # El servicio arranca sin activar el entorno y 1d_tool.py invoca «env python».
        path = os.pathsep.join((AFNI, os.path.dirname(sys.executable), os.environ["PATH"]))
        r = subprocess.run(cmd, shell=True, cwd=cwd, stdout=f, stderr=subprocess.STDOUT,
                           env=dict(os.environ, PATH=path, OMP_NUM_THREADS="4",
                                    AFNI_LEFT_IS_LEFT="NO", AFNI_ENVIRON_WARNINGS="NO"))
    if r.returncode:
        raise RuntimeError(f"falló: {cmd[:120]} (ver {log})")


def comando_3dd(proc, subj):
    """El 3dDeconvolve de proc.afni en una línea, con $subj resuelto."""
    txt = open(proc).read().replace("\\\n", " ")
    linea = next(l for l in txt.splitlines() if l.strip().startswith("3dDeconvolve -input"))
    return re.sub(r"\s+", " ", linea.replace("${subj}", subj).replace("$subj", subj)).strip()


def alternar_derivada(comando, afni, salida):
    """Cambia únicamente las derivadas de tarea y conserva RETROICOR, movimiento y GLT."""
    sin, n = re.subn(r" -ortvec stimuli/dHRF\.1D dHRF(?= |$)", "", comando)
    if n == 1:
        return sin, "sin derivada temporal"
    if n or " dHRF " in comando:
        raise ValueError("No se pudo identificar de forma inequívoca la derivada temporal.")
    ruta = os.path.join(afni, "X.nocensor.xmat.1D")
    with open(ruta) as f:
        cabecera = f.read()
    etiquetas = re.search(r'ColumnLabels = "([^"]*)"', cabecera).group(1).split(";")
    etiquetas = [e.strip() for e in etiquetas]
    tr = float(re.search(r'RowTR = "([^"]*)"', cabecera).group(1))
    # Elocuente da a cada condición un único regresor, incluida la referencia activa.
    nombres = re.findall(r"-stim_label \d+ (\w+)(?= |$)", comando)
    if not nombres:
        raise ValueError("Faltan etiquetas de condición en el diseño de tarea.")
    indices = [etiquetas.index(nombre + "#0") for nombre in nombres]
    x = np.loadtxt(ruta, ndmin=2)[:, indices]
    archivo = os.path.join(salida, "dHRF.1D")
    d = np.gradient(x, tr, axis=0)
    np.savetxt(archivo, d - d.mean(axis=0), fmt="%.10g")
    return f"{comando} -ortvec {archivo} dHRF", "con derivada temporal"


def dof_t(brik, sub):
    """Grados de libertad del sub-brick t, de BRICK_STATAUX."""
    out = subprocess.run([f"{AFNI}/3dAttribute", "BRICK_STATAUX", brik], capture_output=True, text=True).stdout.split()
    labs = subprocess.run([f"{AFNI}/3dinfo", "-label", brik], capture_output=True, text=True).stdout.strip().split("|")
    k = labs.index(sub)
    v = [float(x) for x in out]
    i = 0
    while i < len(v):
        b, code, n = int(v[i]), int(v[i + 1]), int(v[i + 2])
        if b == k:
            return v[i + 3]
        i += 3 + n
    raise ValueError(f"sin grados de libertad para {sub}")


def umbralizar(t, dof, vox_mm3, mascara):
    tc = stats.t.ppf(1 - P / 2, dof)
    sup = (np.abs(t) > tc) & (t > 0) & mascara
    etq, n = label(sup)
    if n:
        tam = np.bincount(etq.ravel())
        sup &= tam[etq] * vox_mm3 >= MIN_MM3
    return sup, float(tc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--afni", required=True); ap.add_argument("--subbrick", nargs="+", required=True)
    ap.add_argument("--salida", required=True); ap.add_argument("--rois")
    a = ap.parse_args()
    A, O = os.path.abspath(a.afni), os.path.abspath(a.salida)
    os.makedirs(O, exist_ok=True)
    log = os.path.join(O, "robustez.log")
    subj = os.path.basename(glob.glob(f"{A}/full_mask.*+orig.HEAD")[0])[len("full_mask."):-len("+orig.HEAD")]
    proc = os.path.join(os.path.dirname(A), "proc.afni")
    base3dd = comando_3dd(proc, subj)
    runs = sorted({re.search(r"\.r(\d+)\.", os.path.basename(f)).group(1) for f in glob.glob(f"{A}/pb00.{subj}.r*.tcat+orig.HEAD")})
    # El comando que deja la serie registrada en la rejilla final (3dAllineate, o 3dNwarpApply si hubo corrección de
    # distorsión), tal como lo escribió afni_proc; sus entradas (pb00/pb01, matrices y campos) se conservan.
    txt = open(proc).read().replace("\\\n", " ")
    reg = next(l for l in txt.splitlines() if "-prefix rm.epi.nomask.r$run" in l)
    reg = re.sub(r"\s+", " ", reg).strip()

    # 1) Serie registrada en la rejilla final, con las transformaciones de la corrida oficial.
    for r in runs:
        vr = f"{O}/volreg.r{r}+orig.HEAD"
        if not os.path.exists(vr):
            c = reg.replace("${subj}", subj).replace("$subj", subj).replace("$run", r)
            c = c.replace(f"-prefix rm.epi.nomask.r{r}", f"-prefix {O}/nomask.r{r} -overwrite")
            sh(f"{c} && 3dcalc -a {O}/nomask.r{r}+orig -b mask_epi_extents+orig "
               f"-expr 'a*b' -prefix {O}/volreg.r{r} -overwrite && rm -f {O}/nomask.r{r}+orig.*", A, log)

    # 2) Suavizado y escala por cada tamaño de núcleo.
    def escalar(b):
        out = [f"{O}/scale_b{b}.r{r}+orig.HEAD" for r in runs]
        if all(os.path.exists(f) for f in out):
            return out
        for r in runs:
            src = f"{O}/volreg.r{r}+orig"
            if b:
                sh(f"3dmerge -1blur_fwhm {b} -doall -prefix {O}/blur_b{b}.r{r} -overwrite {src}", A, log)
                src = f"{O}/blur_b{b}.r{r}+orig"
            sh(f"3dTstat -prefix {O}/media_b{b}.r{r} -overwrite {src} && 3dcalc -a {src} -b {O}/media_b{b}.r{r}+orig "
               f"-c mask_epi_extents+orig -expr 'c * min(200, a/b*100)*step(a)*step(b)' -prefix {O}/scale_b{b}.r{r} -overwrite",
               A, log)
        return out

    with ThreadPoolExecutor(3) as ex:
        escalas = dict(zip((0, 4, 6), ex.map(escalar, (0, 4, 6))))

    # 3) Censura y derivadas.
    censuras = {}
    for c in (0.3, 0.5):
        pref = f"{O}/mov_{c}"
        sh(f"1d_tool.py -infile dfile_rall.1D -set_nruns {len(runs)} -censor_prev_TR -censor_motion {c} {pref} -overwrite", A, log)
        fout = f"{O}/censura_{c}.1D"
        sh(f"1deval -a {pref}_censor.1D -b outcount_{subj}_censor.1D -expr 'a*b' > {fout}", A, log)
        censuras[c] = fout
    alternativo, etiqueta_alternativa = alternar_derivada(base3dd, A, O)

    def variante(nombre):
        b, c, der = VARIANTES[nombre]
        if nombre == "oficial":
            return nombre, f"{A}/stats.{subj}_REML+orig.HEAD"
        if der:
            nombre = etiqueta_alternativa
        tag = re.sub(r"\W+", "_", nombre)
        bucket = f"{O}/stats_{tag}+orig.HEAD"
        if os.path.exists(bucket):
            return nombre, bucket
        cmd = alternativo if der else base3dd
        cmd = re.sub(r"-input \S+", "-input " + " ".join(escalas[b]), cmd, count=1)
        cmd = re.sub(r"-censor \S+", f"-censor {censuras[c]}" if c else "", cmd)
        for quitar in (r"-xjpeg \S+", r"-x1D_uncensored \S+", r"-errts \S+", r"-bucket \S+", r"-x1D \S+", r"-jobs \d+",
                       r"-fitts \S+"):
            cmd = re.sub(quitar, "", cmd)
        X = f"{O}/X_{tag}.xmat.1D"
        sh(f"{cmd} -x1D {X} -x1D_stop", A, log)
        sh(f"3dREMLfit -matrix {X} -input '{' '.join(escalas[b])}' -tout -Rbuck {O}/stats_{tag} -overwrite", A, log)
        return nombre, bucket

    with ThreadPoolExecutor(5) as ex:
        buckets = dict(ex.map(variante, VARIANTES))

    # 4) Umbral por variante y frecuencia.
    subprocess.run([f"{AFNI}/3dAFNItoNIFTI", "-overwrite", "-prefix", f"{O}/mascara.nii.gz", f"{A}/mask_epi_anat.{subj}+orig"],
                   capture_output=True, check=True)
    mi = nib.load(f"{O}/mascara.nii.gz")
    masc = np.asanyarray(mi.dataobj).squeeze() > 0
    vox = float(np.prod(mi.header.get_zooms()[:3]))
    rois = None
    if a.rois:
        ri = nib.load(a.rois)
        ijk = np.indices(masc.shape).reshape(3, -1).T
        rois = map_coordinates(np.asanyarray(ri.dataobj).astype(np.float32),
                               nib.affines.apply_affine(np.linalg.inv(ri.affine) @ mi.affine, ijk).T,
                               order=0, mode="constant").reshape(masc.shape).astype(int)
    res = {"variantes": list(buckets), "p": P, "min_cluster_mm3": MIN_MM3, "mapas": {}}
    for sub in a.subbrick:
        lab = sub.split("#")[0]
        sups, filas = [], []
        for nombre, bk in buckets.items():
            f = f"{O}/t_{re.sub(r'\W+', '_', nombre)}_{lab}.nii.gz"
            subprocess.run([f"{AFNI}/3dAFNItoNIFTI", "-overwrite", "-prefix", f, f"{bk[:-5]}[{sub}]"], capture_output=True, check=True)
            t = np.asanyarray(nib.load(f).dataobj).astype(np.float32).squeeze()
            s, tc = umbralizar(t, dof_t(bk[:-5], sub), vox, masc)
            sups.append(s)
            fila = {"variante": nombre, "t_umbral": round(tc, 2), "vol_ml": round(float(s.sum()) * vox / 1000, 1)}
            if rois is not None:
                ni, nd = int((s & np.isin(rois, (1, 3))).sum()), int((s & np.isin(rois, (2, 4))).sum())
                fila["li_conteo"] = round((ni - nd) / (ni + nd), 2) if ni + nd else None
            filas.append(fila)
        freq = np.mean(sups, 0)
        nib.save(nib.Nifti1Image((100 * freq).astype(np.float32), mi.affine), f"{O}/robustez_{lab}.nii.gz")
        of = sups[0]
        lis = [x["li_conteo"] for x in filas if x.get("li_conteo") is not None]
        res["mapas"][lab] = {
            "archivo": f"robustez_{lab}.nii.gz", "por_variante": filas,
            "estable_pct": round(100 * float((freq[of] >= 5 / 6).mean()), 1) if of.any() else None,
            "solo_oficial_ml": round(float((of & (freq <= 1 / 6)).sum()) * vox / 1000, 2),
            "li_rango": [min(lis), max(lis)] if lis else None}
    json.dump(res, open(f"{O}/robustez.json", "w"), indent=1, ensure_ascii=False)
    for f in glob.glob(f"{O}/blur_b*") + glob.glob(f"{O}/media_b*"):
        os.remove(f)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

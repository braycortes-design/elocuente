#!/usr/bin/env python3
"""Reposo (resting state) en el espacio del paciente: mapas motor y de lenguaje por conectividad de semilla.

Dos pasos, porque cada uno corre en su entorno:

  preproc  (Python con AFNI en el PATH)
    afni_proc.py sobre el T1 del paciente, igual que las tareas pero sin modelo de estímulos:
    despike, tiempo de corte, registro EPI->T1 (lpc+ZZ, -check_flip), corrección de movimiento en una sola
    interpolación a 2 mm, suavizado, máscara y escala; regresión de 12 parámetros de movimiento (más
    derivadas), señal de sustancia blanca erosionada (WMe) y 3 componentes principales del LCR erosionado
    (CSFe); censura de volúmenes con movimiento > 0.2 mm o > 5 % de voxeles atípicos; filtro pasa altas
    de 0.01 Hz en el mismo paso de regresión (3dTproject). No se usa pasa bajas: en una corrida clínica de
    150-250 volúmenes el pasabanda 0.01-0.1 Hz se come casi todos los grados de libertad (con 152
    volúmenes quedaban 14). La autocorrelación que deja la señal lenta se corrige en el paso de mapas.

  mapas  (Python con nibabel y FSL)
    Semillas definidas en MNI (esferas de 6 mm) llevadas al T1 con la inversa de FNIRT:
      motor     perilla de la mano, ambos lados (-38,-22,56 / 38,-22,56)
      lenguaje  IFG (pars opercularis/triangularis) y STG posterior, ambos lados, con el mismo peso
    La serie de cada red es la media de sus semillas; r de Pearson voxel a voxel sobre los volúmenes no
    censurados y z = atanh(r)·sqrt(gl - 3). gl es el menor entre los grados de libertad que dejó la
    regresión y el número efectivo de muestras de Bartlett, N / (1 + 2·Σ ρs(k)·ρv(k)), con la
    autocorrelación de la serie de la semilla y la mediana de la de los voxeles del cerebro: dos series
    lentas se parecen por azar más que dos series blancas, y esto lo descuenta. El mapa se umbraliza como
    la tarea (p < 0.001 bilateral, z > 3.29).
    LI del lenguaje en reposo: bootstrap ponderado por umbral (Wilke y Lidzba 2007) en las ROIs de
    Harvard-Oxford llevadas al paciente, excluyendo 10 mm alrededor de cada semilla (si no, cuenta la
    autocorrelación local de la semilla). Con semillas simétricas la red no parte sesgada hacia un lado.
    Control: conectividad homotópica de las dos manos (en reposo sano r > 0.4).

El reposo complementa la tarea, no la sustituye.

Uso:
  python p7_reposo.py preproc --bold bold.nii.gz --t1 t1.nii.gz --salida DIR [--meta bold.json] [--blur 4] [--hilos 16]
  python p7_reposo.py mapas --dir DIR --mni2t1 mni2t1_warp.nii.gz --anat anat.nii.gz --salida DIR_MAPAS
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
SEMILLAS = {
    "mano_izq": (-38, -22, 56), "mano_der": (38, -22, 56),
    "IFG_izq": (-48, 16, 14), "IFG_der": (48, 16, 14),
    "STGp_izq": (-56, -48, 16), "STGp_der": (56, -48, 16),
}
REDES = {
    "motor": {"nombre": "Motor · reposo", "semillas": ["mano_izq", "mano_der"]},
    "lenguaje": {"nombre": "Lenguaje · reposo", "semillas": ["IFG_izq", "IFG_der", "STGp_izq", "STGp_der"]},
}
RADIO = 6.0
Z_UMBRAL = 3.29   # p < 0.001 bilateral


def sh(cmd, log, env=None):
    with open(log, "a") as f:
        f.write(f"\n$ {cmd}\n"); f.flush()
        r = subprocess.run(cmd, shell=True, stdout=f, stderr=subprocess.STDOUT, env=env)
    if r.returncode:
        raise RuntimeError(f"falló: {cmd.split()[0]} (ver {log})")


# ------------------------------------------------------------------ preproc

def preproc(a):
    O = os.path.abspath(a.salida); os.makedirs(O, exist_ok=True)
    log = os.path.join(O, "pipeline.log"); open(log, "w").close()
    env = dict(os.environ, OMP_NUM_THREADS=str(a.hilos),
               PATH=os.path.expanduser("~/abin") + ":" + os.path.dirname(sys.executable) + ":" + os.environ["PATH"])
    meta = json.load(open(a.meta)) if a.meta else {}
    of = os.path.join(O, "outcount_crudo.1D")
    sh(f"3dToutcount -automask -fraction -polort 3 -legendre {a.bold} > {of}", log, env)
    oc = np.loadtxt(of)
    nquitar = 0
    while nquitar < 5 and oc[nquitar] > 0.1:
        nquitar += 1
    tpat = ""
    if meta.get("SliceTiming"):
        open(os.path.join(O, "slice_times.1D"), "w").write(" ".join(f"{t:.6f}" for t in meta["SliceTiming"]) + "\n")
        tpat = f"-tshift_opts_ts -tpattern @{O}/slice_times.1D"
    res = os.path.join(O, "afni")
    shutil.rmtree(res, ignore_errors=True)
    script = f"""#!/bin/tcsh
cd {O}
afni_proc.py -subj_id reposo -script proc.afni -scr_overwrite -out_dir afni \\
  -blocks despike tshift align volreg blur mask scale regress \\
  -copy_anat {a.t1} -anat_has_skull yes -dsets {a.bold} \\
  -tcat_remove_first_trs {nquitar} {tpat} \\
  -align_unifize_epi local -align_opts_aea -cost lpc+ZZ -giant_move -check_flip \\
  -volreg_align_to MIN_OUTLIER -volreg_align_e2a -volreg_warp_dxyz 2 -volreg_compute_tsnr yes \\
  -blur_size {a.blur:g} -mask_epi_anat yes \\
  -mask_segment_anat yes -mask_segment_erode yes \\
  -regress_ROI WMe -regress_ROI_PC CSFe 3 \\
  -regress_motion_per_run -regress_apply_mot_types demean deriv \\
  -regress_censor_motion 0.2 -regress_censor_outliers 0.05 \\
  -regress_bandpass 0.01 99999 \\
  -regress_est_blur_errts -regress_run_clustsim no \\
  -html_review_style pythonic -execute
"""
    open(os.path.join(O, "afni_proc.tcsh"), "w").write(script)
    sh(f"tcsh {O}/afni_proc.tcsh", log, env)
    errts = sorted(glob.glob(f"{res}/errts.reposo*+orig.HEAD"))
    if not errts:
        raise RuntimeError(f"afni_proc no produjo errts; ver {log}")
    for src, dst in [(errts[-1][:-5], "errts.nii.gz"), (f"{res}/anat_final.reposo+orig", "anat.nii.gz"),
                     (f"{res}/full_mask.reposo+orig", "mascara.nii.gz")]:
        sh(f"3dAFNItoNIFTI -overwrite -prefix {O}/{dst} {src}", log, env)
    rev = {}
    for line in open(f"{res}/out.ss_review.reposo.txt"):
        if ":" in line:
            k, v = line.split(":", 1); rev[k.strip()] = v.strip()
    num = lambda k: float(rev[k].split()[0]) if k in rev else None  # noqa: E731
    resumen = dict(TR=float(meta.get("RepetitionTime") or num("TR") or 2.0), volumenes_quitados_inicio=nquitar,
                   volumenes=int(num("TRs total (uncensored)") or 0), volumenes_censurados=int(num("TRs censored") or 0),
                   fraccion_censurada=num("censor fraction"), movimiento_medio_mm=num("average motion (per TR)"),
                   desplazamiento_max_mm=num("max motion displacement"), tsnr=num("TSNR average"),
                   dice_epi_t1=num("anat/EPI mask Dice coef"), gl=int(num("degrees of freedom left") or 0))
    json.dump(resumen, open(os.path.join(O, "resumen.json"), "w"), indent=1)
    # Limpieza: sólo se queda lo que usa el paso de mapas y el control de calidad de AFNI.
    for f in glob.glob(f"{res}/pb0*") + glob.glob(f"{res}/all_runs*") + glob.glob(f"{res}/errts*") + glob.glob(f"{res}/rm.*"):
        os.remove(f)
    print(json.dumps(resumen))


# ------------------------------------------------------------------ mapas

def mapas(a):
    import nibabel as nib
    from scipy.ndimage import map_coordinates
    sys.path.insert(0, AQUI)
    from p1_reposo_mapas import li_bootstrap
    from p2_lateralidad import HO, MNI, ROIS, sh as sh_fsl

    os.makedirs(a.salida, exist_ok=True)
    T = os.path.join(a.dir, "semillas"); os.makedirs(T, exist_ok=True)
    resumen = json.load(open(os.path.join(a.dir, "resumen.json")))
    gl_reg = resumen["gl"]

    ei = nib.load(os.path.join(a.dir, "errts.nii.gz"))
    ts = np.asanyarray(ei.dataobj).astype(np.float32)
    masc = np.asanyarray(nib.load(os.path.join(a.dir, "mascara.nii.gz")).dataobj) > 0
    afin = ei.affine
    shape = masc.shape
    vivos = ts[masc].std(0) > 0          # AFNI deja en cero los volúmenes censurados
    ts = ts[..., vivos]

    # Semillas y ROIs en MNI -> T1 (FNIRT inverso) -> rejilla del errts.
    mi = nib.load(MNI)
    xyz = nib.affines.apply_affine(mi.affine, np.indices(mi.shape).reshape(3, -1).T)
    etq = np.zeros(mi.shape, np.int16)
    for k, c in enumerate(SEMILLAS.values()):
        etq[(np.linalg.norm(xyz - np.asarray(c, float), axis=1) <= RADIO).reshape(mi.shape)] = k + 1
    nib.save(nib.Nifti1Image(etq, mi.affine), os.path.join(T, "semillas_mni.nii.gz"))
    hoi = nib.load(HO)
    ho = np.asanyarray(hoi.dataobj).astype(np.int16)
    x = nib.affines.apply_affine(hoi.affine, np.indices(ho.shape).reshape(3, -1).T)[:, 0].reshape(ho.shape)
    lr = np.zeros_like(ho)
    for k, etis in enumerate(ROIS.values()):
        en = np.isin(ho, etis)
        lr[en & (x < 0)] = 2 * k + 1
        lr[en & (x >= 0)] = 2 * k + 2
    nib.save(nib.Nifti1Image(lr, hoi.affine), os.path.join(T, "rois_mni.nii.gz"))
    for n in ("semillas", "rois"):
        sh_fsl(f"applywarp -i {T}/{n}_mni.nii.gz -r {a.anat} -w {a.mni2t1} -o {T}/{n}_t1 --interp=nn")

    def a_errts(ruta):
        im = nib.load(ruta)
        ijk = np.indices(shape).reshape(3, -1).T
        return map_coordinates(np.asanyarray(im.dataobj).astype(np.float32),
                               nib.affines.apply_affine(np.linalg.inv(im.affine) @ afin, ijk).T,
                               order=0, mode="constant").reshape(shape).astype(int)
    sem_lab, rois = a_errts(f"{T}/semillas_t1.nii.gz"), a_errts(f"{T}/rois_t1.nii.gz")
    sem = {k: (sem_lab == i + 1) & masc for i, k in enumerate(SEMILLAS)}
    centros = {}
    for k, m in sem.items():
        if m.sum() < 5:
            raise RuntimeError(f"la semilla {k} quedó fuera del cerebro al llevarla al paciente")
        centros[k] = nib.affines.apply_affine(afin, np.argwhere(m).mean(0)).round(1).tolist()

    X = ts[masc]
    X = (X - X.mean(1, keepdims=True)) / (X.std(1, keepdims=True) + 1e-9)
    serie = lambda m: ts[m].mean(0)  # noqa: E731
    n = X.shape[1]

    def acf(x, kmax):
        x = (x - x.mean()) / (x.std() + 1e-9)
        return np.array([np.mean(x[:-k] * x[k:]) for k in range(1, kmax + 1)])
    kmax = max(5, n // 4)
    rng = np.random.default_rng(0)
    muestra = X[rng.choice(len(X), min(4000, len(X)), replace=False)]
    acf_vox = np.median(np.array([acf(v, kmax) for v in muestra]), 0)
    neff = {}
    for red, d in REDES.items():
        s0 = np.mean([serie(sem[k]) for k in d["semillas"]], 0)
        prod = acf(s0, kmax) * acf_vox
        corte = np.argmax(prod <= 0) if (prod <= 0).any() else len(prod)   # suma hasta el primer término no positivo
        neff[red] = float(n / (1 + 2 * prod[:corte].sum()))
    gl = int(min(gl_reg, min(neff.values())))
    if gl < 20:
        raise RuntimeError(f"quedan {gl} grados de libertad efectivos: la serie es demasiado corta o se movió mucho")
    escala = np.sqrt(gl - 3)
    salida = {"gl": gl, "gl_regresion": gl_reg, "n_efectivo": {k: round(v, 1) for k, v in neff.items()}, "volumenes_usados": int(vivos.sum()), "radio_semilla_mm": RADIO, "z_umbral": Z_UMBRAL,
              "semillas_mni": SEMILLAS, "semillas_paciente_mm": centros, "redes": {}}
    zred = {}
    for red, d in REDES.items():
        s = np.mean([(serie(sem[k]) - serie(sem[k]).mean()) / (serie(sem[k]).std() + 1e-9) for k in d["semillas"]], 0)
        s = (s - s.mean()) / (s.std() + 1e-9)
        r = np.zeros(shape, np.float32)
        r[masc] = (X @ s) / len(s)
        z = (np.arctanh(np.clip(r, -0.999, 0.999)) * escala).astype(np.float32)
        zred[red] = z
        ruta = os.path.join(a.salida, f"r_{red}.nii.gz")
        nib.save(nib.Nifti1Image(z, afin), ruta)
        salida["redes"][red] = {"nombre": d["nombre"], "ruta": ruta, "vol_ml": round(float((z > Z_UMBRAL).sum()) * float(np.prod(ei.header.get_zooms()[:3])) / 1000, 1),
                                "r_umbral": round(float(np.tanh(Z_UMBRAL / escala)), 2)}

    # LI en reposo sin 10 mm alrededor de las semillas de lenguaje.
    ijk = np.indices(shape).reshape(3, -1).T
    pts = nib.affines.apply_affine(afin, ijk)
    cerca = np.zeros(len(pts), bool)
    for k in REDES["lenguaje"]["semillas"]:
        cerca |= np.linalg.norm(pts - np.asarray(centros[k]), axis=1) <= 10.0
    zl = np.where(cerca.reshape(shape), 0, zred["lenguaje"])
    li = {}
    union_i, union_d = np.zeros(shape, bool), np.zeros(shape, bool)
    for k, nombre in enumerate(ROIS):
        izq, der = (rois == 2 * k + 1) & masc, (rois == 2 * k + 2) & masc
        union_i |= izq; union_d |= der
        li[nombre] = li_bootstrap(zl, izq, der).get("li")
    li["global"] = li_bootstrap(zl, union_i, union_d).get("li")
    g = li["global"]
    salida["lateralidad"] = {**li, "lado": None if g is None else ("izquierdo" if g >= 0.2 else "derecho" if g <= -0.2 else "bilateral")}
    rm = np.corrcoef(serie(sem["mano_izq"]), serie(sem["mano_der"]))[0, 1]
    salida["control"] = {"r_manos_homotopica": round(float(rm), 2), "ok": bool(rm > 0.4)}
    json.dump(salida, open(os.path.join(a.salida, "reposo.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in salida.items() if k not in ("semillas_mni",)}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="paso", required=True)
    p = sp.add_parser("preproc")
    p.add_argument("--bold", required=True); p.add_argument("--t1", required=True); p.add_argument("--salida", required=True)
    p.add_argument("--meta"); p.add_argument("--blur", type=float, default=4.0); p.add_argument("--hilos", type=int, default=16)
    q = sp.add_parser("mapas")
    q.add_argument("--dir", required=True); q.add_argument("--mni2t1", required=True)
    q.add_argument("--anat", required=True); q.add_argument("--salida", required=True)
    a = ap.parse_args()
    preproc(a) if a.paso == "preproc" else mapas(a)


if __name__ == "__main__":
    main()

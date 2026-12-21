#!/usr/bin/env python3
"""Reposo (resting state) en el espacio del paciente: mapas motor y de lenguaje por conectividad de semilla.

Dos pasos, porque cada uno corre en su entorno:

  preproc  (Python con AFNI en el PATH)
    afni_proc.py sobre el T1 del paciente, igual que las tareas pero sin modelo de estímulos:
    despike, tiempo de corte, registro EPI->T1 (lpc+ZZ, -check_flip), corrección de movimiento en una sola
    interpolación a 2 mm, suavizado, máscara y escala; regresión de 6 parámetros de movimiento y sus 6
    derivadas, señal de sustancia blanca erosionada (WMe) y 3 componentes principales del LCR erosionado
    (CSFe); censura de volúmenes con movimiento > 0.2 mm o > 5 % de voxeles atípicos; filtro pasa altas
    de 0.01 Hz en el mismo paso de regresión (3dTproject). No se usa pasa bajas: en una corrida clínica de
    150-250 volúmenes el pasabanda 0.01-0.1 Hz se come casi todos los grados de libertad (con 152
    volúmenes quedaban 14). El paso de mapas estima el efecto de la autocorrelación residual.

  mapas  (Python con nibabel y FSL)
    Semillas definidas en MNI (esferas de 6 mm) llevadas al T1 con la inversa de FNIRT:
      motor     perilla de la mano, ambos lados (-38,-22,56 / 38,-22,56)
      lenguaje  IFG (pars opercularis/triangularis) y STG posterior, ambos lados, con el mismo peso
    Se estandariza cada semilla y después su media por red. Esa misma serie sirve para Pearson y
    para la autocorrelación. z = atanh(r)·sqrt(gl - 3). Se usa el menor de los grados de libertad de
    regresión y las muestras efectivas estimadas por red con una aproximación de tipo Bartlett:
    N / (1 + 2·Σ (n_k/N)·ρs(k)·ρv(k)), donde N cuenta TR útiles, n_k pares útiles separados k TR,
    y ρv es la mediana de las autocorrelaciones de una muestra de vóxeles. z > 3.29 es descriptivo.
    La heterogeneidad espacial y la correlación cruzada limitan este ajuste global. Véase Afyouni
    et al. (2019), https://pmc.ncbi.nlm.nih.gov/articles/PMC6693558/ (aquí no se implementa xDF).
    LI del lenguaje en reposo: bootstrap ponderado por umbral (Wilke y Lidzba 2007) en las ROIs de
    Harvard-Oxford llevadas al paciente, excluyendo 10 mm alrededor de cada semilla (si no, cuenta la
    autocorrelación local de la semilla). Con semillas simétricas la red no parte sesgada hacia un lado.
    Control local orientativo: conectividad homotópica de las dos manos (r > 0.4).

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
Z_UMBRAL = 3.29   # exploratorio, sin calibración inferencial local


def sh(cmd, log, env=None):
    with open(log, "a") as f:
        f.write(f"\n$ {cmd}\n"); f.flush()
        r = subprocess.run(cmd, shell=True, stdout=f, stderr=subprocess.STDOUT, env=env)
    if r.returncode:
        raise RuntimeError(f"falló: {cmd.split()[0]} (ver {log})")


# ------------------------------------------------------------------ preproc

def preproc(a):
    import nibabel as nib
    sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "tareas"))
    import diseno

    O = os.path.abspath(a.salida); os.makedirs(O, exist_ok=True)
    log = os.path.join(O, "pipeline.log"); open(log, "w").close()
    env = dict(os.environ, OMP_NUM_THREADS=str(a.hilos), AFNI_LEFT_IS_LEFT="NO", AFNI_ENVIRON_WARNINGS="NO",
               PATH=os.path.expanduser("~/abin") + ":" + os.path.dirname(sys.executable) + ":" + os.environ["PATH"])
    meta = {}
    if a.meta:
        with open(a.meta) as f:
            meta = json.load(f)
    bold = nib.load(a.bold)
    tr = diseno.tr_segundos(bold, meta)
    tiempos = diseno.cortes_afni(bold, meta, tr)
    of = os.path.join(O, "outcount_crudo.1D")
    sh(f"3dToutcount -automask -fraction -polort 3 -legendre {a.bold} > {of}", log, env)
    oc = np.loadtxt(of)
    nquitar = 0
    while nquitar < 5 and oc[nquitar] > 0.1:
        nquitar += 1
    tpat, tshift = "", ""
    if tiempos:
        tshift = "tshift "
        with open(os.path.join(O, "slice_times.1D"), "w") as f:
            f.write(" ".join(f"{t:.6f}" for t in tiempos) + "\n")
        tpat = f"-tshift_opts_ts -tpattern @{O}/slice_times.1D"
    res = os.path.join(O, "afni")
    shutil.rmtree(res, ignore_errors=True)
    script = f"""#!/bin/tcsh
cd {O}
afni_proc.py -subj_id reposo -script proc.afni -scr_overwrite -out_dir afni \\
  -blocks despike {tshift}align volreg blur mask scale regress \\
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
    with open(os.path.join(O, "afni_proc.tcsh"), "w") as f:
        f.write(script)
    sh(f"tcsh {O}/afni_proc.tcsh", log, env)
    errts = sorted(glob.glob(f"{res}/errts.reposo*+orig.HEAD"))
    if not errts:
        raise RuntimeError(f"afni_proc no produjo errts; ver {log}")
    for src, dst in [(errts[-1][:-5], "errts.nii.gz"), (f"{res}/anat_final.reposo+orig", "anat.nii.gz"),
                     (f"{res}/full_mask.reposo+orig", "mascara.nii.gz")]:
        sh(f"3dAFNItoNIFTI -overwrite -prefix {O}/{dst} {src}", log, env)
    rev = {}
    with open(f"{res}/out.ss_review.reposo.txt") as f:
        for line in f:
            if ":" in line:
                k, v = line.split(":", 1); rev[k.strip()] = v.strip()
    def num(k):
        return diseno.numero_afni(rev, k)
    resumen = dict(TR=tr, blur_mm=a.blur, volumenes_quitados_inicio=nquitar,
                   slice_timing={"corregido": bool(tiempos), "fuente": (meta.get("SliceTimingFuente") or "JSON BIDS") if tiempos else None,
                                 "motivo": None if tiempos else "sin tiempos de corte declarados"},
                   flip=rev.get("flip guess") or None,
                   volumenes=int(num("TRs total (uncensored)") or 0), volumenes_censurados=int(num("TRs censored") or 0),
                   fraccion_censurada=num("censor fraction"), movimiento_medio_mm=num("average motion (per TR)"),
                   desplazamiento_max_mm=num("max motion displacement"), tsnr=num("TSNR average"),
                   dice_epi_t1=num("anat/EPI mask Dice coef"), gl=int(num("degrees of freedom left") or 0))
    if resumen["volumenes"] != bold.shape[3] - nquitar:
        raise ValueError("Los TR del control de AFNI no coinciden con la corrida de reposo tras los descartes.")
    leer_censura(O, resumen, nib.load(os.path.join(O, "errts.nii.gz")).shape[3])
    with open(os.path.join(O, "resumen.json"), "w") as f:
        json.dump(resumen, f, indent=1, allow_nan=False)
    # Limpieza: sólo se queda lo que usa el paso de mapas y el control de calidad de AFNI.
    for f in glob.glob(f"{res}/pb0*") + glob.glob(f"{res}/all_runs*") + glob.glob(f"{res}/errts*") + glob.glob(f"{res}/rm.*"):
        os.remove(f)
    print(json.dumps(resumen))


# ------------------------------------------------------------------ mapas

def leer_censura(carpeta, resumen, n_errts):
    """Las dos causas de censura se combinan en AFNI. Un 1 significa conservar.

    El archivo contiene un valor por volumen tras los descartes iniciales. AFNI
    puede conservar la longitud con ceros (ZERO) o eliminar las filas (KILL).
    https://afni.nimh.nih.gov/pub/dist/doc/program_help/3dTproject.html
    """
    ruta = os.path.join(carpeta, "afni", "censor_reposo_combined_2.1D")
    if not os.path.isfile(ruta):
        raise ValueError("Falta la censura combinada de AFNI para reposo. Regenerar el preprocesamiento.")
    c = np.loadtxt(ruta, ndmin=2)
    if c.shape != (resumen["volumenes"], 1) or not np.isin(c, (0, 1)).all():
        raise ValueError("Se requiere un indicador de censura binario por TR de reposo.")
    conservar = c[:, 0].astype(bool)
    if np.sum(~conservar) != resumen["volumenes_censurados"] or n_errts not in (len(c), conservar.sum()):
        raise ValueError("La censura no coincide con el resumen o con la serie residual de AFNI.")
    return conservar


def serie_red(semillas):
    """Cada fila es la media de una semilla en los TR útiles. Todas reciben el mismo peso."""
    s = np.asarray(semillas, dtype=float)
    if s.ndim != 2 or not s.size or not np.isfinite(s).all():
        raise ValueError("Las series de las semillas deben ser finitas y tener la misma longitud.")
    sd = s.std(axis=1, keepdims=True)
    if (sd == 0).any():
        raise ValueError("Una semilla de reposo no tiene variación temporal.")
    media = ((s - s.mean(axis=1, keepdims=True)) / sd).mean(axis=0)
    if media.std() <= np.finfo(float).eps:
        raise ValueError("La media de las semillas carece de variación temporal.")
    return (media - media.mean()) / media.std()


def acf_con_censura(z, conservar, kmax):
    """ACF por fila de series estandarizadas sobre los TR útiles y recuentos de pares.

    El producto se acumula en la rejilla original. Los huecos no aportan al
    numerador ni al denominador. Un desfase sin pares se indica en los recuentos.
    """
    z = np.asarray(z)
    conservar = np.asarray(conservar, dtype=bool)
    if z.ndim != 2 or z.shape[1] != conservar.sum() or not 1 <= kmax < len(conservar):
        raise ValueError("El número de observaciones o desfases no corresponde a la censura.")
    cronologia = np.zeros((len(z), len(conservar)), dtype=z.dtype)
    cronologia[:, conservar] = z
    acf = np.zeros((len(z), kmax))
    pares = np.zeros(kmax, dtype=int)
    for j in range(kmax):
        k = j + 1
        pares[j] = np.count_nonzero(conservar[:-k] & conservar[k:])
        if pares[j]:
            acf[:, j] = np.einsum("ij,ij->i", cronologia[:, :-k], cronologia[:, k:]) / pares[j]
    return acf, pares


def muestras_efectivas(x, redes, conservar):
    """Aproximación global bajo la hipótesis nula, con ponderación por pares observados."""
    n = int(conservar.sum())
    if n < 20 or not len(x):
        raise ValueError("Volúmenes de reposo o vóxeles útiles insuficientes.")
    rng = np.random.default_rng(0)
    muestra = x[rng.choice(len(x), min(4000, len(x)), replace=False)]
    acf, pares = acf_con_censura(np.vstack([muestra, *redes.values()]), conservar, n // 4)
    acf_vox = np.median(acf[:len(muestra)], axis=0)
    neff, cortes = {}, {}
    disponibles = np.flatnonzero(pares)
    if not disponibles.size:
        raise ValueError("Sin pares válidos para estimar la autocorrelación en reposo.")
    for red, curva in zip(redes, acf[len(muestra):]):
        # Mismo truncamiento exploratorio al primer producto no positivo. Omitir
        # desfases sin pares permite incluir, por ejemplo, sólo los TR pares.
        prod = (curva * acf_vox)[disponibles]
        corte = np.flatnonzero(prod <= 0)
        usados = disponibles[:corte[0]] if corte.size else disponibles
        cortes[red] = int(usados[-1] + 1) if usados.size else 0
        neff[red] = float(n / (1 + 2 * np.dot(prod[:len(usados)], pares[usados]) / n))
    return neff, {"pares_por_desfase_tr": pares.tolist(), "ultimo_desfase_usado_tr": cortes,
                  "voxeles_muestra": len(muestra), "semilla_aleatoria": 0}


def mapas(a):
    import nibabel as nib
    from scipy.ndimage import map_coordinates
    sys.path.insert(0, AQUI)
    from p1_reposo_mapas import li_bootstrap
    from p2_lateralidad import HO, MNI, ROIS, sh as sh_fsl

    os.makedirs(a.salida, exist_ok=True)
    T = os.path.join(a.dir, "semillas"); os.makedirs(T, exist_ok=True)
    with open(os.path.join(a.dir, "resumen.json")) as f:
        resumen = json.load(f)
    gl_reg = resumen["gl"]

    ei = nib.load(os.path.join(a.dir, "errts.nii.gz"))
    ts = np.asanyarray(ei.dataobj).astype(np.float32)
    mi = nib.load(os.path.join(a.dir, "mascara.nii.gz"))
    if ts.ndim != 4 or mi.shape != ts.shape[:3] or not np.allclose(mi.affine, ei.affine, atol=1e-4, rtol=0):
        raise ValueError("La máscara y los residuos de reposo deben compartir rejilla.")
    masc = np.asanyarray(mi.dataobj) > 0
    afin = ei.affine
    shape = masc.shape
    vivos = leer_censura(a.dir, resumen, ts.shape[-1])
    if gl_reg < 20 or gl_reg > vivos.sum():
        raise RuntimeError(f"Grados de libertad de regresión insuficientes o incompatibles ({gl_reg}).")
    if ts.shape[-1] == len(vivos) and not vivos.all():
        ts = ts[..., vivos]
    X = ts[masc]
    if not np.isfinite(X).all():
        raise ValueError("Hay valores no finitos en los residuos de reposo.")
    variable = X.std(axis=1) > 0
    if not variable.all():
        masc[masc] = variable
        X = X[variable]
    X -= X.mean(axis=1, keepdims=True)
    X /= X.std(axis=1, keepdims=True)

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

    series = {k: ts[m].mean(axis=0, dtype=float) for k, m in sem.items()}
    redes = {red: serie_red([series[k] for k in d["semillas"]]) for red, d in REDES.items()}
    neff, acf_info = muestras_efectivas(X, redes, vivos)
    gl = int(min(gl_reg, min(neff.values())))
    if gl < 20:
        raise RuntimeError(f"quedan {gl} grados de libertad efectivos: la serie es demasiado corta o se movió mucho")
    escala = np.sqrt(gl - 3)
    salida = {"gl": gl, "gl_regresion": gl_reg, "n_efectivo": {k: round(v, 1) for k, v in neff.items()}, "volumenes_usados": int(vivos.sum()), "radio_semilla_mm": RADIO, "z_umbral": Z_UMBRAL,
              "semillas_mni": SEMILLAS, "semillas_paciente_mm": centros, "redes": {},
              "acf": acf_info, "z_descriptivo": True}
    zred = {}
    for red, d in REDES.items():
        s = redes[red]
        r = np.zeros(shape, np.float32)
        r[masc] = np.einsum("ij,j->i", X, s) / len(s)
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
    rm = np.corrcoef(series["mano_izq"], series["mano_der"])[0, 1]
    salida["control"] = {"r_manos_homotopica": round(float(rm), 2), "ok": bool(rm > 0.4)}
    with open(os.path.join(a.salida, "reposo.json"), "w") as f:
        json.dump(salida, f, indent=1, ensure_ascii=False, allow_nan=False)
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

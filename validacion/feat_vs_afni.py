#!/usr/bin/env python3
"""Compara los mapas de tarea de Elocuente (AFNI) con FSL FEAT sobre los mismos datos.

  python feat_vs_afni.py correr   CASO SALIDA     arma los .fsf y corre FEAT (una corrida por tarea)
  python feat_vs_afni.py comparar CASO SALIDA     mide la coincidencia y escribe SALIDA/comparacion.json

CASO es una carpeta de caso ya procesada por pipeline/suite.py. FEAT se configura lo más parecido
posible a la suite: mismo volumen inicial descartado, corrección de tiempo de corte, MCFLIRT,
suavizado de 4 mm, 6 parámetros de movimiento como regresores, preblanqueo y registro BBR al T1.
Lo que cambia es el software: interpolación, HRF (doble gamma en FEAT, bloque de AFNI), filtro
temporal (pasa altas en FEAT, polinomios de Legendre en AFNI) y modelo de ruido (FILM contra ARMA 1,1).
"""
import csv
import glob
import json
import os
import subprocess
import sys

import nibabel as nib
import numpy as np
from scipy import ndimage, stats
from scipy.ndimage import map_coordinates

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "pipeline"))
from p2_lateralidad import li_bootstrap, li_conteo  # noqa: E402

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
ENV = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
Z_UMBRAL = stats.norm.isf(0.0005)    # p < 0.001 bilateral, 3.29
CLUSTER_MM3 = 160


def sh(cmd):
    subprocess.run(cmd, shell=True, check=True, env=ENV)


def corridas(caso):
    """Para cada corrida de tarea: BOLD, eventos, TR y el stats.nii.gz de AFNI que usó la suite."""
    c = json.load(open(f"{caso}/caso.json"))
    out = []
    for i, r in enumerate(c["corridas"]):
        if r.get("dominio") == "reposo":
            continue
        log = open(f"{caso}/logs/fmri{i}.log").read()
        stats_afni = log.split("-prefix", 1)[1].split()[1].split("[")[0]
        res = json.load(open(os.path.join(os.path.dirname(os.path.dirname(stats_afni)), "resumen.json")))
        out.append(dict(nombre=r["paradigma"], bold=r["bold"], events=r["events"], tr=float(r["tr"]),
                        nombres=r.get("nombres", {}), stats=stats_afni, ndelete=res["volumenes_quitados_inicio"],
                        gl=res["gl"], umbral_t=res["picos"]["umbral_t"]))
    return out


def fsf(r, salida, t1_brain):
    ev = list(csv.DictReader(open(r["events"]), delimiter="\t"))
    tipos = list(dict.fromkeys(e["trial_type"] for e in ev))
    os.makedirs(f"{salida}/ev", exist_ok=True)
    periodo = max(np.median(np.diff(sorted(float(e["onset"]) for e in ev if e["trial_type"] == t))) for t in tipos)
    hp = round(1.5 * periodo)                                                  # pasa altas a 1.5 veces el ciclo
    npts = int(subprocess.check_output(f"fslnvols {r['bold']}", shell=True, env=ENV))
    L = [f"set fmri({k}) {v}" for k, v in dict(
        version="6.00", inmelodic=0, level=1, analysis=7, relative_yn=0, help_yn=0, featwatcher_yn=0,
        sscleanup_yn=0, outputdir=f'"{salida}/{r["nombre"]}"', tr=r["tr"], npts=npts, ndelete=r["ndelete"],
        tagfirst=1, multiple=1, inputtype=2, filtering_yn=1, brain_thresh=10, critical_z=5.3, noise=0.66,
        noisear=0.34, mc=1, sh_yn=0, regunwarp_yn=0, dwell=0.7, te=35, signallossthresh=10, unwarp_dir="y-",
        st=5, st_file='""', bet_yn=1, smooth=4, norm_yn=0, perfsub_yn=0, temphp_yn=1, templp_yn=0,
        melodic_yn=0, stats_yn=1, prewhiten_yn=1, motionevs=1, motionevsbeta='""', scriptevsbeta='""',
        robust_yn=0, mixed_yn=2, evs_orig=len(tipos), evs_real=len(tipos), evs_vox=0, ncon_orig=len(tipos),
        ncon_real=len(tipos), nftests_orig=0, nftests_real=0, constcol=0, poststats_yn=1, threshmask='""',
        thresh=0, prob_thresh=0.05, z_thresh=3.29, zdisplay=0, zmin=2, zmax=8, rendertype=1, bgimage=1,
        tsplot_yn=0, reginitial_highres_yn=0, reginitial_highres_search=90, reginitial_highres_dof=3,
        reghighres_yn=1, reghighres_search=90, reghighres_dof="BBR", regstandard_yn=0,
        alternateReference_yn=0, regstandard=f'"{FSL}/data/standard/MNI152_T1_2mm_brain"',
        regstandard_search=90, regstandard_dof=12, regstandard_nonlinear_yn=0,
        regstandard_nonlinear_warpres=10, paradigm_hp=hp, totalVoxels=0, ncopeinputs=0, confoundevs=0,
        con_mode_old="orig", con_mode="orig", conmask_zerothresh_yn=0, alternative_mask='""',
        init_initial_highres='""', init_highres='""', init_standard='""', overwrite_yn=1).items()]
    L += [f'set feat_files(1) "{r["bold"]}"', f'set highres_files(1) "{t1_brain}"']
    for k, t in enumerate(tipos, 1):
        f = f"{salida}/ev/{r['nombre']}_{t}.txt"
        with open(f, "w") as h:   # FEAT cuenta el tiempo desde el primer volumen que conserva
            for e in ev:
                if e["trial_type"] == t:
                    h.write(f"{float(e['onset']) - r['ndelete'] * r['tr']:g} {float(e['duration']):g} 1\n")
        L += [f'set fmri(evtitle{k}) "{r["nombres"].get(t, t)}"', f"set fmri(shape{k}) 3",
              f"set fmri(convolve{k}) 3", f"set fmri(convolve_phase{k}) 0", f"set fmri(tempfilt_yn{k}) 1",
              f"set fmri(deriv_yn{k}) 0", f'set fmri(custom{k}) "{f}"']
        L += [f"set fmri(ortho{k}.{j}) 0" for j in range(len(tipos) + 1)]
    for k, t in enumerate(tipos, 1):
        for modo in ("real", "orig"):
            L += [f"set fmri(conpic_{modo}.{k}) 1", f'set fmri(conname_{modo}.{k}) "{r["nombres"].get(t, t)}"']
            L += [f"set fmri(con_{modo}{k}.{j}) {int(j == k)}" for j in range(1, len(tipos) + 1)]
        L += [f"set fmri(conmask{k}_{j}) 0" for j in range(1, len(tipos) + 1) if j != k]
    path = f"{salida}/{r['nombre']}.fsf"
    open(path, "w").write("\n".join(L) + "\n")
    return path, [r["nombres"].get(t, t).lower() for t in tipos]


def correr(caso, salida):
    os.makedirs(salida, exist_ok=True)
    if not os.path.exists(f"{salida}/t1_brain.nii.gz"):
        sh(f"cp {caso}/anat.nii.gz {salida}/t1.nii.gz && bet {salida}/t1 {salida}/t1_brain -R -f 0.35")
    procs = []
    for r in corridas(caso):
        path, _ = fsf(r, salida, f"{salida}/t1_brain")
        procs.append(subprocess.Popen(f"feat {path}", shell=True, env=ENV))
    for p in procs:
        p.wait()


def a_rejilla(src, ref, orden=1):
    """Lleva src a la rejilla de ref por coordenadas de mundo."""
    d = np.asanyarray(src.dataobj).astype(np.float32).squeeze()
    ijk = np.indices(ref.shape[:3]).reshape(3, -1).T
    xyz = nib.affines.apply_affine(np.linalg.inv(src.affine) @ ref.affine, ijk).T
    return map_coordinates(d, xyz, order=orden, mode="constant").reshape(ref.shape[:3])


def limpiar(m, vox_mm3):
    lab, n = ndimage.label(m, structure=np.ones((3, 3, 3)))
    if n == 0:
        return m
    tam = ndimage.sum(m, lab, range(1, n + 1)) * vox_mm3
    return np.isin(lab, 1 + np.flatnonzero(tam >= CLUSTER_MM3))


def comparar(caso, salida):
    rois_i = nib.load(f"{caso}/lateralidad/rois_t1.nii.gz") if os.path.exists(f"{caso}/lateralidad/rois_t1.nii.gz") else None
    res = {"umbral": {"afni": "t de cada corrida para p < 0.001 bilateral", "feat": round(float(Z_UMBRAL), 2),
                      "cluster_mm3": CLUSTER_MM3}, "mapas": {}}
    for r in corridas(caso):
        st = nib.load(r["stats"])
        ref = nib.Nifti1Image(np.zeros(st.shape[:3], np.float32), st.affine)
        vox = float(np.prod(st.header.get_zooms()[:3]))
        etiquetas = subprocess.check_output(f"{os.path.expanduser('~/abin')}/3dinfo -label {r['stats']}", shell=True).decode().strip().split("|")
        mask_a = np.asanyarray(nib.load(os.path.join(os.path.dirname(r["stats"]), "mascara.nii.gz")).dataobj) > 0
        fd = f"{salida}/{r['nombre']}.feat"
        mask_f = f"{fd}/mask_t1.nii.gz"
        if not os.path.exists(mask_f):
            sh(f"flirt -in {fd}/mask -ref {salida}/t1_brain -applyxfm -init {fd}/reg/example_func2highres.mat -interp nearestneighbour -out {mask_f}")
        mask = mask_a & (a_rejilla(nib.load(mask_f), ref, 0) > 0.5)
        _, nombres = fsf(r, salida, f"{salida}/t1_brain")
        for k, nom in enumerate(nombres, 1):
            t = np.asanyarray(st.dataobj)[..., 0, etiquetas.index(f"{nom}#0_Tstat")].astype(np.float32)
            za = np.where(mask, stats.norm.isf(stats.t.sf(t, r["gl"])), 0).clip(-12, 12)   # t de AFNI a z
            zf_t1 = f"{fd}/zstat{k}_t1.nii.gz"
            if not os.path.exists(zf_t1):
                sh(f"flirt -in {fd}/stats/zstat{k} -ref {salida}/t1_brain -applyxfm -init {fd}/reg/example_func2highres.mat -out {zf_t1}")
            zf = np.where(mask, a_rejilla(nib.load(zf_t1), ref), 0)
            A = limpiar((t > r["umbral_t"]) & mask, vox)
            F = limpiar((zf > Z_UMBRAL) & mask, vox)
            ijk_a = np.unravel_index(np.argmax(np.where(A, za, -99)), za.shape)
            ijk_f = np.unravel_index(np.argmax(np.where(F, zf, -99)), zf.shape)
            pa, pf = nib.affines.apply_affine(st.affine, ijk_a), nib.affines.apply_affine(st.affine, ijk_f)
            m = {"dice": round(2 * (A & F).sum() / max(A.sum() + F.sum(), 1), 3),
                 "r_espacial": round(float(np.corrcoef(za[mask], zf[mask])[0, 1]), 3),
                 "vol_afni_ml": round(A.sum() * vox / 1000, 1), "vol_feat_ml": round(F.sum() * vox / 1000, 1),
                 "z_pico_afni": round(float(za[ijk_a]), 2), "z_pico_feat": round(float(zf[ijk_f]), 2),
                 "pico_afni_mm": [round(float(v), 1) for v in pa], "pico_feat_mm": [round(float(v), 1) for v in pf],
                 "distancia_picos_mm": round(float(np.linalg.norm(pa - pf)), 1)}
            if rois_i is not None and r["nombre"] == "verbos":
                rr = a_rejilla(rois_i, ref, 0).astype(int)
                izq, der = np.isin(rr, [1, 3]) & mask, np.isin(rr, [2, 4]) & mask
                m["li"] = {}
                for sw, z, u in (("afni", za, float(Z_UMBRAL)), ("feat", zf, float(Z_UMBRAL))):
                    m["li"][sw] = {"bootstrap": li_bootstrap(z, izq, der).get("li"), "conteo": li_conteo(z, izq, der, u)[0]}
            res["mapas"][nom] = m
            np.save(f"{salida}/{nom}_mascaras.npy", np.stack([A, F, mask]))
            print(nom, json.dumps(m, ensure_ascii=False))
        res.setdefault("rejilla", {"afni_stats": r["stats"], "vox_mm": [float(v) for v in st.header.get_zooms()[:3]]})
    json.dump(res, open(f"{salida}/comparacion.json", "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    {"correr": correr, "comparar": comparar}[sys.argv[1]](os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3]))

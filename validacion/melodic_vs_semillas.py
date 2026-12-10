#!/usr/bin/env python3
"""Compara las redes de reposo de Elocuente (semillas en AFNI) con un ICA de FSL MELODIC.

  python melodic_vs_semillas.py CASO SALIDA [ROIS_T1]

CASO es un caso de reposo ya procesado por pipeline/suite.py (mapas/reposo0/). MELODIC corre sobre
el BOLD crudo con un preprocesamiento propio de FSL (MCFLIRT, BET, 4 mm FWHM, pasa altas de 100 s)
y dimensionalidad automática, así que no comparte nada con la suite salvo los datos. Para cada red
de semilla buscamos el componente con mayor correlación espacial y medimos cuánto coinciden, y si
las semillas fijas cayeron dentro de la red que el ICA encontró por su cuenta.
"""
import json
import os
import subprocess
import sys

import nibabel as nib
import numpy as np
from scipy import ndimage
from scipy.ndimage import map_coordinates

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "pipeline"))
from p2_lateralidad import li_bootstrap  # noqa: E402

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
ENV = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
SEMILLAS = {"motor": ["mano_izq", "mano_der"], "lenguaje": ["IFG_izq", "IFG_der", "STGp_izq", "STGp_der"]}


def sh(cmd):
    subprocess.run(cmd, shell=True, check=True, env=ENV)


def a_rejilla(src, ref, orden=1):
    d = np.asanyarray(src.dataobj).astype(np.float32)
    ijk = np.indices(ref.shape[:3]).reshape(3, -1).T
    xyz = nib.affines.apply_affine(np.linalg.inv(src.affine) @ ref.affine, ijk).T
    if d.ndim == 3:
        return map_coordinates(d, xyz, order=orden, mode="constant").reshape(ref.shape[:3])
    return np.stack([map_coordinates(d[..., k], xyz, order=orden, mode="constant").reshape(ref.shape[:3])
                     for k in range(d.shape[3])], -1)


def preparar(caso, S):
    bold, t1 = f"{caso}/entradas/bold0.nii.gz", f"{caso}/anat.nii.gz"
    tr = json.load(open(f"{caso}/logs/meta_bold0.json")).get("RepetitionTime", 2.0)
    if os.path.exists(f"{S}/mel/melodic_IC.nii.gz"):
        return tr
    os.makedirs(S, exist_ok=True)
    sh(f"cp {t1} {S}/t1.nii.gz && bet {S}/t1 {S}/t1_brain -R -f 0.35")
    sh(f"mcflirt -in {bold} -out {S}/mc -plots")
    sh(f"fslmaths {S}/mc -Tmean {S}/media && bet {S}/media {S}/media_brain -f 0.3 -m")
    sigma_hp = 100 / (2 * tr)
    sh(f"fslmaths {S}/mc -mas {S}/media_brain_mask -kernel gauss {4 / 2.3548:.4f} -fmean -mas {S}/media_brain_mask {S}/suav")
    sh(f"fslmaths {S}/suav -Tmean {S}/m0 && fslmaths {S}/suav -bptf {sigma_hp:.2f} -1 -add {S}/m0 {S}/filtrado")
    sh(f"melodic -i {S}/filtrado -o {S}/mel -m {S}/media_brain_mask --tr={tr} --nobet --report --Oall")
    sh(f"epi_reg --epi={S}/media_brain --t1={S}/t1 --t1brain={S}/t1_brain --out={S}/func2t1")
    return tr


def main(caso, S, rois_t1=None):
    tr = preparar(caso, S)
    rep = json.load(open(f"{caso}/mapas/reposo0/reposo.json"))
    ref = nib.load(f"{caso}/mapas/reposo0/r_motor.nii.gz")
    vox = float(np.prod(ref.header.get_zooms()[:3]))
    for f in ("melodic_IC", "mask"):
        if not os.path.exists(f"{S}/{f}_t1.nii.gz"):
            interp = "-interp nearestneighbour" if f == "mask" else ""
            sh(f"flirt -in {S}/mel/{f} -ref {S}/t1_brain -applyxfm -init {S}/func2t1.mat {interp} -out {S}/{f}_t1")
    ic = a_rejilla(nib.load(f"{S}/melodic_IC_t1.nii.gz"), ref)
    mask = a_rejilla(nib.load(f"{S}/mask_t1.nii.gz"), ref, 0) > 0.5
    rr = a_rejilla(nib.load(rois_t1), ref, 0).astype(int) if rois_t1 else None
    res = {"componentes": int(ic.shape[-1]), "tr": tr, "redes": {}}
    for red, sems in SEMILLAS.items():
        z = np.asanyarray(nib.load(rep["redes"][red]["ruta"]).dataobj).astype(np.float32)
        m = mask & (z != 0)
        r = np.array([np.corrcoef(z[m], ic[..., k][m])[0, 1] for k in range(ic.shape[-1])])
        k = int(np.argmax(np.abs(r)))
        c = ic[..., k] * np.sign(r[k])
        A = (z > rep["z_umbral"]) & m
        B = (c > 3.0) & m           # convención habitual para mapas z de MELODIC
        d = ndimage.distance_transform_edt(~B, sampling=ref.header.get_zooms()[:3])
        sem = {}
        for s in sems:
            ijk = np.round(nib.affines.apply_affine(np.linalg.inv(ref.affine), rep["semillas_paciente_mm"][s])).astype(int)
            sem[s] = {"z_ica": round(float(c[tuple(ijk)]), 2), "dentro": bool(B[tuple(ijk)]),
                      "distancia_mm": round(float(d[tuple(ijk)]), 1)}
        orden = np.argsort(-np.abs(r))[:3]
        res["redes"][red] = {"componente": k + 1, "r_espacial": round(float(abs(r[k])), 3),
                             "siguientes": [[int(j) + 1, round(float(abs(r[j])), 3)] for j in orden[1:]],
                             "dice": round(2 * (A & B).sum() / max(A.sum() + B.sum(), 1), 3),
                             "vol_semilla_ml": round(A.sum() * vox / 1000, 1), "vol_ica_ml": round(B.sum() * vox / 1000, 1),
                             "semillas": sem}
        if rr is not None and red == "lenguaje":
            izq, der = np.isin(rr, [1, 3]) & m, np.isin(rr, [2, 4]) & m
            res["redes"][red]["li"] = {"semilla_suite": rep["lateralidad"]["global"],
                                       "ica": li_bootstrap(c, izq, der).get("li")}
        np.save(f"{S}/{red}_mapas.npy", np.stack([z, c, m.astype(np.float32)]))
        print(red, json.dumps(res["redes"][red], ensure_ascii=False))
    json.dump(res, open(f"{S}/comparacion.json", "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else None)

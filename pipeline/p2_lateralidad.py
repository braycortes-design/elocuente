#!/usr/bin/env python3
"""Paso 2 de la suite: índice de lateralidad (LI) del lenguaje sobre un mapa t de tarea en espacio nativo.

  1. T1 -> MNI152 (FSL bet + flirt + fnirt) y su inversa.
  2. ROIs de Harvard-Oxford (probabilidad máxima, umbral 25 %) partidas en izquierda/derecha por x MNI y
     llevadas al espacio del paciente: frontal (IFG opercular + triangular) y temporoparietal (STG y MTG
     posteriores, supramarginal, angular).
  3. LI por bootstrap ponderado por umbral (Wilke y Lidzba 2007) y, para comparar, LI por conteo de
     voxeles al umbral del reporte. Convención: +1 izquierdo, -1 derecho; |LI| < 0.2 = bilateral.

Uso: python p2_lateralidad.py --tmap stat_t.nii.gz --t1 T1.nii.gz --salida DIR [--umbral 3.35]
"""
import argparse
import json
import os
import subprocess
import sys

import nibabel as nib
import numpy as np
from scipy.ndimage import map_coordinates

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p1_reposo_mapas import li_bootstrap  # noqa: E402

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
MNI = f"{FSL}/data/standard/MNI152_T1_1mm_brain.nii.gz"
HO = f"{FSL}/data/atlases/HarvardOxford/HarvardOxford-cort-maxprob-thr25-1mm.nii.gz"
# Índices de Harvard-Oxford cortical (1-based en el mapa maxprob).
ROIS = {
    "frontal": [5, 6],                    # IFG pars triangularis, pars opercularis
    "temporoparietal": [10, 12, 20, 21],  # STG posterior, MTG posterior, supramarginal posterior, angular
}


def sh(cmd):
    env = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
    subprocess.run(cmd, shell=True, check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def li_conteo(t, izq, der, u):
    ni, nd = int((t[izq] > u).sum()), int((t[der] > u).sum())
    return None if ni + nd == 0 else round((ni - nd) / (ni + nd), 3), ni, nd


def etiqueta(li):
    if li is None:
        return "sin activación suficiente"
    return "izquierdo" if li >= 0.2 else "derecho" if li <= -0.2 else "bilateral"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmap", required=True); ap.add_argument("--t1", required=True)
    ap.add_argument("--salida", required=True); ap.add_argument("--umbral", type=float, default=3.35)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    S = lambda n: os.path.join(a.salida, n)  # noqa: E731

    if not os.path.exists(S("mni2t1_warp.nii.gz")):
        sh(f"bet {a.t1} {S('t1_brain')} -R -f 0.35")
        sh(f"flirt -in {S('t1_brain')} -ref {MNI} -omat {S('t12mni.mat')} -dof 12")
        sh(f"fnirt --in={a.t1} --aff={S('t12mni.mat')} --config=T1_2_MNI152_2mm --cout={S('t12mni_warp')}")
        sh(f"invwarp -w {S('t12mni_warp')} -o {S('mni2t1_warp')} -r {a.t1}")
    # Atlas partido en L/R en MNI (x < 0 = izquierda), luego al T1.
    hoi = nib.load(HO)
    ho = np.asanyarray(hoi.dataobj).astype(np.int16)
    x = nib.affines.apply_affine(hoi.affine, np.indices(ho.shape).reshape(3, -1).T)[:, 0].reshape(ho.shape)
    lr = np.zeros_like(ho)
    for k, (nombre, etis) in enumerate(ROIS.items()):
        en = np.isin(ho, etis)
        lr[en & (x < 0)] = 2 * k + 1
        lr[en & (x >= 0)] = 2 * k + 2
    nib.save(nib.Nifti1Image(lr, hoi.affine), S("rois_mni.nii.gz"))
    sh(f"applywarp -i {S('rois_mni.nii.gz')} -r {a.t1} -w {S('mni2t1_warp')} -o {S('rois_t1')} --interp=nn")

    ti = nib.load(a.tmap)
    t = np.asanyarray(ti.dataobj).astype(np.float32).squeeze()
    ri = nib.load(S("rois_t1.nii.gz"))
    r = np.asanyarray(ri.dataobj)
    ijk = np.indices(t.shape).reshape(3, -1).T
    rr = map_coordinates(r.astype(np.float32), nib.affines.apply_affine(np.linalg.inv(ri.affine) @ ti.affine, ijk).T,
                         order=0, mode="constant").reshape(t.shape).astype(int)
    res = {"umbral_t": a.umbral, "convencion": "+1 izquierdo, -1 derecho, |LI|<0.2 bilateral", "rois": {}}
    union_i = np.zeros(t.shape, bool); union_d = np.zeros(t.shape, bool)
    for k, nombre in enumerate(ROIS):
        izq, der = rr == 2 * k + 1, rr == 2 * k + 2
        union_i |= izq; union_d |= der
        b = li_bootstrap(t, izq, der)
        c, ni, nd = li_conteo(t, izq, der, a.umbral)
        res["rois"][nombre] = {"li_bootstrap": b.get("li"), "li_conteo": c, "vox_izq": ni, "vox_der": nd,
                               "lado": etiqueta(b.get("li")), "curva": b}
    b = li_bootstrap(t, union_i, union_d)
    c, ni, nd = li_conteo(t, union_i, union_d, a.umbral)
    res["global"] = {"li_bootstrap": b.get("li"), "li_conteo": c, "vox_izq": ni, "vox_der": nd, "lado": etiqueta(b.get("li"))}
    json.dump(res, open(S("lateralidad.json"), "w"), indent=1, ensure_ascii=False)
    for k, v in list(res["rois"].items()) + [("global", res["global"])]:
        print(f"{k:16s} LI bootstrap {v['li_bootstrap']}  LI conteo {v['li_conteo']}  ({v['vox_izq']} izq / {v['vox_der']} der)  {v['lado']}")


if __name__ == "__main__":
    main()

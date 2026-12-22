#!/usr/bin/env python3
"""Paso 2 de la suite: índice de lateralidad (LI) del lenguaje sobre un mapa t de tarea en espacio nativo.

  1. T1 -> MNI152 (FSL flirt + fnirt) y su inversa. Si el T1 aún trae cráneo, antes pasa por bet; con --sin_craneo
     se usa tal cual, porque un segundo recorte se come la corteza.
  2. ROIs de Harvard-Oxford (probabilidad máxima, umbral 25 %) partidas en izquierda/derecha por x MNI y
     llevadas al espacio del paciente: frontal (IFG opercular + triangular) y temporoparietal (STG y MTG
     posteriores, supramarginal, angular).
  3. LI por bootstrap ponderado por umbral (Wilke y Lidzba 2007) y, para comparar, LI por conteo de
     voxeles al umbral del reporte. Convención: +1 izquierdo, -1 derecho; |LI| < 0.2 = bilateral.
     Si ningún voxel de la región pasa el umbral, el lado es "no evaluable": el bootstrap todavía da un número,
     pero sale de señal subumbral y no debe leerse como dominancia.
  4. LI por vía (Hickok y Poeppel 2007, Saur 2008): dorsal (IFG opercular, premotor ventral, STG posterior,
     planum temporale, opérculo parietal, supramarginal) y ventral (IFG triangular, orbitaria lateral, polo
     temporal, STG anterior, MTG, ITG y fusiforme temporal posterior, que es el área de lenguaje temporal basal).
     El fusiforme temporooccipital queda fuera: con estímulos escritos se activa por lectura (área visual de la
     forma de las palabras), no por la tarea.

Con --lesion (máscara en el espacio del T1), la lesión dilatada 4 mm se excluye de la función de costo de FLIRT
(-inweight) y FNIRT (--inmask), para que el tumor no arrastre el atlas.

Uso: python p2_lateralidad.py --tmap stat_t.nii.gz --t1 T1.nii.gz --salida DIR [--umbral 3.35] [--lesion L.nii.gz]
       [--sin_craneo]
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
# Vías: (índice HO, restricción en MNI). "z<40" deja fuera la corteza motora primaria del precentral;
# "ax>28" deja la orbitaria lateral (pars orbitalis) y no la medial.
VIAS = {
    "dorsal": [(6, None), (7, "z<40"), (10, None), (46, None), (43, None), (19, None), (20, None)],
    "ventral": [(5, None), (33, "ax>28"), (8, None), (9, None), (11, None), (12, None), (13, None),
                (14, None), (15, None), (16, None), (38, None)],
}
NOMBRES_HO = {5: "IFG triangular", 6: "IFG opercular", 7: "precentral ventral", 8: "polo temporal", 9: "STG anterior",
              10: "STG posterior", 11: "MTG anterior", 12: "MTG posterior", 13: "MTG temporooccipital",
              14: "ITG anterior", 15: "ITG posterior", 16: "ITG temporooccipital", 19: "supramarginal anterior",
              20: "supramarginal posterior", 33: "orbitaria lateral", 38: "fusiforme temporal posterior",
              43: "opérculo parietal", 46: "planum temporale"}


def sh(cmd):
    env = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
    subprocess.run(cmd, shell=True, check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def li_conteo(t, izq, der, u):
    ni, nd = int((t[izq] > u).sum()), int((t[der] > u).sum())
    return None if ni + nd == 0 else round((ni - nd) / (ni + nd), 3), ni, nd


def etiqueta(li, ni=None, nd=None):
    if ni is not None and ni + nd == 0:
        return "no evaluable"
    if li is None:
        return "sin activación suficiente"
    return "izquierdo" if li >= 0.2 else "derecho" if li <= -0.2 else "bilateral"


def li_magnitud(coef, valido, izq, der):
    """LI sin umbral con la magnitud: media del % de cambio positivo en cada ROI homóloga (sugerencia de G. Chen en el
    foro de AFNI: comparar magnitudes en lugar de contar vóxeles sobre un umbral)."""
    if coef is None:
        return None
    mi = np.clip(coef[izq & valido], 0, None)
    md = np.clip(coef[der & valido], 0, None)
    if not mi.size or not md.size or mi.mean() + md.mean() <= 0:
        return None
    return round(float((mi.mean() - md.mean()) / (mi.mean() + md.mean())), 3)


def fila(t, izq, der, u, coef=None):
    """LI de una región: bootstrap, conteo, magnitud, lado, y aviso si el conteo y el bootstrap no dan el mismo lado."""
    b = li_bootstrap(t, izq, der)
    c, ni, nd = li_conteo(t, izq, der, u)
    lado = etiqueta(b.get("li"), ni, nd)
    f = {"li_bootstrap": b.get("li"), "li_conteo": c, "li_magnitud": li_magnitud(coef, t != 0, izq, der),
         "vox_izq": ni, "vox_der": nd, "lado": lado, "curva": b}
    if lado not in ("no evaluable", "sin activación suficiente") and etiqueta(c) != lado:
        f["aviso"] = f"el conteo al umbral da {etiqueta(c)} ({ni} izq / {nd} der): revisar la curva"
    return f


def registrar(t1, S, lesion=None, sin_craneo=False):
    """T1 -> MNI152 y su inversa. Con lesión, la excluye (dilatada 4 mm) de la función de costo."""
    peso = ""
    if lesion:
        from scipy.ndimage import distance_transform_edt
        ti = nib.load(t1)
        li = nib.load(lesion)
        d = np.asanyarray(li.dataobj).astype(np.float32).squeeze()
        ijk = np.indices(ti.shape[:3]).reshape(3, -1).T
        les = map_coordinates(d, nib.affines.apply_affine(np.linalg.inv(li.affine) @ ti.affine, ijk).T,
                              order=0, mode="constant").reshape(ti.shape[:3]) > 0
        lejos = distance_transform_edt(~les, sampling=ti.header.get_zooms()[:3]) > 4
        nib.save(nib.Nifti1Image(lejos.astype(np.uint8), ti.affine), S("costo_sin_lesion.nii.gz"))
        peso = S("costo_sin_lesion.nii.gz")
    cerebro = t1
    if not sin_craneo:
        cerebro = S("t1_brain")
        sh(f"bet {t1} {cerebro} -R -f 0.35")
    sh(f"flirt -in {cerebro} -ref {MNI} -omat {S('t12mni.mat')} -dof 12" + (f" -inweight {peso}" if peso else ""))
    sh(f"fnirt --in={t1} --aff={S('t12mni.mat')} --config=T1_2_MNI152_2mm --cout={S('t12mni_warp')}"
       + (f" --inmask={peso}" if peso else ""))
    sh(f"invwarp -w {S('t12mni_warp')} -o {S('mni2t1_warp')} -r {t1}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmap", required=True); ap.add_argument("--t1", required=True)
    ap.add_argument("--salida", required=True); ap.add_argument("--umbral", type=float, default=3.35)
    ap.add_argument("--lesion", help="máscara de la lesión en el espacio del T1, para el registro")
    ap.add_argument("--coef", help="coeficiente de la misma tarea (% de cambio, AFNI con scale), para el LI por magnitud")
    ap.add_argument("--sin_craneo", action="store_true", help="el T1 ya viene sin cráneo (el anat de afni_proc)")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    S = lambda n: os.path.join(a.salida, n)  # noqa: E731

    if not os.path.exists(S("mni2t1_warp.nii.gz")):
        registrar(a.t1, S, a.lesion, a.sin_craneo)
    # Atlas partido en L/R en MNI (x < 0 = izquierda), luego al T1. Códigos: ROIS primero, luego cada región de
    # las vías (2k+1 izquierda, 2k+2 derecha).
    hoi = nib.load(HO)
    ho = np.asanyarray(hoi.dataobj).astype(np.int16)
    xyz = nib.affines.apply_affine(hoi.affine, np.indices(ho.shape).reshape(3, -1).T).reshape(*ho.shape, 3)
    x, z = xyz[..., 0], xyz[..., 2]
    lr = np.zeros_like(ho)
    for k, (nombre, etis) in enumerate(ROIS.items()):
        en = np.isin(ho, etis)
        lr[en & (x < 0)] = 2 * k + 1
        lr[en & (x >= 0)] = 2 * k + 2
    lr_v = np.zeros_like(ho)
    cod_v = {}
    for via, regiones in VIAS.items():
        for e, cond in regiones:
            k = len(cod_v)
            en = ho == e
            if cond == "z<40":
                en &= z < 40
            elif cond == "ax>28":
                en &= np.abs(x) > 28
            lr_v[en & (x < 0)] = 2 * k + 1
            lr_v[en & (x >= 0)] = 2 * k + 2
            cod_v[(via, e)] = k
    nib.save(nib.Nifti1Image(lr_v, hoi.affine), S("vias_mni.nii.gz"))
    sh(f"applywarp -i {S('vias_mni.nii.gz')} -r {a.t1} -w {S('mni2t1_warp')} -o {S('vias_t1')} --interp=nn")
    nib.save(nib.Nifti1Image(lr, hoi.affine), S("rois_mni.nii.gz"))
    sh(f"applywarp -i {S('rois_mni.nii.gz')} -r {a.t1} -w {S('mni2t1_warp')} -o {S('rois_t1')} --interp=nn")

    ti = nib.load(a.tmap)
    t = np.asanyarray(ti.dataobj).astype(np.float32).squeeze()
    coef = None
    if a.coef:
        ci = nib.load(a.coef)
        coef = np.asanyarray(ci.dataobj).astype(np.float32).squeeze()
        if coef.shape != t.shape or not np.allclose(ci.affine, ti.affine, atol=1e-3):
            coef = map_coordinates(coef, nib.affines.apply_affine(np.linalg.inv(ci.affine) @ ti.affine,
                                   np.indices(t.shape).reshape(3, -1).T).T, order=1, mode="constant").reshape(t.shape)
    ri = nib.load(S("rois_t1.nii.gz"))
    r = np.asanyarray(ri.dataobj)
    ijk = np.indices(t.shape).reshape(3, -1).T
    rr = map_coordinates(r.astype(np.float32), nib.affines.apply_affine(np.linalg.inv(ri.affine) @ ti.affine, ijk).T,
                         order=0, mode="constant").reshape(t.shape).astype(int)
    vi = nib.load(S("vias_t1.nii.gz"))
    rv = map_coordinates(np.asanyarray(vi.dataobj).astype(np.float32),
                         nib.affines.apply_affine(np.linalg.inv(vi.affine) @ ti.affine, ijk).T,
                         order=0, mode="constant").reshape(t.shape).astype(int)
    res = {"umbral_t": a.umbral, "convencion": "+1 izquierdo, -1 derecho, |LI|<0.2 bilateral", "rois": {}}
    union_i = np.zeros(t.shape, bool); union_d = np.zeros(t.shape, bool)
    for k, nombre in enumerate(ROIS):
        izq, der = rr == 2 * k + 1, rr == 2 * k + 2
        union_i |= izq; union_d |= der
        res["rois"][nombre] = fila(t, izq, der, a.umbral, coef)
    g = fila(t, union_i, union_d, a.umbral, coef)
    g.pop("curva")
    res["global"] = g
    res["vias"] = {}
    for via, regiones in VIAS.items():
        I = np.zeros(t.shape, bool); D = np.zeros(t.shape, bool); por = {}
        for e, _ in regiones:
            k = cod_v[(via, e)]
            i, d = rv == 2 * k + 1, rv == 2 * k + 2
            I |= i; D |= d
            por[NOMBRES_HO[e]] = {"vox_izq": int((t[i] > a.umbral).sum()), "vox_der": int((t[d] > a.umbral).sum())}
        f = fila(t, I, D, a.umbral, coef)
        f.pop("curva")
        f["por_region"] = por
        res["vias"][via] = f
    res["registro_con_lesion"] = bool(a.lesion)
    json.dump(res, open(S("lateralidad.json"), "w"), indent=1, ensure_ascii=False)
    for k, v in list(res["rois"].items()) + [("global", res["global"])] + [(f"vía {n}", w) for n, w in res["vias"].items()]:
        print(f"{k:16s} LI bootstrap {v['li_bootstrap']}  LI conteo {v['li_conteo']}  LI magnitud {v['li_magnitud']}  ({v['vox_izq']} izq / {v['vox_der']} der)  "
              f"{v['lado']}" + (f"  [{v['aviso']}]" if v.get("aviso") else ""))


if __name__ == "__main__":
    main()

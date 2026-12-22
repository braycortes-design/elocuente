#!/usr/bin/env python3
"""Lleva un mapa t a la rejilla del T1 y lo recorta al parénquima (sustancia gris + blanca, sin LCR).

Sin esto el mapa se sale del cerebro: el suavizado espacial arrastra señal cortical hacia la convexidad, el LCR
de los ventrículos y el aire, y el reporte muestra activación donde no hay tejido. La máscara sale de FSL FAST
sobre el T1 sin cráneo (pve GM + WM > 0.5, componente mayor). Después aplica el clúster mínimo para que no queden
voxeles sueltos en el borde.

Junto a la lesión FAST no sirve: clasifica el edema y el tumor como LCR o fondo, y el recorte borraría justo la
corteza perilesional, donde un falso negativo es más caro. Si se da --lesion, dentro de la lesión y de un margen
alrededor (--margen_mm, 15 por omisión) la máscara es el cerebro entero (--cerebro, el T1 sin cráneo), y los clústeres que
tocan esa zona se conservan aunque sean menores que el mínimo.

Uso: python enmascarar.py --tmap t.nii.gz --mascara parenquima.nii.gz --salida t_par.nii.gz [--umbral 3.35]
       [--cluster_mm3 160] [--lesion lesion.nii.gz --cerebro t1_brain.nii.gz --margen_mm 15]
La última línea de la salida es JSON con los volúmenes, para que la suite los muestre.
"""
import argparse
import json

import nibabel as nib
import numpy as np
from scipy.ndimage import distance_transform_edt, label, map_coordinates


def a_rejilla(ruta, ref, orden):
    """Remuestrea un volumen a la rejilla de ref (imagen nibabel) por coordenadas de mundo."""
    img = nib.load(ruta)
    d = np.asanyarray(img.dataobj).astype(np.float32).squeeze()
    if d.ndim == 4:
        d = d[..., 0]
    ijk = np.indices(ref.shape[:3]).reshape(3, -1).T
    return map_coordinates(d, nib.affines.apply_affine(np.linalg.inv(img.affine) @ ref.affine, ijk).T,
                           order=orden, mode="constant").reshape(ref.shape[:3])


def zona_perilesional(lesion, cerebro, ref, margen_mm):
    """Lesión más un margen en mm, dentro del cerebro (y la lesión completa aunque el recorte la haya tocado)."""
    les = a_rejilla(lesion, ref, 0) > 0
    if not les.any():
        return les
    zooms = ref.header.get_zooms()[:3]
    cerca = distance_transform_edt(~les, sampling=zooms) <= margen_mm
    cer = a_rejilla(cerebro, ref, 0) > 0 if cerebro else np.ones(ref.shape[:3], bool)
    return (cerca & cer) | les


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmap", required=True); ap.add_argument("--mascara", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--umbral", type=float, default=3.35); ap.add_argument("--cluster_mm3", type=float, default=160)
    ap.add_argument("--lesion"); ap.add_argument("--cerebro"); ap.add_argument("--margen_mm", type=float, default=15)
    a = ap.parse_args()
    mi = nib.load(a.mascara)
    par = np.asanyarray(mi.dataobj) > 0
    zona = zona_perilesional(a.lesion, a.cerebro, mi, a.margen_mm) if a.lesion else np.zeros(par.shape, bool)
    m = par | zona
    tt = a_rejilla(a.tmap, mi, 1)
    vv = float(np.prod(mi.header.get_zooms()[:3])) / 1000          # mL por voxel
    fuera = float(((tt > a.umbral) & ~m).sum())
    rescatado_fast = float(((tt > a.umbral) & zona & ~par).sum())   # lo que FAST habría quitado junto a la lesión
    tt = np.where(m, tt, 0)
    sup = tt > a.umbral
    etq, n = label(sup)
    rescatado_cluster = 0.0
    if n:
        grande = (np.bincount(etq.ravel()) * vv * 1000 >= a.cluster_mm3)
        toca = np.zeros(n + 1, bool)
        toca[np.unique(etq[zona & sup])] = True
        toca[0] = False
        ok = grande | toca
        rescatado_cluster = float((sup & toca[etq] & ~grande[etq]).sum())
        tt = np.where(sup & ~ok[etq], 0, tt)
    nib.save(nib.Nifti1Image(tt.astype(np.float32), mi.affine), a.salida)
    queda = float((tt > a.umbral).sum())
    print(f"{a.tmap.split('/')[-1]}: {fuera * vv:.1f} mL sobre umbral quedaban fuera del parénquima y se quitaron; "
          f"quedan {queda * vv:.1f} mL"
          + (f"; junto a la lesión se conservaron {rescatado_fast * vv:.2f} mL que FAST habría quitado y "
             f"{rescatado_cluster * vv:.2f} mL en clústeres pequeños" if a.lesion else ""))
    print(json.dumps({"fuera_ml": round(fuera * vv, 2), "queda_ml": round(queda * vv, 2),
                      "zona_perilesional_ml": round(float(zona.sum()) * vv, 1) if a.lesion else None,
                      "rescatado_fast_ml": round(rescatado_fast * vv, 2) if a.lesion else None,
                      "rescatado_cluster_ml": round(rescatado_cluster * vv, 2) if a.lesion else None}))


if __name__ == "__main__":
    main()

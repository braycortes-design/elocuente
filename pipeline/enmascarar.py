#!/usr/bin/env python3
"""Lleva un mapa t a la rejilla del T1 y lo recorta al parénquima (sustancia gris + blanca, sin LCR).

Sin esto el mapa se sale del cerebro: el suavizado espacial (6 mm) arrastra señal cortical hacia la
convexidad, el LCR de los ventrículos y el aire, y el reporte muestra activación donde no hay tejido.
La máscara sale de FSL FAST sobre el T1 sin cráneo (pve GM + WM > 0.5, componente mayor).
Después aplica el clúster mínimo para que no queden voxeles sueltos en el borde.

Uso: python enmascarar.py --tmap t.nii.gz --mascara parenquima.nii.gz --salida t_par.nii.gz [--umbral 3.35] [--cluster_mm3 160]
"""
import argparse

import nibabel as nib
import numpy as np
from scipy.ndimage import label, map_coordinates


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmap", required=True); ap.add_argument("--mascara", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--umbral", type=float, default=3.35); ap.add_argument("--cluster_mm3", type=float, default=160)
    a = ap.parse_args()
    mi = nib.load(a.mascara)
    m = np.asanyarray(mi.dataobj) > 0
    ti = nib.load(a.tmap)
    t = np.asanyarray(ti.dataobj).astype(np.float32).squeeze()
    ijk = np.indices(m.shape).reshape(3, -1).T
    tt = map_coordinates(t, nib.affines.apply_affine(np.linalg.inv(ti.affine) @ mi.affine, ijk).T,
                         order=1, mode="constant").reshape(m.shape)
    fuera = float(((tt > a.umbral) & ~m).sum())
    tt = np.where(m, tt, 0)
    sup = tt > a.umbral
    etq, n = label(sup)
    vv = float(np.prod(mi.header.get_zooms()[:3]))
    if n:
        sup_ok = (np.bincount(etq.ravel()) * vv >= a.cluster_mm3)[etq] & sup
        tt = np.where(sup | (tt <= a.umbral), tt, 0)
        tt = np.where(sup & ~sup_ok, 0, tt)
    nib.save(nib.Nifti1Image(tt.astype(np.float32), mi.affine), a.salida)
    print(f"{a.tmap.split('/')[-1]}: {fuera * vv / 1000:.1f} mL sobre umbral quedaban fuera del parénquima y se quitaron; "
          f"quedan {float((tt > a.umbral).sum()) * vv / 1000:.1f} mL")


if __name__ == "__main__":
    main()

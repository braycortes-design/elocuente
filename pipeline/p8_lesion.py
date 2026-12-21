#!/usr/bin/env python3
"""Borrador automático de la lesión desde el FLAIR, para revisar y corregir a mano.

Sólo corre si el caso lo pide ("lesion": "auto" y "flair": ruta). No sustituye a una lesión dibujada:
  1. FLAIR al marco del anat de AFNI: primero por coordenadas del escáner y luego FLIRT rígido (6 gl, normmi,
     sin búsqueda), para no caer en mínimos locales con un giro grande.
  2. FLAIR normalizado con la mediana y la MAD del hemisferio contrario (el más sano: el de menor señal media),
     suavizado 2 mm.
  3. z >= 2 dentro del cerebro erosionado 2 mm; componente conexo mayor del hemisferio afectado; cierre y relleno
     de huecos (núcleo necrótico o quístico, que en FLAIR puede no brillar).

Funciona con lesiones hiperintensas en FLAIR (gliomas, edema). No sirve para cavidades con LCR ni para lesiones
pequeñas o bilaterales: el reporte lo marca como borrador.

Uso: python p8_lesion.py --flair flair.nii.gz --anat anat.nii.gz --salida DIR [--z 2.0]
Salida: DIR/lesion.nii.gz (en el marco del anat), DIR/flair_anat.nii.gz, DIR/lesion.json
"""
import argparse
import json
import os
import subprocess

import nibabel as nib
import numpy as np
from scipy import ndimage as ndi

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))


def sh(cmd):
    env = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
    subprocess.run(cmd, shell=True, check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def a_marco(mov, ref):
    """Remuestrea mov (imagen nibabel) a la rejilla de ref por coordenadas del escáner."""
    d = np.asanyarray(mov.dataobj).astype(np.float32).squeeze()
    if d.ndim == 4:
        d = d[..., 0]
    ijk = np.indices(ref.shape[:3]).reshape(3, -1).T
    return ndi.map_coordinates(d, nib.affines.apply_affine(np.linalg.inv(mov.affine) @ ref.affine, ijk).T,
                               order=1, mode="constant").reshape(ref.shape[:3])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flair", required=True); ap.add_argument("--anat", required=True)
    ap.add_argument("--salida", required=True); ap.add_argument("--z", type=float, default=2.0)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    S = lambda n: os.path.join(a.salida, n)  # noqa: E731

    ai = nib.load(a.anat)
    A = np.asanyarray(ai.dataobj).astype(np.float32).squeeze()
    nib.save(nib.Nifti1Image(a_marco(nib.load(a.flair), ai), ai.affine), S("flair_mundo.nii.gz"))
    sh(f"flirt -in {S('flair_mundo.nii.gz')} -ref {a.anat} -dof 6 -cost normmi -nosearch "
       f"-omat {S('flair_afinado.mat')} -out {S('flair_anat.nii.gz')}")
    F = np.asanyarray(nib.load(S("flair_anat.nii.gz")).dataobj).astype(np.float32)
    zooms = ai.header.get_zooms()[:3]
    vv = float(np.prod(zooms)) / 1000

    cer_total = ndi.binary_fill_holes(A > 0)
    cer = ndi.distance_transform_edt(cer_total, sampling=zooms) > 2
    xyz = nib.affines.apply_affine(ai.affine, np.indices(A.shape).reshape(3, -1).T).reshape(*A.shape, 3)
    xm = float(xyz[..., 0][cer].mean())
    izq, der = cer & (xyz[..., 0] < xm - 5), cer & (xyz[..., 0] > xm + 5)
    # Hemisferio de referencia: el de menor FLAIR medio (el afectado brilla más).
    ref = der if np.median(F[der]) <= np.median(F[izq]) else izq
    lado = "izquierdo" if ref is der else "derecho"
    med = float(np.median(F[ref])); mad = float(np.median(np.abs(F[ref] - med)) * 1.4826)
    z = (F - med) / mad
    s = [2.0 / q for q in zooms]
    z = ndi.gaussian_filter(np.where(cer, z, 0), s) / np.maximum(ndi.gaussian_filter(cer.astype(np.float32), s), 1e-3)
    etq, n = ndi.label(cer & (z > a.z))
    tam = np.bincount(etq.ravel()); tam[0] = 0
    del_lado = (xyz[..., 0] < xm) if lado == "izquierdo" else (xyz[..., 0] > xm)
    cand = [k for k in np.argsort(tam)[::-1][:20] if tam[k] > 0 and del_lado[etq == k].mean() > 0.5]
    info = {"metodo": f"FLAIR z >= {a.z:g} frente al hemisferio contrario, suavizado 2 mm", "borrador": True,
            "hemisferio": lado, "linea_media_x": round(xm, 1)}
    if not cand:
        info.update(lesion_ml=0, motivo="sin hiperintensidad FLAIR suficiente en un hemisferio")
        json.dump(info, open(S("lesion.json"), "w"), indent=1, ensure_ascii=False)
        print(json.dumps(info, ensure_ascii=False))
        return
    les = etq == cand[0]
    les = ndi.binary_closing(les, structure=ndi.generate_binary_structure(3, 1), iterations=3)
    for ax in range(3):
        les = np.stack([ndi.binary_fill_holes(c) for c in np.moveaxis(les, ax, 0)], ax)
    les = ndi.binary_fill_holes(les) & cer_total
    nib.save(nib.Nifti1Image(les.astype(np.uint8), ai.affine), S("lesion.nii.gz"))
    info.update(lesion_ml=round(float(les.sum()) * vv, 1),
                centro_mm=[round(float(v), 1) for v in xyz[les].mean(0)],
                otros_componentes_ml=[round(float(tam[k]) * vv, 2) for k in cand[1:4]])
    json.dump(info, open(S("lesion.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()

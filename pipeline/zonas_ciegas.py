#!/usr/bin/env python3
"""Mapa de zonas ciegas: dónde la ausencia de activación no significa nada.

La OHBM (Voets 2025) y el dictado de la ASFNR piden señalar las zonas donde el BOLD no es fiable. Por cada corrida de
AFNI (rejilla final de 2 mm) se marcan cuatro causas, de la más grave a la menos:

  1 sin señal     dentro del cerebro del T1 pero fuera de la máscara del EPI (no hay datos)
  2 caída         EPI base por debajo del 40 % de la mediana del cerebro (susceptibilidad: base del cráneo, senos,
                  hemosiderina, clips o grapas, aire posquirúrgico)
  3 tSNR bajo     tSNR antes de suavizar por debajo del 40 % de la mediana del cerebro
  4 cavidad       dentro de la lesión, vóxeles que FAST clasifica como LCR (necrosis, quiste o resección)

Con varias corridas se toma la unión: basta que una corrida sea ciega en un vóxel para marcarlo. Sólo cuenta el
parénquima (GM + WM de FAST) y, junto a la lesión, el cerebro entero a 15 mm, igual que el recorte de los mapas; así
el LCR de los surcos y los ventrículos, con tSNR bajo por naturaleza, no se marca. Se descartan grupos menores de
0.1 mL. Los umbrales relativos son criterio del centro; ninguna guía fija un número.

Uso: python zonas_ciegas.py --afni DIR [DIR ...] --anat anat.nii.gz --salida DIR
         [--csf fast_pve_0.nii.gz --lesion lesion.nii.gz --rois rois_t1.nii.gz --nombres "Lenguaje · semántica" ...]
Salida: DIR/zonas_ciegas.nii.gz (códigos 1–4 en la rejilla del T1) y DIR/zonas_ciegas.json
"""
import argparse
import json
import os
import subprocess

import nibabel as nib
import numpy as np
from scipy.ndimage import binary_opening, distance_transform_edt, label, map_coordinates

AFNI = os.path.expanduser("~/abin")
CAUSAS = {1: "sin señal", 2: "caída de señal", 3: "tSNR bajo", 4: "cavidad"}
FRACCION = 0.4


def leer_afni(prefijo, salida):
    """Dataset +orig de AFNI a NIfTI (nibabel no lee BRIK comprimido de forma fiable)."""
    if not os.path.exists(salida):
        subprocess.run([f"{AFNI}/3dAFNItoNIFTI", "-overwrite", "-prefix", salida, prefijo], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    im = nib.load(salida)
    return np.asanyarray(im.dataobj).astype(np.float32).squeeze(), im.affine


def a_rejilla(vol, afin, ref_shape, ref_afin, orden=0):
    ijk = np.indices(ref_shape).reshape(3, -1).T
    return map_coordinates(vol, nib.affines.apply_affine(np.linalg.inv(afin) @ ref_afin, ijk).T,
                           order=orden, mode="constant").reshape(ref_shape)


def una_corrida(d, tmp):
    """Códigos 1–3 en la rejilla de 2 mm de la corrida."""
    sub = next(f.split(".")[1].split("+")[0] for f in os.listdir(d) if f.startswith("full_mask.") and f.endswith(".HEAD"))
    L = lambda n, f: leer_afni(os.path.join(d, n), os.path.join(tmp, f))  # noqa: E731
    cer, af = L(f"mask_anat.{sub}+orig", "mask_anat.nii.gz")
    epim, _ = L(f"full_mask.{sub}+orig", "full_mask.nii.gz")
    base, _ = L("final_epi_vr_base_min_outlier+orig", "epi_base.nii.gz")
    tsnr_f = next((f for f in os.listdir(d) if f.startswith("TSNR.vreg.r01.") and f.endswith(".HEAD")), None)
    tsnr = L(tsnr_f[:-5], "tsnr_vreg.nii.gz")[0] if tsnr_f else None
    cer, epim = cer > 0, epim > 0
    cod = np.zeros(cer.shape, np.uint8)
    dentro = cer & epim
    # Sin señal: limpio de vóxeles sueltos del borde, que son diferencias de máscara y no huecos reales.
    sin = binary_opening(cer & ~epim, iterations=1)
    med = np.median(base[dentro])
    caida = dentro & (base < FRACCION * med)
    cod[sin] = 1
    cod[(cod == 0) & caida] = 2
    info = {"mediana_epi": round(float(med), 1)}
    if tsnr is not None:
        mt = np.median(tsnr[dentro])
        cod[(cod == 0) & dentro & (tsnr < FRACCION * mt)] = 3
        info["mediana_tsnr"] = round(float(mt), 1)
    return cod, af, cer, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--afni", nargs="+", required=True); ap.add_argument("--nombres", nargs="*")
    ap.add_argument("--anat", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--csf"); ap.add_argument("--lesion"); ap.add_argument("--rois")
    ap.add_argument("--parenquima", help="GM + WM en la rejilla del T1; sin ella se usa el cerebro de AFNI")
    ap.add_argument("--margen_mm", type=float, default=15.0)
    ap.add_argument("--min_ml", type=float, default=0.1)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    ai = nib.load(a.anat)
    forma, afin = ai.shape[:3], ai.affine
    vv = float(np.prod(ai.header.get_zooms()[:3])) / 1000
    total = np.zeros(forma, np.uint8)
    cerebro = np.zeros(forma, bool)
    corridas = []
    for k, d in enumerate(a.afni):
        tmp = os.path.join(a.salida, f"corrida{k}"); os.makedirs(tmp, exist_ok=True)
        cod, af, cer, info = una_corrida(d, tmp)
        c = a_rejilla(cod.astype(np.float32), af, forma, afin).astype(np.uint8)
        cerebro |= a_rejilla(cer.astype(np.float32), af, forma, afin) > 0.5
        nombre = (a.nombres or [])[k] if a.nombres and k < len(a.nombres) else f"corrida {k + 1}"
        corridas.append({"serie": nombre, **info, **{CAUSAS[i]: round(float((c == i).sum()) * vv, 1) for i in (1, 2, 3)}})
        # Unión: gana la causa más grave (código menor) donde ya había otra.
        nuevo = (c > 0) & ((total == 0) | (c < total))
        total[nuevo] = c[nuevo]
    les = None
    if a.lesion:
        li = nib.load(a.lesion)
        les = a_rejilla(np.asanyarray(li.dataobj).astype(np.float32).squeeze(), li.affine, forma, afin) > 0.5
        if a.csf:
            ci = nib.load(a.csf)
            csf = a_rejilla(np.asanyarray(ci.dataobj).astype(np.float32).squeeze(), ci.affine, forma, afin, 1) > 0.5
            total[(total == 0) & les & csf] = 4
    valido = cerebro.copy()
    if a.parenquima:
        valido &= np.asanyarray(nib.load(a.parenquima).dataobj) > 0
    if les is not None and les.any():
        valido |= cerebro & (distance_transform_edt(~les, sampling=ai.header.get_zooms()[:3]) <= a.margen_mm)
        valido |= les
    total[~valido] = 0
    etq, n = label(total > 0)
    if n:
        tam = np.bincount(etq.ravel()) * vv
        total[(etq > 0) & (tam[etq] < a.min_ml)] = 0
    cerebro = valido
    nib.save(nib.Nifti1Image(total, afin), os.path.join(a.salida, "zonas_ciegas.nii.gz"))

    res = {"criterio": f"EPI o tSNR < {int(FRACCION * 100)} % de la mediana del cerebro, en parénquima y a "
                       f"{a.margen_mm:g} mm de la lesión; unión de corridas; grupos de {a.min_ml:g} mL o más",
           "volumen_ml": {CAUSAS[i]: round(float((total == i).sum()) * vv, 1) for i in CAUSAS},
           "cerebro_ml": round(float(cerebro.sum()) * vv, 1), "corridas": corridas, "regiones": {}}
    res["fraccion_cerebro"] = round(float((total > 0).sum()) / max(int(cerebro.sum()), 1), 3)
    zonas = {}
    if a.rois:
        r = np.asanyarray(nib.load(a.rois).dataobj)
        zonas.update({"Frontal izquierda": r == 1, "Frontal derecha": r == 2,
                      "Temporoparietal izquierda": r == 3, "Temporoparietal derecha": r == 4})
    if les is not None and les.any():
        dist = distance_transform_edt(~les, sampling=ai.header.get_zooms()[:3])
        zonas["A 10 mm de la lesión"] = (dist > 0) & (dist <= 10) & cerebro
    for n, z in zonas.items():
        if z.sum():
            res["regiones"][n] = {"ciega_pct": round(100 * float((total[z] > 0).mean()), 1),
                                  "por_causa": {CAUSAS[i]: round(100 * float((total[z] == i).mean()), 1) for i in CAUSAS
                                                if (total[z] == i).any()}}
    json.dump(res, open(os.path.join(a.salida, "zonas_ciegas.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

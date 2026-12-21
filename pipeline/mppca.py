#!/usr/bin/env python3
"""Reducción de ruido térmico con MP-PCA (Veraart 2016) sobre el BOLD crudo, antes de la corrección de movimiento.

Ades-Aron et al. (NeuroImage 2021) la aplicaron a fMRI de lenguaje en pacientes con tumor: sube el tSNR y la
extensión de la activación sin cambiar su forma. Se aplica en parches de 5×5×5 vóxeles (con 7×7×7 tarda más de 20 min por corrida); en cada parche, las
componentes cuyo valor propio cae dentro de la distribución de Marchenko–Pastur del ruido se descartan.

Es opcional ("mppca": true en caso.json) y el reporte dice cuánto cambió el tSNR.

Uso: python mppca.py --bold bold.nii.gz --salida bold_mppca.nii.gz
Salida: el BOLD sin ruido y <salida>.json con tSNR antes y después y el sigma estimado.
"""
import argparse
import json

import nibabel as nib
import numpy as np
from dipy.denoise.localpca import mppca
from scipy.ndimage import binary_fill_holes


def tsnr_mediano(d, masc):
    m, s = d[masc].mean(1), d[masc].std(1)
    return float(np.median(m / np.maximum(s, 1e-6)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bold", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--radio", type=int, default=2)
    a = ap.parse_args()
    im = nib.load(a.bold)
    d = np.asanyarray(im.dataobj).astype(np.float32)
    media = d.mean(3)
    masc = binary_fill_holes(media > 0.3 * np.percentile(media[media > 0], 98))
    limpio, sigma = mppca(d, mask=masc, patch_radius=a.radio, return_sigma=True)
    malos = ~np.isfinite(limpio).all(3)
    limpio = np.where(masc[..., None] & ~malos[..., None], limpio, d).astype(np.float32)
    sigma = np.where(np.isfinite(sigma), sigma, np.nan)
    hdr = im.header.copy(); hdr.set_data_dtype(np.float32)
    nib.save(nib.Nifti1Image(limpio, im.affine, hdr), a.salida)
    info = {"metodo": f"MP-PCA (DIPY), parche de {2 * a.radio + 1} vóxeles", "tsnr_antes": round(tsnr_mediano(d, masc), 1),
            "tsnr_despues": round(tsnr_mediano(limpio, masc), 1), "sigma_mediana": round(float(np.nanmedian(sigma[masc])), 2),
            "vox_sin_cambio": int((malos & masc).sum())}
    info["cambio_pct"] = round(100 * (info["tsnr_despues"] / info["tsnr_antes"] - 1), 1)
    json.dump(info, open(a.salida.replace(".nii.gz", ".json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()

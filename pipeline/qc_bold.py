#!/usr/bin/env python3
"""Control de calidad del BOLD crudo, antes de procesar: ¿esta serie tiene fluctuaciones fisiológicas?

Un mapa de reposo se construye con las fluctuaciones lentas que comparten voxeles vecinos y regiones
homólogas. Si la serie es casi ruido blanco (sin autocorrelación temporal ni coherencia espacial), un
mapa de semilla dibuja ruido con forma de cerebro. Esto lo detecta en segundos sobre el NIfTI crudo.

Métricas, todas sobre voxeles de cerebro (70 % más brillante de la media), tras quitar tendencia lineal
y los primeros volúmenes:
  - tsnr: media/desviación por voxel (mediana).
  - autocorr_lag1: autocorrelación a 1 TR (mediana). BOLD real a TR 2-2.5 s suele dar 0.2-0.6.
  - corr_vecinos: correlación temporal entre voxeles contiguos en el plano (mediana).
  - frac_baja: fracción de potencia de la señal media del cerebro entre 0.01 y 0.1 Hz.
Veredicto para REPOSO: apto si autocorr_lag1 >= 0.10 y corr_vecinos >= 0.10. No juzga una tarea: el GLM
de bloques funciona aun con ruido blanco, y ahí manda la potencia del diseño (copiloto).

Uso: python qc_bold.py bold.nii.gz [--quitar 4] [--json salida.json]
"""
import argparse
import json

import nibabel as nib
import numpy as np

UMBRAL_LAG1 = 0.10
UMBRAL_VECINOS = 0.10


def metricas(ruta, quitar=4):
    img = nib.load(ruta)
    d = np.asanyarray(img.dataobj).astype(np.float32)[..., quitar:]
    zooms = img.header.get_zooms()
    tr = float(zooms[3]) if len(zooms) > 3 and zooms[3] > 0.3 else None
    media = d.mean(-1)
    masc = media > np.percentile(media, 70)
    t = np.arange(d.shape[-1], dtype=np.float32)
    X = np.c_[np.ones_like(t), t - t.mean()]
    P = np.linalg.pinv(X)

    def detrend(y):  # y: (n, T)
        return y - (y @ P.T) @ X.T

    y = detrend(d[masc])
    sd = y.std(1) + 1e-6
    tsnr = float(np.median(d[masc].mean(1) / sd))
    lag1 = float(np.median((y[:, 1:] * y[:, :-1]).sum(1) / (y * y).sum(1)))
    # Vecino en x dentro del cerebro.
    m2 = masc[:-1] & masc[1:]
    a = detrend(d[:-1][m2])
    b = detrend(d[1:][m2])
    a /= a.std(1, keepdims=True) + 1e-6
    b /= b.std(1, keepdims=True) + 1e-6
    vec = float(np.median((a * b).mean(1)))
    g = y.mean(0)
    frac = None
    if tr:
        f = np.fft.rfftfreq(len(g), tr)
        p = np.abs(np.fft.rfft(g - g.mean())) ** 2
        frac = float(p[(f >= .01) & (f <= .1)].sum() / p[f >= .01].sum())
    apto = lag1 >= UMBRAL_LAG1 and vec >= UMBRAL_VECINOS
    motivos = []
    if lag1 < UMBRAL_LAG1:
        motivos.append(f"autocorrelación a 1 TR {lag1:.2f} (< {UMBRAL_LAG1}): la serie se comporta como ruido blanco")
    if vec < UMBRAL_VECINOS:
        motivos.append(f"correlación entre vecinos {vec:.2f} (< {UMBRAL_VECINOS}): no hay fluctuaciones compartidas")
    return {
        "archivo": ruta.split("/")[-1], "forma": list(d.shape), "tr": tr, "volumenes_quitados": quitar,
        "tsnr": round(tsnr, 1), "autocorr_lag1": round(lag1, 3), "corr_vecinos": round(vec, 3),
        "frac_baja": None if frac is None else round(frac, 3),
        "apto_reposo": bool(apto), "motivos": motivos,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bold")
    ap.add_argument("--quitar", type=int, default=4)
    ap.add_argument("--json")
    a = ap.parse_args()
    r = metricas(a.bold, a.quitar)
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1, ensure_ascii=False)
    print(json.dumps(r, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()

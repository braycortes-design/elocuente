#!/usr/bin/env python3
"""Control de estabilidad del equipo con el fantoma de gel (fBIRN; Friedman y Glover, JMRI 2006).

La ACR pide estabilidad temporal adecuada del equipo y la OHBM, control de calidad en cada paso; ninguna dice cómo.
El protocolo fBIRN es el estándar de facto: EPI de unos 200 volúmenes sobre un fantoma esférico de gel, con los
mismos parámetros del BOLD clínico, cada semana o después de cada servicio del equipo.

Métricas sobre una ROI central de 21×21 vóxeles en el corte medio (se descartan los 2 primeros volúmenes):
  señal          media de la ROI
  SFNR           señal / ruido temporal (desviación tras quitar un polinomio de 2.º orden), media en la ROI
  SNR            señal / ruido estático (suma de volúmenes impares − pares), Friedman 2006
  fluctuación    % de desviación de la serie media de la ROI tras quitar la tendencia
  deriva         % de cambio del ajuste cuadrático de la serie media, de principio a fin
  RDC            radio de decorrelación de Weisskoff: hasta qué tamaño de ROI el ruido baja como blanco
  fantasma       % de señal en la banda desplazada N/2 en la dirección de codificación de fase

Cada medición se añade al historial del equipo (JSON por línea) para el tablero (tablero_fantoma.py).

Uso: python fbirn_qa.py --serie fantoma.nii.gz --equipo "Ingenia 3T" --historial ~/casos/fantoma/historial.jsonl
         [--fecha 2026-12-16] [--fase y]
"""
import argparse
import datetime
import json
import os

import nibabel as nib
import numpy as np


def detrend2(y, eje=-1):
    t = np.linspace(-1, 1, y.shape[eje])
    X = np.vstack([np.ones_like(t), t, t ** 2]).T
    Y = np.moveaxis(y, eje, -1)
    b = np.linalg.lstsq(X, Y.reshape(-1, len(t)).T, rcond=None)[0]
    ajuste = (X @ b).T.reshape(Y.shape)
    return np.moveaxis(Y - ajuste, -1, eje), np.moveaxis(ajuste, -1, eje)


def medir(d, fase=1, roi=21):
    d = d[..., 2:].astype(np.float64)
    nx, ny, nz, nt = d.shape
    z = nz // 2
    sl = d[:, :, z, :]
    media = sl.mean(-1)
    # Centro del fantoma: centroide de la señal, no el centro de la matriz.
    obj = media > 0.5 * media.max()
    cx, cy = [int(round(c)) for c in np.argwhere(obj).mean(0)]
    h = roi // 2
    R = (slice(cx - h, cx + h + 1), slice(cy - h, cy + h + 1))
    res, _ = detrend2(sl)
    ruido_t = res.std(-1)
    sfnr_img = media / np.maximum(ruido_t, 1e-9)
    senal = float(media[R].mean())
    impar, par = sl[..., 1::2].sum(-1), sl[..., 0::2].sum(-1)
    if nt % 2:
        par = sl[..., 0:nt - 1:2].sum(-1)
    dif = impar - par
    snr = senal / np.sqrt(dif[R].var() / (nt - 2 - (nt % 2)))
    serie = sl[R].reshape(-1, sl.shape[-1]).mean(0)
    r, ajuste = detrend2(serie)
    fluct = 100 * float(r.std()) / float(serie.mean())
    deriva = 100 * float(ajuste.max() - ajuste.min()) / float(serie.mean())
    # Weisskoff: coeficiente de variación de la serie media en ROIs de 1..roi vóxeles de lado.
    cv = []
    for n in range(1, roi + 1):
        a, b = n // 2, n - n // 2
        s = sl[cx - a:cx + b, cy - a:cy + b].reshape(-1, sl.shape[-1]).mean(0)
        rr, _ = detrend2(s)
        cv.append(100 * float(rr.std()) / float(s.mean()))
    rdc = cv[0] / cv[-1]
    # Fantasma de N/2: la imagen del objeto desplazada medio FOV en la dirección de fase, fuera del objeto.
    eje = 1 if fase else 0
    fant = np.roll(obj, sl.shape[eje] // 2, axis=eje) & ~obj
    fondo = ~(obj | fant)
    fantasma = 100 * float(media[fant].mean() - media[fondo].mean()) / senal if fant.any() else None
    return {"senal": round(senal, 1), "sfnr": round(float(sfnr_img[R].mean()), 1), "snr": round(float(snr), 1),
            "fluctuacion_pct": round(fluct, 3), "deriva_pct": round(deriva, 3), "rdc": round(float(rdc), 2),
            "fantasma_pct": round(fantasma, 2) if fantasma is not None else None, "volumenes": nt,
            "weisskoff_cv": [round(x, 4) for x in cv]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serie", required=True); ap.add_argument("--equipo", required=True)
    ap.add_argument("--historial", default=os.path.expanduser("~/casos/fantoma/historial.jsonl"))
    ap.add_argument("--fecha"); ap.add_argument("--fase", default="y", choices=["x", "y"])
    ap.add_argument("--nota", default="")
    a = ap.parse_args()
    im = nib.load(a.serie)
    met = medir(np.asanyarray(im.dataobj), fase=a.fase == "y")
    js = a.serie.replace(".nii.gz", ".json").replace(".nii", ".json")
    meta = json.load(open(js)) if os.path.exists(js) else {}
    fecha = a.fecha or (meta.get("AcquisitionDateTime") or meta.get("AcquisitionDate") or "")[:10] \
        or datetime.date.today().isoformat()
    reg = {"fecha": fecha, "equipo": a.equipo, "tr_s": meta.get("RepetitionTime"),
           "voxel_mm": [round(float(x), 2) for x in im.header.get_zooms()[:3]], "nota": a.nota, **met}
    os.makedirs(os.path.dirname(os.path.abspath(a.historial)), exist_ok=True)
    with open(a.historial, "a") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in reg.items() if k != "weisskoff_cv"}, ensure_ascii=False))


if __name__ == "__main__":
    main()

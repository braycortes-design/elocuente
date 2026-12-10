#!/usr/bin/env python3
"""Paso 1 de la suite: mapas motor y de lenguaje a partir del reposo ya procesado por afni_proc.

Entrada: carpeta *.results de afni_proc (errts en MNI 2009c, 3.5 mm, pasabanda 0.01-0.1 Hz).
Salida (en --salida): mapas z en MNI (NIfTI), lateralidad en JSON.

Lateralidad, dos medidas independientes del lado de la semilla:
  1. Red del lenguaje con semillas simétricas (IFG y STG posterior, izquierda y derecha, mismo peso):
     LI por bootstrap (Wilke y Lidzba 2007) en ROIs frontal y temporoparietal, excluyendo 10 mm
     alrededor de cada semilla para que no cuente la autocorrelación local.
  2. Acoplamiento Broca-Wernicke dentro de cada hemisferio, con IC 95 % por bootstrap de bloques
     temporales (bloques de ~30 s para respetar la autocorrelación).
El reposo NO sustituye la tarea: esto demuestra el flujo con datos reales del Ingenia 3T.
"""
import argparse
import json
import os

import nibabel as nib
import numpy as np

SEMILLAS = {  # MNI (RAS, mm). Mano: perilla motora; lenguaje: pars opercularis/triangularis y STG posterior.
    "M1_mano_izq": (-38, -22, 56), "M1_mano_der": (38, -22, 56),
    "IFG_izq": (-48, 16, 14), "IFG_der": (48, 16, 14),
    "STGp_izq": (-56, -48, 16), "STGp_der": (56, -48, 16),
}
RADIO = 6.0
# Etiquetas del atlas macro de Eickhoff (MNI_caez_ml_18), izquierda / derecha.
ROI_FRONTAL = {"izq": [11, 13], "der": [12, 14]}            # IFG opercular + triangular
ROI_TEMPORAL = {"izq": [81, 63, 65], "der": [82, 64, 66]}   # STG + supramarginal + angular


def leer(ruta):
    img = nib.load(ruta)
    return img, np.asanyarray(img.dataobj).astype(np.float32).squeeze()


def esfera(shape, afin, centro, radio):
    ijk = np.indices(shape).reshape(3, -1).T
    xyz = nib.affines.apply_affine(afin, ijk)
    d = np.linalg.norm(xyz - np.asarray(centro, float), axis=1)
    return (d <= radio).reshape(shape)


def corr_mapa(ts, mascara, semilla):
    """r de Pearson voxel a voxel con la serie media de la semilla."""
    s = ts[semilla].mean(0)
    s = (s - s.mean()) / (s.std() + 1e-9)
    x = ts[mascara]
    x = (x - x.mean(1, keepdims=True)) / (x.std(1, keepdims=True) + 1e-9)
    r = np.zeros(mascara.shape, np.float32)
    r[mascara] = (x @ s) / len(s)
    return r


def li_bootstrap(mapa, roi_izq, roi_der, n_umbral=20, n_boot=1000, frac=0.25, rng=None):
    """LI ponderado por umbral (Wilke y Lidzba 2007). Positivo = izquierdo."""
    rng = rng or np.random.default_rng(0)
    vi, vd = mapa[roi_izq], mapa[roi_der]
    vi, vd = vi[vi > 0], vd[vd > 0]
    if len(vi) < 10 or len(vd) < 10:
        return {"li": None, "motivo": "pocos voxeles positivos"}
    tope = np.percentile(np.r_[vi, vd], 95)
    umbrales = np.linspace(0, tope, n_umbral, endpoint=False)
    ni, nd = max(5, int(frac * len(vi))), max(5, int(frac * len(vd)))
    por_umbral, pesos = [], []
    for u in umbrales:
        si, sd = vi[vi > u], vd[vd > u]
        if len(si) < 5 or len(sd) < 5:
            break
        bi = rng.choice(si, (n_boot, min(ni, len(si))), replace=True).sum(1)
        bd = rng.choice(sd, (n_boot, min(nd, len(sd))), replace=True).sum(1)
        lis = np.sort(((bi[:, None] - bd[None, :]) / (bi[:, None] + bd[None, :])).ravel())
        k = int(.25 * len(lis))
        por_umbral.append(float(lis[k:-k].mean()))  # media recortada central
        pesos.append(u)
    pesos = np.asarray(pesos) + 1e-6
    li = float(np.average(por_umbral, weights=pesos))
    return {"li": round(li, 3), "por_umbral": [round(v, 3) for v in por_umbral],
            "umbrales": [round(float(u), 3) for u in umbrales[:len(por_umbral)]]}


def acople_bootstrap(ts, a, b, tr, n_boot=2000, rng=None):
    """z de Fisher entre dos ROIs con IC por bootstrap de bloques móviles."""
    rng = rng or np.random.default_rng(1)
    sa, sb = ts[a].mean(0), ts[b].mean(0)
    n = len(sa)
    largo = max(3, int(round(30 / tr)))
    r0 = np.corrcoef(sa, sb)[0, 1]
    zs = []
    for _ in range(n_boot):
        inicios = rng.integers(0, n - largo, int(np.ceil(n / largo)))
        idx = np.concatenate([np.arange(i, i + largo) for i in inicios])[:n]
        zs.append(np.arctanh(np.corrcoef(sa[idx], sb[idx])[0, 1]))
    return float(np.arctanh(r0)), np.asarray(zs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--sujeto", required=True)
    ap.add_argument("--atlas", default=os.path.expanduser("~/abin/MNI_caez_ml_18+tlrc.HEAD"))
    ap.add_argument("--salida", required=True)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)

    img, ts = leer(os.path.join(a.results, f"errts.{a.sujeto}.tproject+tlrc.HEAD"))
    _, masc = leer(os.path.join(a.results, f"full_mask.{a.sujeto}+tlrc.HEAD"))
    masc = masc > 0
    tr = float(img.header.get_zooms()[3]) if len(img.header.get_zooms()) > 3 else 2.11
    tr = tr if tr > 0.5 else 2.11
    afin = img.affine
    # Grados de libertad que quedan tras el pasabanda (de out.ss_review): z ~ atanh(r)*sqrt(gl-3).
    gl = 78
    for linea in open(os.path.join(a.results, f"out.ss_review.{a.sujeto}.txt")):
        if linea.startswith("degrees of freedom left"):
            gl = int(linea.split(":")[1])
    escala = np.sqrt(gl - 3)

    shape = masc.shape
    sem = {k: esfera(shape, afin, c, RADIO) & masc for k, c in SEMILLAS.items()}
    zmap = {}
    for k, m in sem.items():
        r = corr_mapa(ts, masc, m)
        zmap[k] = np.arctanh(np.clip(r, -.999, .999)) * escala
        nib.save(nib.Nifti1Image(zmap[k].astype(np.float32), afin), os.path.join(a.salida, f"z_{k}.nii.gz"))

    # Mapa motor: unión de ambas manos (cada mano por separado queda guardada).
    motor = np.maximum(zmap["M1_mano_izq"], zmap["M1_mano_der"])
    nib.save(nib.Nifti1Image(motor.astype(np.float32), afin), os.path.join(a.salida, "z_motor.nii.gz"))

    # Red del lenguaje simétrica: promedio de las 4 semillas, sin 10 mm alrededor de cada una.
    leng = np.mean([zmap[k] for k in ("IFG_izq", "IFG_der", "STGp_izq", "STGp_der")], 0)
    cerca = np.zeros(shape, bool)
    for k in ("IFG_izq", "IFG_der", "STGp_izq", "STGp_der"):
        cerca |= esfera(shape, afin, SEMILLAS[k], 10.0)
    leng_li = np.where(cerca, 0, leng)
    nib.save(nib.Nifti1Image(leng.astype(np.float32), afin), os.path.join(a.salida, "z_lenguaje.nii.gz"))

    # Atlas al grid del errts (vecino más cercano).
    from scipy.ndimage import map_coordinates
    aimg, atl = leer(a.atlas)
    ijk = np.indices(shape).reshape(3, -1).T
    ijk_atl = nib.affines.apply_affine(np.linalg.inv(aimg.affine) @ afin, ijk).T
    atl_r = map_coordinates(atl, ijk_atl, order=0, mode="constant").reshape(shape).astype(int)
    roi = lambda etiquetas: np.isin(atl_r, etiquetas) & masc  # noqa: E731

    res = {"sujeto": "anonimizado", "tr": tr, "gl": gl, "radio_semilla_mm": RADIO, "semillas_mni": SEMILLAS}
    res["li_mapa"] = {
        "frontal": li_bootstrap(leng_li, roi(ROI_FRONTAL["izq"]), roi(ROI_FRONTAL["der"])),
        "temporoparietal": li_bootstrap(leng_li, roi(ROI_TEMPORAL["izq"]), roi(ROI_TEMPORAL["der"])),
    }
    zi, bi = acople_bootstrap(ts, roi(ROI_FRONTAL["izq"]), roi(ROI_TEMPORAL["izq"]), tr)
    zd, bd = acople_bootstrap(ts, roi(ROI_FRONTAL["der"]), roi(ROI_TEMPORAL["der"]), tr)
    li_ac = (bi - bd) / (np.abs(bi) + np.abs(bd))
    res["acople_broca_wernicke"] = {
        "z_izq": round(zi, 3), "z_der": round(zd, 3),
        "li": round(float((zi - zd) / (abs(zi) + abs(zd))), 3),
        "ic95": [round(float(np.percentile(li_ac, 2.5)), 3), round(float(np.percentile(li_ac, 97.5)), 3)],
    }
    # Control de calidad motor: conectividad homotópica M1 izq-der (debe ser alta en reposo).
    rm = np.corrcoef(ts[sem["M1_mano_izq"]].mean(0), ts[sem["M1_mano_der"]].mean(0))[0, 1]
    res["control_motor"] = {"r_M1_homotopica": round(float(rm), 3)}
    # Extensión (voxeles) sobre z > 3.1 dentro de precentral, para el reporte.
    pre = {"izq": roi([1]), "der": roi([2])}
    res["control_motor"]["vox_z31_precentral"] = {h: int((motor[p] > 3.1).sum()) for h, p in pre.items()}
    json.dump(res, open(os.path.join(a.salida, "lateralidad.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in res.items() if k != "semillas_mni"}, indent=1, ensure_ascii=False)[:2500])


if __name__ == "__main__":
    main()

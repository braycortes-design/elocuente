#!/usr/bin/env python3
"""Paso 6 de la suite (bisturí virtual). Proximidad entre máscaras en el T1.

Para cada estructura del caso (cada mapa fMRI sobre su umbral, con su recorte perilesional, y cada
haz reconstruido) calcula:
  - con lesión: la distancia mínima entre centros de vóxeles en mm, el volumen de solapamiento y el
    par de puntos más cercanos. Las categorías históricas de «riesgo» sólo ordenan las distancias.
    No estiman la probabilidad de déficit ni establecen un margen quirúrgico seguro.
  - siempre: una nube de puntos de la superficie de cada estructura, con la que el visor mide en vivo la
    distancia desde la punta del «bisturí» (la cruz del visor) a cada estructura.

La lesión llega como máscara (NIfTI de ITK-SNAP, 3D Slicer, etc.) en el espacio del escáner del T1; se lleva
a la rejilla del T1 de AFNI por coordenadas de mundo. Con --simular se fabrica una esfera de 9 mm junto a la mano
y al CST, sólo para la demostración con un voluntario sano, y queda marcada como simulada.

Uso: python p6_bisturi.py --anat anat.nii.gz --parenquima par.nii.gz --entradas para_reporte.json
         --salida DIR [--tractos DIR] [--lesion mascara.nii.gz | --simular] [--umbral 3.35]
"""
import argparse
import base64
import json
import os

import nibabel as nib
import numpy as np
from scipy.ndimage import binary_erosion, distance_transform_edt, label, map_coordinates

from p5_reporte import TRACTOS, COLOR, PARADIGMAS, a_rejilla

RIESGO = (5.0, 10.0)        # Categorías del visor por proximidad en mm (<5, [5,10), ≥10)
REJILLA_PUNTOS = 2.0        # mm, sólo para la visualización interactiva


def riesgo(d):
    return "alto" if d < RIESGO[0] else ("intermedio" if d < RIESGO[1] else "bajo")


def mundo(ref, ijk):
    return [round(float(c), 1) for c in nib.affines.apply_affine(ref.affine, ijk)]


def superficie_mm(mascara, ref):
    """Superficie de la máscara submuestreada a REJILLA_PUNTOS: base64 de int16 little-endian con x, y, z en
    décimas de mm (compacto para el visor, que la decodifica a Float32Array)."""
    sup = mascara & ~binary_erosion(mascara)
    xyz = nib.affines.apply_affine(ref.affine, np.argwhere(sup))
    if not len(xyz):
        return ""
    celda = np.round(xyz / REJILLA_PUNTOS).astype(int)
    _, idx = np.unique(celda, axis=0, return_index=True)
    return base64.b64encode(np.round(xyz[np.sort(idx)] * 10).astype("<i2").tobytes()).decode()


def cargar_mascara(ruta, ref):
    li = nib.load(ruta)
    d = np.asanyarray(li.dataobj).astype(np.float32).squeeze()
    if d.ndim == 4:
        d = d[..., 0]
    if d.shape == ref.shape[:3] and np.allclose(li.affine, ref.affine, atol=1e-4, rtol=0):
        return d > 0.5
    ijk = np.indices(ref.shape[:3]).reshape(3, -1).T
    v = map_coordinates(d, nib.affines.apply_affine(np.linalg.inv(li.affine) @ ref.affine, ijk).T, order=0, mode="constant")
    return v.reshape(ref.shape[:3]) > 0.5


def simular_lesion(estructuras, par, ref, zooms):
    """Lesión de demostración: esfera de 9 mm de radio en un hemisferio, con el borde a 4–10 mm de la mano y a
    0.5–5 mm del CST de ese lado; entre esas posiciones, la que queda más lejos de todo lo demás."""
    r = 9.0
    mano = next((e for t in ("corteza", "red") for e in estructuras if e["tipo"] == t and e["dominio"] == "motor"), None) \
        or next(e for e in estructuras if e["tipo"] in ("corteza", "red"))   # sin tarea motora, la red motora de reposo
    l, _ = label(mano["mascara"])
    nucleo = l == np.argmax(np.bincount(l.ravel())[1:]) + 1      # el clúster principal de la mano
    izq = np.median(nib.affines.apply_affine(ref.affine, np.argwhere(nucleo))[:, 0]) < 0
    cst = next((e for e in estructuras if e["id"] == ("CST_izq" if izq else "CST_der")), None)
    borde = {e["id"]: distance_transform_edt(~e["mascara"], sampling=zooms) - r for e in estructuras}
    d_mano = distance_transform_edt(~nucleo, sampling=zooms) - r
    x = nib.affines.apply_affine(ref.affine, np.indices(ref.shape[:3]).reshape(3, -1).T)[:, 0].reshape(ref.shape[:3])
    ok = par & ((x < 0) == izq) & (np.abs(x) > r + 8) & (distance_transform_edt(par, sampling=zooms) > r * 0.6)
    cerca = (d_mano > 4) & (d_mano < 10)
    if cst is not None:
        cerca &= (borde[cst["id"]] > 0.5) & (borde[cst["id"]] < 5)
    resto = [b for k, b in borde.items() if k not in (mano["id"], cst and cst["id"])]
    holgura = np.minimum.reduce(resto) if resto else np.zeros(ref.shape[:3])
    cand = ok & cerca if (ok & cerca).any() else ok
    if not cand.any():
        raise SystemExit("no hay dónde poner la lesión simulada")
    c = np.argwhere(cand)[np.argmax(np.where(cand, holgura, -np.inf)[cand])]
    centro = nib.affines.apply_affine(ref.affine, c)
    xyz = nib.affines.apply_affine(ref.affine, np.indices(ref.shape[:3]).reshape(3, -1).T).reshape(*ref.shape[:3], 3)
    return (np.linalg.norm(xyz - centro, axis=-1) <= r) & par


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anat", required=True); ap.add_argument("--parenquima", required=True)
    ap.add_argument("--entradas", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--tractos"); ap.add_argument("--umbral", type=float, default=3.35)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--lesion"); g.add_argument("--simular", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    ref = nib.load(a.anat)
    zooms = ref.header.get_zooms()[:3]
    vol_ml = float(np.prod(zooms)) / 1000
    with open(a.entradas) as f:
        ent = json.load(f)

    estructuras = []
    from collections import Counter
    por_dominio = Counter(mp["dominio"] for mp in ent["mapas"] if mp.get("fuente") != "reposo")
    orden = Counter()
    for mp in ent["mapas"]:
        reposo = mp.get("fuente") == "reposo"
        var = "--reposo" if reposo else COLOR.get(mp["dominio"], COLOR["motor"])[1]
        if not reposo and por_dominio[mp["dominio"]] > 1:   # mismo color por paradigma que en p5_reporte
            k = orden[mp["dominio"]]; orden[mp["dominio"]] += 1
            if k < len(PARADIGMAS):
                var = PARADIGMAS[k][1]
        pi = nib.load(mp["par"])
        t = a_rejilla(np.asanyarray(pi.dataobj).astype(np.float32), pi.affine, ref)
        # «par» ya está recortado por enmascarar.py. Aplicar FAST otra vez excluiría la
        # señal conservada en el tumor y su vecindad, sesgando las distancias al alza.
        m = np.isfinite(t) & (t > float(mp.get("umbral", a.umbral)))
        if m.any():
            estructuras.append({"id": f"fmri_{mp['lab']}", "nombre": mp["nombre"], "tipo": "red" if reposo else "corteza",
                                "dominio": mp["dominio"], "fuente": mp.get("fuente", "tarea"),
                                "var": var, "mascara": m})
    if a.tractos:
        met = json.load(open(os.path.join(a.tractos, "metricas.json")))["tractos"]
        for clave, (nombre, var, _) in TRACTOS.items():
            if met.get(clave, {}).get("fibras"):
                di = nib.load(os.path.join(a.tractos, f"densidad_{clave}.nii.gz"))
                estructuras.append({"id": clave, "nombre": nombre, "tipo": "haz", "dominio": "tracto", "var": var,
                                    "mascara": a_rejilla(np.asanyarray(di.dataobj).astype(np.float32), di.affine, ref) > 0})
    lesion, info = None, None
    if a.lesion or a.simular:
        if a.simular:
            if not any(e["tipo"] in ("corteza", "red") for e in estructuras):
                raise SystemExit("la simulación requiere un mapa de tarea o reposo sobre el umbral")
            par = cargar_mascara(a.parenquima, ref)
            lesion = simular_lesion(estructuras, par, ref, zooms)
        else:
            lesion = cargar_mascara(a.lesion, ref)
        if not lesion.any():
            raise SystemExit("la máscara de lesión quedó vacía en la rejilla del T1 (¿otro espacio?)")
        l, n = label(lesion)
        nib.save(nib.Nifti1Image(lesion.astype(np.uint8), ref.affine), os.path.join(a.salida, "lesion.nii.gz"))
        info = {"archivo": "lesion.nii.gz", "simulada": bool(a.simular), "vol_ml": round(float(lesion.sum()) * vol_ml, 4),
                "componentes": int(n), "centro_mm": mundo(ref, np.argwhere(lesion).mean(0)),
                "puntos": superficie_mm(lesion, ref)}
        if estructuras:
            dist, idx = distance_transform_edt(~lesion, sampling=zooms, return_indices=True)

    salida = []
    for e in estructuras:
        m = e.pop("mascara")
        e["vol_ml"] = round(float(m.sum()) * vol_ml, 4)
        e["puntos"] = superficie_mm(m, ref)
        if lesion is not None:
            dentro = m & lesion
            if dentro.any():
                p = np.argwhere(dentro)
                cerca = p[np.argmin(np.linalg.norm(p - p.mean(0), axis=1))]
                e.update(dist_mm=0.0, contacto_ml=round(float(dentro.sum()) * vol_ml, 3),
                         cerca_mm=mundo(ref, cerca), lesion_mm=mundo(ref, cerca))
            else:
                dm = np.where(m, dist, np.inf)
                cerca = np.unravel_index(np.argmin(dm), dm.shape)
                e.update(dist_mm=round(float(dm[cerca]), 1), contacto_ml=0.0, cerca_mm=mundo(ref, cerca),
                         lesion_mm=mundo(ref, idx[:, cerca[0], cerca[1], cerca[2]]))
            e["riesgo"] = riesgo(e["dist_mm"])
        salida.append(e)
    if lesion is not None:
        salida.sort(key=lambda e: e["dist_mm"])
    R = {"lesion": info, "estructuras": salida, "riesgo_mm": list(RIESGO), "rejilla_mm": REJILLA_PUNTOS,
         "metodo_distancia": "Distancia mínima entre centros de vóxeles en la rejilla del T1. "
                             "Las categorías expresan proximidad geométrica sin estimar el riesgo clínico."}
    with open(os.path.join(a.salida, "bisturi.json"), "w") as f:
        json.dump(R, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({"lesion": {k: v for k, v in (info or {}).items() if k != "puntos"} or None,
                      "estructuras": [{k: e.get(k) for k in ("nombre", "dist_mm", "riesgo", "contacto_ml")} for e in salida]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()

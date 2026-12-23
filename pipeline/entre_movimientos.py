#!/usr/bin/env python3
"""Cada movimiento contra los otros de la misma corrida (mano contra pie y labios, por ejemplo). Capa aparte: el mapa
oficial sigue siendo el movimiento contra el reposo.

  python entre_movimientos.py entrada.json SALIDA

AFNI ya ajustó el modelo y borró los datos intermedios, así que el contraste se calcula con lo que dejó 3dREMLfit:
coeficientes, matriz X y, por vóxel, los parámetros a y b del ruido ARMA(1,1) y su desviación. Para un contraste c:

    t = c'β / (σ · √(c' (X' R⁻¹ X)⁻¹ c))      con R(a, b), la misma correlación temporal que usa 3dREMLfit

Con esa fórmula se rehace también la t de cada movimiento contra el reposo. Si no sale la misma que guardó AFNI, la capa no
se publica.

Sólo se marca donde el propio movimiento activa más que el reposo (t ≥ 2, el piso de la capa subumbral del reporte): si no,
una zona que el pie desactiva saldría como si fuera de la mano.

entrada.json: {"corridas": [{"serie": …, "afni": carpeta, "mapas": [{"lab", "nombre", "condicion"}]}]}
SALIDA: t_<lab>.nii.gz y entre_movimientos.json, {"mapas": {lab: {archivo, contra}}, "omitidas": [{serie, motivo}]}
"""
import glob
import json
import os
import re
import sys

import nibabel as nib
import numpy as np
from scipy.linalg import cho_factor, cho_solve

PISO = 2.0
TOLERANCIA = 0.02   # diferencia máxima admitida, en unidades de t, al rehacer los mapas de AFNI (percentil 99.9)


def aplica(conds, dominio):
    """Sólo con dos movimientos o más en la misma corrida y sin bloques de control: con control ya hay contra qué comparar."""
    tareas = [c for c in conds if not c["tipo"].lower().startswith("control")]
    return dominio == "motor" and len(tareas) >= 2 and len(tareas) == len(conds)


def matriz(afni):
    """X, los volúmenes que entraron (sin los censurados) y la columna de cada regresor."""
    ruta = os.path.join(afni, "X.xmat.1D")
    with open(ruta) as f:
        cab = "".join(l for l in f if l.startswith("#"))
    X = np.loadtxt(ruta)
    campo = lambda k: re.search(k + r'\s*=\s*"([^"]*)"', cab)
    columnas = [x.strip() for x in campo("ColumnLabels").group(1).split(";")]
    buenos = []
    g = campo("GoodList")
    for tramo in g.group(1).split(",") if g else []:
        a, _, b = tramo.strip().partition("..")
        buenos += range(int(a), int(b or a) + 1)
    buenos = np.array(buenos) if buenos else np.arange(len(X))
    if len(buenos) != len(X):   # la matriz trae todos los volúmenes: se quitan los censurados
        X = X[buenos]
    return X, buenos, columnas


def factores(a, b, lam, X, tau, contrastes, corte=1e-4):
    """√(c'(X'R⁻¹X)⁻¹c) de cada contraste. R: 1 en la diagonal y λ·a^(k−1) a k volúmenes de distancia."""
    with np.errstate(divide="ignore", invalid="ignore"):
        fila = np.where(tau == 0, 1.0, lam * np.power(a, np.maximum(tau - 1, 0)))
    fila = np.where(np.abs(fila) < corte, 0, fila)   # 3dREMLfit descarta las correlaciones despreciables
    G = X.T @ cho_solve(cho_factor(fila, lower=True), X)
    return np.sqrt(np.einsum("ki,ki->k", contrastes, np.linalg.solve(G, contrastes.T).T))


def contrastar(afni, conds):
    """Devuelve {cond: (t contra los otros, t contra el reposo)}, la afín y cuánto difiere de AFNI la segunda."""
    est = nib.load(glob.glob(os.path.join(afni, "stats.*_REML+orig.HEAD"))[0]); var = nib.load(glob.glob(os.path.join(afni, "stats.*_REMLvar+orig.HEAD"))[0])
    et = lambda i: [x for x in i.header.get_volume_labels()]
    le, lv = et(est), et(var)
    E, V = (np.asanyarray(i.dataobj).astype(np.float64).squeeze() for i in (est, var))
    a, b, lam, sd = (V[..., lv.index(k)] for k in ("a", "b", "lam", "StDev"))
    X, buenos, columnas = matriz(afni)
    tau = np.abs(buenos[:, None] - buenos[None])
    n = len(conds)
    C = np.zeros((2 * n, X.shape[1]))
    for k, c in enumerate(conds):
        C[k, columnas.index(f"{c}#0")] = 1
        for o in conds:
            C[n + k, columnas.index(f"{o}#0")] = 1 if o == c else -1 / (n - 1)
    B = np.stack([E[..., le.index(f"{c}#0_Coef")] for c in conds], -1)
    dentro = sd > 0
    pares, cual = np.unique(np.round(np.stack([a[dentro], b[dentro], lam[dentro]], 1), 5), axis=0, return_inverse=True)
    F = np.array([factores(*p, X, tau, C) for p in pares])[cual.ravel()]
    T = np.zeros((*sd.shape, 2 * n), np.float32)
    peso = np.array([[C[k, columnas.index(f"{o}#0")] for o in conds] for k in range(2 * n)])
    T[dentro] = (B[dentro] @ peso.T) / (sd[dentro][:, None] * F)
    guardada = np.stack([E[..., le.index(f"{c}#0_Tstat")] for c in conds], -1)
    dif = np.abs(T[dentro][:, :n] - guardada[dentro])
    return {c: (T[..., n + k], T[..., k]) for k, c in enumerate(conds)}, est.affine, {"p999": round(float(np.percentile(dif, 99.9)), 4), "max": round(float(dif.max()), 4),
                                                                      "pares_ab": len(pares), "voxeles": int(dentro.sum())}


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        ent = json.load(f)
    salida = sys.argv[2]; os.makedirs(salida, exist_ok=True)
    out = {"piso": PISO, "mapas": {}, "omitidas": []}
    for c in ent["corridas"]:
        try:
            T, afin, dif = contrastar(c["afni"], [m["condicion"] for m in c["mapas"]])
        except Exception as e:  # noqa: BLE001  es una capa extra: el reporte sale sin ella y lo dice
            print(f"{c['serie']}: {e!r}")
            out["omitidas"].append({"serie": c["serie"], "motivo": "no se pudo calcular con lo que guardó AFNI"}); continue
        print(f"{c['serie']}: {dif}")
        if not dif["p999"] <= TOLERANCIA:
            out["omitidas"].append({"serie": c["serie"], "motivo": "al rehacer los mapas de AFNI no salieron iguales"}); continue
        for m in c["mapas"]:
            otros, propio = T[m["condicion"]]
            archivo = f"t_{m['lab']}.nii.gz"
            nib.save(nib.Nifti1Image(np.where(propio >= PISO, otros, 0).astype(np.float32), afin), os.path.join(salida, archivo))
            out["mapas"][m["lab"]] = {"archivo": archivo, "contra": [x["nombre"] for x in c["mapas"] if x is not m]}
    with open(os.path.join(salida, "entre_movimientos.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()

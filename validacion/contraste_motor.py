#!/usr/bin/env python3
"""En una corrida con mano, pie y labios, ¿se repite mejor cada movimiento contra el reposo o contra los otros dos?

  python contraste_motor.py CASOS COMPARACIONES SALIDA.json

CASOS: carpeta con sub-XX_ses-{test,retest} ya procesados por la suite. Los dos mapas salen del mismo modelo: el oficial y la
capa «contra los otros movimientos» del reporte (pipeline/entre_movimientos.py), con su misma regla de no marcar donde el
propio movimiento no activa.
COMPARACIONES: salida de «repetibilidad.py grupo», de donde se toman el registro y el atlas de cada persona.
"""
import glob
import os
import sys

import nibabel as nib
import numpy as np

import repetibilidad as R

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import entre_movimientos as EM  # noqa: E402

CONTRASTES = ("contra el reposo", "contra los otros")


def persona(sub, casos, comparaciones):
    S = lambda f: os.path.join(comparaciones, sub, f)
    H, _ = R.alinear(None, None, S); malla = R.hacer_malla(S("cerebro_a.nii.gz"))
    atlas = np.rint(R.tomar(S("ho_a.nii.gz"), H, malla, 0)).astype(int)
    T, umbral, tareas = {}, {}, {}
    for ses, M in (("test", H), ("retest", np.linalg.inv(H))):
        mapas = R.leer(f"{casos}/{sub}_ses-{ses}/para_reporte.json")["mapas"]
        conds = [m["subbrick"].split("#")[0] for m in mapas]
        X, afin, dif = EM.contrastar(os.path.dirname(mapas[0]["stats"]), conds)
        if dif["p999"] > EM.TOLERANCIA:
            raise SystemExit(f"{sub} {ses}: al rehacer los mapas de AFNI no salieron iguales ({dif})")
        umbral[ses] = mapas[0]["umbral"]
        for m, k in zip(mapas, conds):
            otros, reposo = X[k]
            # Donde la capa no marca se deja un valor casi cero y no cero: «medir» toma el cero como fuera del cerebro.
            capa = np.where(reposo >= EM.PISO, otros, np.where(reposo != 0, 1e-3, 0)).astype(np.float32)
            tareas[k] = R.regiones_de({"dominio": "motor", "nombre": m["nombre"], "clave": [""]})[:1]
            for c, v in zip(CONTRASTES, (reposo, capa)):
                T[ses, k, c] = R.tomar(nib.Nifti1Image(v, afin), M, malla)
    out = {}
    for k, reg in tareas.items():
        for c in CONTRASTES:
            m, *_ = R.medir(T["test", k, c], T["retest", k, c], umbral["test"], umbral["retest"], reg, atlas, malla)
            out.setdefault(k, {})[c] = {"dice": m["dice"], "dice_region": m["dice_region"], "dice_region_mismo_tamano": m["dice_region_mismo_tamano"],
                                        "pico_mm": m["region"]["pico_mm"], "centro_mm": m["region"]["centro_mm"], "volumen_region_ml": m["volumen_region_ml"]}
    return out


def main():
    casos, comparaciones, salida = sys.argv[1:4]
    subs = sorted(os.path.basename(d) for d in glob.glob(f"{comparaciones}/sub-*") if os.path.exists(f"{d}/ho_a.nii.gz"))
    todo = {s: persona(s, casos, comparaciones) for s in subs}
    R.guardar(todo, salida)
    print(f"{len(subs)} personas")
    for t in todo[subs[0]]:
        for k in ("dice", "dice_region", "dice_region_mismo_tamano", "pico_mm", "centro_mm"):
            a, b = ([todo[s][t][c][k] for s in subs] for c in CONTRASTES)
            p = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
            if p:
                print(f"{t:7s} {k:25s} reposo {np.median([x for x, _ in p]):.2f}  otros {np.median([y for _, y in p]):.2f}  "
                      f"mejor contra los otros en {sum((y < x) if k.endswith('_mm') else (y > x) for x, y in p)} de {len(p)}")


if __name__ == "__main__":
    main()

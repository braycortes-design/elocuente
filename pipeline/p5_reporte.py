#!/usr/bin/env python3
"""Paso 5 de la suite: arma los datos del reporte navegable (reporte/index.html + datos/).

Lee las salidas de los pasos anteriores (las junta suite.py en para_reporte.json), recorta lo que el
visor no necesita (T1 a 8 bit, mapas t sólo desde t = 2) y escribe datos/resumen.json, que es lo único
que la página consulta para los textos. Calcula también la distancia del pico de cada activación al haz
que le corresponde, que es la cifra que pide el neurocirujano (< 5 mm se considera riesgo alto en la
literatura de mapeo): lenguaje al arqueado del hemisferio dominante; motor al CST del lado del pico.

Uso: python p5_reporte.py --anat anat.nii.gz --entradas para_reporte.json --parenquima par.nii.gz
         --salida DIR [--lat lateralidad.json] [--tractos DIR] [--dicom DIR] [--bisturi DIR] [--umbral 3.35] [--caso texto]
"""
import argparse
import base64
import json
import os
import shutil

import nibabel as nib
import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates

TRACTOS = {  # nombre en pantalla, variable CSS, color RGBA
    "CST_izq": ("CST izquierdo", "--cst", [90, 170, 255, 255]),
    "CST_der": ("CST derecho", "--cst", [90, 170, 255, 255]),
    "AF_izq": ("Arqueado izquierdo", "--af", [224, 90, 200, 255]),
    "AF_der": ("Arqueado derecho", "--af", [224, 90, 200, 255]),
}
CARA = ("labio", "lengua", "cara", "boca", "lips", "face", "tongue")
COLOR = {"lenguaje": ("leng", "--leng"), "motor": ("mano", "--mano"), "visual": ("vis", "--vis")}
LIMITES = ("Análisis automático, pendiente de revisión por el neurorradiólogo. Sin corrección de corrientes de Foucault "
           "ni de distorsión en la difusión. El LI de una sola tarea no sustituye el Wada ni el mapeo cortical directo; "
           "la ausencia de fibras no prueba la ausencia del haz.")


def a_rejilla(vol, afin, ref):
    if vol.shape == ref.shape[:3] and np.allclose(afin, ref.affine, atol=1e-3):
        return vol
    ijk = np.indices(ref.shape[:3]).reshape(3, -1).T
    return map_coordinates(vol, nib.affines.apply_affine(np.linalg.inv(afin) @ ref.affine, ijk).T,
                           order=1, mode="constant").reshape(ref.shape[:3])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anat", required=True, help="T1 en el marco de AFNI (anat_final)")
    ap.add_argument("--entradas", required=True, help="para_reporte.json de suite.py")
    ap.add_argument("--parenquima", required=True, help="máscara GM+WM en la rejilla del T1")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--lat"); ap.add_argument("--tractos"); ap.add_argument("--dicom")
    ap.add_argument("--bisturi", help="carpeta de p6_bisturi.py (bisturi.json y lesion.nii.gz)")
    ap.add_argument("--umbral", type=float, default=3.35)
    ap.add_argument("--caso", default="")
    ap.add_argument("--limites", default=LIMITES)
    a = ap.parse_args()
    D = os.path.join(a.salida, "datos")
    shutil.rmtree(D, ignore_errors=True); os.makedirs(D)
    ent = json.load(open(a.entradas))
    umbral = a.umbral

    anat_i = nib.load(a.anat)
    A = np.asanyarray(anat_i.dataobj).astype(np.float32).squeeze()
    lo, hi = np.percentile(A[A > 0], [1, 99.5])
    nib.save(nib.Nifti1Image((np.clip((A - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8), anat_i.affine), os.path.join(D, "anat.nii.gz"))
    zooms = anat_i.header.get_zooms()[:3]
    vol_vox = float(np.prod(zooms))
    par = np.asanyarray(nib.load(a.parenquima).dataobj) > 0
    xs = nib.affines.apply_affine(anat_i.affine, np.indices(anat_i.shape[:3]).reshape(3, -1).T)[:, 0].reshape(anat_i.shape[:3])

    mapas, filas, picos, vistos = [], [], {}, set()
    hay_tarea = any(mp.get("fuente") != "reposo" for mp in ent["mapas"])
    for mp in ent["mapas"]:
        pi = nib.load(mp["par"])
        d = np.asanyarray(pi.dataobj).astype(np.float32)
        t = np.where(d >= 2.0, d, 0).astype(np.float32)
        archivo = f"t_{mp['lab']}.nii.gz"
        nib.save(nib.Nifti1Image(t, pi.affine), os.path.join(D, archivo))
        sup = t[t > umbral]
        reposo = mp.get("fuente") == "reposo"
        cmap, var = ("reposo", "--reposo") if reposo else COLOR.get(mp["dominio"], COLOR["motor"])
        # Encendido al abrir: el primer mapa de cada dominio; el reposo sólo si no hay ninguna tarea.
        clave_v = ("reposo", mp["dominio"]) if reposo else mp["dominio"]
        visible = clave_v not in vistos and (not reposo or not hay_tarea)
        vistos.add(clave_v)
        mapas.append({"nombre": mp["nombre"], "archivo": archivo, "colormap": cmap, "var": var, "visible": visible,
                      "dominio": mp["dominio"], "fuente": mp.get("fuente", "tarea"), "tope": round(float(np.percentile(sup, 99)) if sup.size else umbral + 2, 2)})
        tt = np.where(par, a_rejilla(t, pi.affine, anat_i), 0)
        i = np.unravel_index(np.argmax(tt), tt.shape)
        picos[mp["lab"]] = (i, tt > umbral, bool(xs[i] < 0))
        if mp["dominio"] != "lenguaje" and not reposo:
            filas.append({"nombre": mp["nombre"], "t": round(float(tt[i]), 2), "hemisferio": "izquierdo" if xs[i] < 0 else "derecho",
                          "vol_mm3": round(float((tt > umbral).sum()) * vol_vox), "dominio": mp["dominio"]})

    tractos, haz = [], {}
    if a.tractos:
        met = json.load(open(os.path.join(a.tractos, "metricas.json")))
        for clave, (nombre, var, rgba) in TRACTOS.items():
            m = met["tractos"].get(clave, {})
            if not m.get("fibras"):
                continue
            shutil.copy(os.path.join(a.tractos, f"{clave}.tck"), os.path.join(D, f"{clave}.tck"))
            tractos.append({"clave": clave, "nombre": nombre, "var": var, "rgba": rgba, "archivo": f"{clave}.tck", **m})
            haz[clave] = np.asanyarray(nib.load(os.path.join(a.tractos, f"densidad_{clave}.nii.gz")).dataobj) > 0

    lat = json.load(open(a.lat)) if a.lat else None
    distancias = []
    for mp in ent["mapas"]:
        i, act, izq = picos[mp["lab"]]
        if mp.get("fuente") == "reposo":
            continue   # el pico de un mapa de semilla es la propia semilla: su distancia al haz no dice nada
        if mp["dominio"] == "lenguaje":
            tr = "AF_der" if (lat or {}).get("global", {}).get("lado") == "derecho" else "AF_izq"
        elif mp["dominio"] == "motor":
            if any(k in f"{mp['lab']} {mp['nombre']}".lower() for k in CARA):
                continue   # cara y boca van por la vía corticobulbar, que no se reconstruye
            tr = "CST_izq" if izq else "CST_der"   # el CST que nace de la corteza activada
        else:
            continue
        if tr not in haz:
            continue
        d = distance_transform_edt(~haz[tr], sampling=zooms)
        distancias.append({"de": f"Pico de {mp['nombre'].lower()}", "a": TRACTOS[tr][0].lower(), "mm": round(float(d[i]), 1),
                           "contacto_ml": round(float((act & haz[tr]).sum()) * vol_vox / 1000, 1)})

    qc = []
    for r in ent["resumenes"]:
        s = r["resumen"]
        qc.append({"serie": r["serie"], "mov": f"{s['movimiento_medio_mm']:.2f} mm", "tsnr": round(s["tsnr"]),
                   "ok": s["fraccion_censurada"] < 0.2})
    notas = []
    for q in ent.get("qc_extra", []):
        qc.append({"serie": q["serie"], "mov": "–", "tsnr": round(q["tsnr"]), "ok": bool(q["apto_reposo"])})
        if not q["apto_reposo"]:
            notas.append(f"{q['serie']}: se bloqueó antes de procesar. Autocorrelación a 1 TR de {q['autocorr_lag1']:+.2f}, "
                         "frente a 0.2–0.4 en BOLD con fluctuaciones fisiológicas; un mapa de semilla sobre esa serie habría dibujado ruido.")

    dicom = []
    if a.dicom and os.path.isdir(a.dicom):
        desc = {"color": "Fusión color T1 + fMRI + tractos (PACS)", "navegacion": "T1 con fMRI y tractos grabados, 12 bit (navegación)"}
        for c in sorted(os.listdir(a.dicom)):
            n, tipo = c.split("_", 1)
            dicom.append({"serie": int(n), "desc": desc.get(tipo, tipo), "cortes": len(os.listdir(os.path.join(a.dicom, c)))})

    bisturi = None
    if a.bisturi and os.path.exists(os.path.join(a.bisturi, "bisturi.json")):
        shutil.copy(os.path.join(a.bisturi, "bisturi.json"), D)
        bi = json.load(open(os.path.join(D, "bisturi.json")))
        if bi.get("lesion"):
            shutil.copy(os.path.join(a.bisturi, bi["lesion"]["archivo"]), D)
        bisturi = {"archivo": "bisturi.json", "lesion": bool(bi.get("lesion")),
                   "centro_mm": (bi.get("lesion") or {}).get("centro_mm")}

    tarea = [mp for mp in ent["mapas"] if mp.get("fuente") != "reposo"]
    leng = next((mp for mp in tarea if mp["dominio"] == "lenguaje"), None)
    primero = leng or (tarea or ent["mapas"])[0]
    otras = list(dict.fromkeys(mp["serie"] for mp in tarea if mp["dominio"] != "lenguaje"))
    R = {"caso": a.caso, "anat": "anat.nii.gz", "umbral": round(umbral, 2), "mapas": mapas, "motor": filas,
         "titulo_lenguaje": leng["serie"] if leng else None, "titulo_motor": " · ".join(otras) if otras else None,
         "tractos": tractos, "distancias": distancias, "lateralidad": lat, "qc": qc, "qc_nota": " ".join(notas),
         "dicom": dicom, "limites": a.limites, "bisturi": bisturi, "reposo": ent.get("reposo") or [],
         "inicio_mm": (bisturi or {}).get("centro_mm") or
                      [round(float(c), 1) for c in nib.affines.apply_affine(anat_i.affine, picos[primero["lab"]][0])]}
    json.dump(R, open(os.path.join(D, "resumen.json"), "w"), indent=1, ensure_ascii=False)
    # Copia en base64 de cada binario: el visor publicado como artifact sólo recibe texto y lo decodifica a blob.
    for f in os.listdir(D):
        if f.endswith((".nii.gz", ".tck")):
            open(os.path.join(D, f + ".b64.txt"), "w").write(base64.b64encode(open(os.path.join(D, f), "rb").read()).decode())
    print(json.dumps({k: R[k] for k in ("umbral", "distancias", "motor")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

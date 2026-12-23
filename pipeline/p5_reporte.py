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
from mriqc_reporte import preparar_mriqc

TRACTOS = {  # nombre en pantalla, variable CSS, color RGBA
    "CST_izq": ("CST izquierdo", "--cst", [64, 214, 120, 255]),
    "CST_der": ("CST derecho", "--cst", [64, 214, 120, 255]),
    "AF_izq": ("Arqueado izquierdo", "--af", [224, 90, 200, 255]),
    "AF_der": ("Arqueado derecho", "--af", [224, 90, 200, 255]),
}
CARA = ("labio", "lengua", "cara", "boca", "lips", "face", "tongue")
AL_ABRIR = 3   # corridas de un mismo dominio que salen encendidas al abrir; la escala de color de cada mapa la pone el visor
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
    ap.add_argument("--lesion_borrador", action="store_true", help="la lesión es un borrador automático del FLAIR")
    ap.add_argument("--zonas", help="carpeta de zonas_ciegas.py")
    ap.add_argument("--manifiesto", help="caso.json, para la hoja de cumplimiento")
    ap.add_argument("--atlas", help="Harvard-Oxford en el T1 (atlas_sujeto.py), para nombrar giros")
    ap.add_argument("--robustez", nargs="*", help="carpetas de robustez.py, una por corrida")
    ap.add_argument("--segunda_tractos", help="dsi.json de p10_dsi.py (tractos con DSI Studio)")
    ap.add_argument("--segunda", help="segunda_via.json de p9_fsl.py (acuerdo AFNI-FSL)")
    ap.add_argument("--movimientos", help="entre_movimientos.json (cada movimiento contra los otros)")
    ap.add_argument("--mriqc", help="salidas de MRIQC; por defecto, mriqc junto a para_reporte.json")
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
    xs = nib.affines.apply_affine(anat_i.affine, np.indices(anat_i.shape[:3]).reshape(3, -1).T)[:, 0].reshape(anat_i.shape[:3])

    mapas, filas, picos, vistos = [], [], {}, set()
    hay_tarea = any(mp.get("fuente") != "reposo" for mp in ent["mapas"])
    from collections import Counter
    por_dominio = Counter(mp["dominio"] for mp in ent["mapas"] if mp.get("fuente") != "reposo")
    orden_dominio = Counter()
    inf = ent.get("inferencia")
    resultados = {c["lab"]: c for c in inf["contrastes"]} if inf else {}
    for mp in ent["mapas"]:
        u = float(mp.get("umbral", umbral))
        pi = nib.load(mp["par"])
        d = np.asanyarray(pi.dataobj).astype(np.float32)
        t = np.where(d >= 2.0, d, 0).astype(np.float32)
        archivo = f"t_{mp['lab']}.nii.gz"
        nib.save(nib.Nifti1Image(t, pi.affine), os.path.join(D, archivo))
        # Capa subumbral (de t = 2 al umbral del reporte), que el visor muestra atenuada: la OHBM y COBIDAS piden ver
        # también lo que no pasa el umbral.
        archivo_sub = f"tsub_{mp['lab']}.nii.gz"
        nib.save(nib.Nifti1Image(np.where(t <= u, t, 0).astype(np.float32), pi.affine), os.path.join(D, archivo_sub))
        sup = t[t > u]
        reposo = mp.get("fuente") == "reposo"
        clave_v = ("reposo", mp["dominio"]) if reposo else mp["dominio"]
        if not reposo and por_dominio[mp["dominio"]] > 1:
            k = orden_dominio[mp["dominio"]]; orden_dominio[mp["dominio"]] += 1
            if k < AL_ABRIR:
                clave_v = (mp["dominio"], k)
        # Encendido al abrir: el primer mapa de cada dominio, o las primeras corridas si hay varias; el reposo sólo si no hay tarea.
        visible = clave_v not in vistos and (not reposo or not hay_tarea)
        vistos.add(clave_v)
        mapas.append({"nombre": mp["nombre"], "archivo": archivo, "sub": archivo_sub, "visible": visible,
                      "dominio": mp["dominio"], "fuente": mp.get("fuente", "tarea"),
                      "serie": mp["serie"], "umbral": u, "lab": mp["lab"],
                      "tope": max(float(np.percentile(sup, 99)), u + 0.01) if sup.size else u + 2})
        # El mapa ya incluye el recorte y las excepciones perilesionales.
        tt = a_rejilla(t, pi.affine, anat_i)
        act = tt > u
        i = np.unravel_index(np.argmax(tt), tt.shape) if act.any() else tuple(n // 2 for n in tt.shape)
        picos[mp["lab"]] = (i, act, bool(xs[i] < 0))
        mapas[-1]["vol_mm3"] = float(act.sum()) * vol_vox
        if mp["lab"] in resultados:
            c = resultados[mp["lab"]]
            base = os.path.join(os.path.dirname(a.entradas), "estadistica")
            # Conservar la rejilla del GLM y los dos signos. No aplicar FAST ni el filtro visual.
            ti = nib.load(os.path.join(base, c["archivos"]["t"]))
            estad = np.asarray(ti.dataobj)
            ajustado = np.asarray(nib.load(os.path.join(base, c["archivos"]["by"])).dataobj)
            decision = np.where(ajustado <= inf["alfa"], np.sign(estad) + 2, 0).astype(np.uint8)
            archivo_by = f"by_{mp['lab']}.nii.gz"
            nib.save(nib.Nifti1Image(decision, ti.affine), os.path.join(D, archivo_by))
            mapas[-1]["by"] = archivo_by
        if act.any() and mp["dominio"] != "lenguaje" and not reposo:
            filas.append({"nombre": mp["nombre"], "t": round(float(tt[i]), 2), "hemisferio": "izquierdo" if xs[i] < 0 else "derecho",
                          "vol_mm3": mapas[-1]["vol_mm3"], "dominio": mp["dominio"]})

    # Giros de cada activación sobre el umbral, con el atlas llevado al paciente (para el reporte estructurado).
    atlas = None
    if a.atlas and os.path.exists(a.atlas):
        import atlas_sujeto
        ati = nib.load(a.atlas)
        atlas = np.rint(a_rejilla(np.asanyarray(ati.dataobj).astype(np.float32), ati.affine, anat_i)).astype(np.int16) \
            if ati.shape[:3] != anat_i.shape[:3] else np.asanyarray(ati.dataobj).astype(np.int16)

    def giros(mask, minimo=0.2):
        if atlas is None or not mask.any():
            return []
        cod, n = np.unique(atlas[mask], return_counts=True)
        out = [{"nombre": atlas_sujeto.nombre(int(c)), "ml": round(float(k) * vol_vox / 1000, 1)}
               for c, k in zip(cod, n) if c > 0 and k * vol_vox / 1000 >= minimo]
        return sorted(out, key=lambda x: -x["ml"])

    for mp, mm in zip(ent["mapas"], mapas):
        mm["regiones"] = giros(picos[mp["lab"]][1])

    # Robustez: % de variantes del análisis en que aparece cada vóxel; capa aparte, el mapa oficial no cambia.
    robustez = None
    for RB in a.robustez or []:
        rj = json.load(open(os.path.join(RB, "robustez.json")))
        robustez = robustez or {"variantes": rj["variantes"], "p": rj["p"], "mapas": {}}
        if robustez["variantes"] != rj["variantes"]:
            # En un estudio puede haber corridas con y sin tiempos de corte.
            robustez["variantes"] = [v if v not in ("con derivada temporal", "sin derivada temporal")
                                     else "alternancia de la derivada temporal según la corrida"
                                     for v in robustez["variantes"]]
        for lab, info in rj["mapas"].items():
            candidatos = [x for x, mp in zip(mapas, ent["mapas"])
                          if mp.get("subbrick", "").split("#")[0] == lab
                          and mp.get("clave_glm") == os.path.basename(RB)]
            if not candidatos:
                continue
            ri = nib.load(os.path.join(RB, info["archivo"]))
            fr = a_rejilla(np.asanyarray(ri.dataobj).astype(np.float32).squeeze(), ri.affine, anat_i)
            for mm in candidatos:
                arch = f"rob_{mm['lab']}.nii.gz"
                nib.save(nib.Nifti1Image(np.where(fr >= 10, fr, 0).astype(np.float32), anat_i.affine), os.path.join(D, arch))
                mm["robustez"] = arch
                robustez["mapas"][mm["nombre"]] = {k: v for k, v in info.items() if k != "archivo"}

    # Segunda vía: acuerdo por vóxel entre AFNI y FSL. No cambia el mapa oficial ni las distancias.
    segunda = json.load(open(a.segunda)) if a.segunda else None
    if segunda:
        import p9_fsl

        def giro(ijk, radio=4):
            if atlas is None:
                return None
            z = atlas[tuple(slice(max(0, k - radio), k + radio + 1) for k in ijk)]
            z = z[z > 0]
            return atlas_sujeto.nombre(int(np.bincount(z).argmax())) if z.size else None
        for mm in mapas:
            info = segunda["mapas"].get(mm["lab"])
            if not info or not info.get("comparable"):
                continue
            mm["acuerdo"] = info["archivo"]
            shutil.copy(os.path.join(os.path.dirname(a.segunda), "segunda_via", info["archivo"]), D)
            info["nombre"] = mm["nombre"]
            info["notas"] = p9_fsl.notas(info, giro)

    # Cada movimiento contra los otros de su corrida: capa aparte. El mapa oficial y las distancias no cambian.
    movimientos = None
    if a.movimientos:
        with open(a.movimientos, encoding="utf-8") as f:
            mj = json.load(f)
        movimientos = {"mapas": [], "omitidas": mj["omitidas"]}
        for mm in mapas:
            info = mj["mapas"].get(mm["lab"])
            if not info:
                continue
            mi = nib.load(os.path.join(os.path.dirname(a.movimientos), info["archivo"]))
            tt = a_rejilla(np.asanyarray(mi.dataobj).astype(np.float32).squeeze(), mi.affine, anat_i)
            act = tt > mm["umbral"]; oficial = picos[mm["lab"]][1]; ml = lambda x: round(float(x.sum()) * vol_vox / 1000, 1)
            arch = f"mov_{mm['lab']}.nii.gz"
            nib.save(nib.Nifti1Image(np.where(act, tt, 0).astype(np.float32), anat_i.affine), os.path.join(D, arch))
            mm["movimiento"] = arch
            fila = {"nombre": mm["nombre"], "contra": info["contra"], "reposo_ml": ml(oficial), "otros_ml": ml(act), "ambos_ml": ml(act & oficial)}
            if act.any():
                i = np.unravel_index(np.argmax(np.where(act, tt, 0)), tt.shape)
                fila.update(t=round(float(tt[i]), 1), mm=[round(float(v), 1) for v in nib.affines.apply_affine(anat_i.affine, i)], lado="izquierdo" if xs[i] < 0 else "derecho",
                            tope=round(max(float(np.percentile(tt[act], 99)), mm["umbral"] + 0.01), 2))
            movimientos["mapas"].append(fila)
            mm["movimiento_tope"] = fila.get("tope", mm["umbral"] + 2)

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

    # Tractos con DSI Studio: capa aparte. Ni las distancias ni el DICOM los usan.
    tractos2 = None
    if a.segunda_tractos:
        with open(a.segunda_tractos, encoding="utf-8") as f:
            tractos2 = json.load(f)
        for v in tractos2["vias"]:
            if v.get("archivo"):
                shutil.copy(os.path.join(os.path.dirname(a.segunda_tractos), v["archivo"]), D)

    lat = json.load(open(a.lat)) if a.lat else None
    distancias = []
    for mp in ent["mapas"]:
        i, act, izq = picos[mp["lab"]]
        if not act.any() or mp.get("fuente") == "reposo":
            continue   # el pico de un mapa de semilla es la propia semilla: su distancia al haz no dice nada
        if mp["dominio"] == "lenguaje":
            lado = (lat or {}).get("global", {}).get("lado")
            if lado not in ("derecho", "izquierdo") or mp["nombre"] != lat.get("mapa", mp["nombre"]):
                continue
            tr = "AF_der" if lado == "derecho" else "AF_izq"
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

    qc, notas_calidad = [], []
    if ent.get("mriqc_incompleto"):
        notas_calidad.append("MRIQC no terminó en esta ejecución. Revisa el control de calidad de AFNI y comprueba la procedencia de cualquier resultado previo.")
    for r in ent["resumenes"]:
        s = r["resumen"]
        sem = s.get("semaforo") or ("verde" if s["fraccion_censurada"] < 0.2 else "ambar")
        qc.append({"serie": r["serie"], "mov": f"{s['movimiento_medio_mm']:.2f} mm", "tsnr": round(s["tsnr"]),
                   "censura": round(100 * s["fraccion_censurada"]), "gl": s.get("gl"), "r_mov": s.get("r_mov_tarea"),
                   "semaforo": sem, "ok": sem != "rojo"})
        corto = r["serie"].split(" · ")[-1]
        if s.get("motivos_calidad"):
            notas_calidad.append(f"{corto}: " + "; ".join(s["motivos_calidad"]) + ".")
        if r.get("revision_pulsos"):
            notas_calidad.append(f"{corto} · {r['revision_pulsos']['detalle']}.")
        if r.get("dominio") == "reposo":
            continue
        st = s.get("slice_timing")
        if st and not st.get("corregido"):
            notas_calidad.append(f"{corto}: sin corrección del tiempo de corte ({st.get('motivo')}).")
            if st.get("derivada_temporal"):
                notas_calidad.append(f"{corto} · AFNI incluyó la derivada temporal de cada condición como "
                                     "regresor de ajuste. El contraste sigue midiendo la amplitud de la respuesta. "
                                     "La derivada no corrige el tiempo de adquisición de los cortes.")
        elif st:
            notas_calidad.append(f"{corto}: tiempo de corte corregido con {st.get('fuente')}.")
        if r.get("mppca"):
            mp_ = r["mppca"]
            notas_calidad.append(f"{corto}: MP-PCA antes del análisis; tSNR del BOLD crudo {mp_['tsnr_antes']:g} → {mp_['tsnr_despues']:g} "
                                 f"({mp_['cambio_pct']:+g} %).")
        if r.get("retroicor"):
            ri_ = r["retroicor"]
            notas_calidad.append(f"{corto}: RETROICOR desde el SCANPHYSLOG (pulso {ri_.get('frecuencia_cardiaca_lpm')} lpm, "
                                 f"respiración {ri_.get('frecuencia_respiratoria_rpm')} rpm)" + (f"; {ri_['aviso']}." if ri_.get("aviso") else "."))
        de = r.get("desempeno")
        if de and de.get("hizo_tarea"):
            txt = {"si": "hizo la tarea", "parcial": "hizo la tarea de forma parcial", "no": "no hizo la tarea"}[de["hizo_tarea"]]
            notas_calidad.append(f"{corto}: {'entrenado antes; ' if de.get('entrenado') else ''}{txt} ({de.get('fuente', 'observación')})"
                                 + (f". {de['nota']}" if de.get("nota") else "."))
        else:
            notas_calidad.append(f"{corto}: no se registró si el paciente hizo la tarea (lo piden ACR, OHBM y el dictado ASFNR).")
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
        bisturi = {"archivo": "bisturi.json", "lesion": bool(bi.get("lesion")), "borrador": a.lesion_borrador,
                   "centro_mm": (bi.get("lesion") or {}).get("centro_mm")}
        if (bisturi["lesion"] and not a.lesion_borrador and not bi["lesion"].get("simulada")
                and ent.get("origen_lesion") == "previa_registrada_revisada"):
            bisturi["origen"] = "previa_registrada_revisada"
            notas_calidad.append("Máscara de la RM previa. El operador confirmó el registro rígido FLIRT al T1 de esta sesión. "
                                 "La máscara se remuestreó por vecino más próximo. Revisa posibles cambios entre estudios.")

    zonas = None
    if a.zonas and os.path.exists(os.path.join(a.zonas, "zonas_ciegas.json")):
        zi = nib.load(os.path.join(a.zonas, "zonas_ciegas.nii.gz"))
        z = a_rejilla(np.asanyarray(zi.dataobj).astype(np.float32), zi.affine, anat_i) if zi.shape != anat_i.shape[:3] \
            else np.asanyarray(zi.dataobj).astype(np.float32)
        z = np.rint(z).astype(np.uint8)
        # Rayado diagonal en el propio volumen (2 de cada 5 vóxeles): el visor lo pinta encima del mapa sin taparlo.
        i, j, k = np.indices(z.shape)
        rayas = np.where(((i + j + k) % 5) < 2, z, 0).astype(np.uint8)
        nib.save(nib.Nifti1Image(rayas, anat_i.affine), os.path.join(D, "zonas_ciegas.nii.gz"))
        nib.save(nib.Nifti1Image(z, anat_i.affine), os.path.join(D, "zonas_ciegas_llena.nii.gz"))
        zonas = {"archivo": "zonas_ciegas.nii.gz", "llena": "zonas_ciegas_llena.nii.gz", **json.load(open(os.path.join(a.zonas, "zonas_ciegas.json")))}

    tarea = [mp for mp in ent["mapas"] if mp.get("fuente") != "reposo"]
    leng = next((mp for mp in tarea if mp["dominio"] == "lenguaje"), None)
    primero = leng or (tarea or ent["mapas"])[0]
    otras = list(dict.fromkeys(mp["serie"] for mp in tarea if mp["dominio"] != "lenguaje"))
    R = {"caso": a.caso, "inferencia": inf, "anat": "anat.nii.gz", "umbral": round(umbral, 2), "mapas": mapas, "motor": filas,
         "titulo_lenguaje": leng["serie"] if leng else None, "titulo_motor": " · ".join(otras) if otras else None,
         "tractos": tractos, "distancias": distancias, "lateralidad": lat, "qc": qc, "qc_nota": " ".join(notas),
         "qc_notas": notas_calidad,
         "margen_aviso": "Las distancias dependen del registro EPI–T1, la distorsión y el suavizado; tómense como aproximadas "
                         "(la OHBM advierte que los márgenes de distancia probablemente no son exactos).",
         "dicom": dicom, "limites": a.limites, "bisturi": bisturi, "zonas": zonas, "robustez": robustez, "segunda_via": segunda, "segunda_tractos": tractos2, "movimientos": movimientos, "reposo": ent.get("reposo") or [],
         "inicio_mm": (bisturi or {}).get("centro_mm") or
                      [round(float(c), 1) for c in nib.affines.apply_affine(anat_i.affine, picos[primero["lab"]][0])]}
    R["mriqc"] = preparar_mriqc(
        a.mriqc or os.path.join(os.path.dirname(a.entradas), "mriqc"), D,
        corridas=ent["resumenes"],
    )
    if bisturi and bisturi["lesion"]:
        L = nib.load(os.path.join(D, bi["lesion"]["archivo"]))
        R["lesion_regiones"] = giros(a_rejilla(np.asanyarray(L.dataobj).astype(np.float32), L.affine, anat_i) > 0.5, 0.5)
    if a.manifiesto:
        import cumplimiento
        import estructurado
        man = json.load(open(a.manifiesto))
        R["cumplimiento"] = cumplimiento.evaluar(man, R, ent["resumenes"])
        R["estructurado"] = estructurado.redactar(R, man, ent["resumenes"], bi if bisturi else None)
        if inf:
            import estadistica
            R["estructurado"] += "\n\n" + estadistica.texto(inf) + "\n"
        if segunda and p9_fsl.texto(segunda):
            R["estructurado"] += "\n\n" + p9_fsl.texto(segunda) + "\n"
        if tractos2:
            import p10_dsi
            R["estructurado"] += "\n\n" + p10_dsi.texto(tractos2) + "\n"
        open(os.path.join(D, "reporte_estructurado.txt"), "w").write(R["estructurado"])
    json.dump(R, open(os.path.join(D, "resumen.json"), "w"), indent=1, ensure_ascii=False)
    # Copia en base64 de cada binario: el visor publicado como artifact sólo recibe texto y lo decodifica a blob.
    for f in os.listdir(D):
        if f.endswith((".nii.gz", ".tck")):
            open(os.path.join(D, f + ".b64.txt"), "w").write(base64.b64encode(open(os.path.join(D, f), "rb").read()).decode())
    print(json.dumps({k: R[k] for k in ("umbral", "distancias", "motor")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

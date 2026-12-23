#!/usr/bin/env python3
"""¿Sale el mismo mapa si la misma persona repite el estudio otro día?

  python repetibilidad.py comparar CASO_A CASO_B SALIDA     una persona, dos sesiones (o dos corridas de la misma tarea)
  python repetibilidad.py grupo CARPETA SALIDA              pares sub-XX_ses-test / sub-XX_ses-retest

CASO_A y CASO_B son carpetas ya procesadas por pipeline/suite.py. Las tareas se emparejan por paradigma y contraste.

Cómo se compara:
  - Los dos T1 se alinean con un registro rígido (FLIRT, 6 grados), una vez en cada sentido. Se usa el promedio y la
    diferencia entre ambos queda como error del registro. Cada mapa se lleva a la mitad del camino, así los dos se
    interpolan lo mismo y ninguna sesión es la referencia.
  - Los mapas son los del reporte: t de AFNI recortado a sustancia gris y blanca, y z de FSL si corrió la segunda vía.
    Se usa el umbral de cada corrida (p < 0.001 bilateral) y clúster mínimo de 160 mm³.
  - Dice en todo el cerebro y dentro de la región que corresponde a la tarea, en los dos hemisferios (atlas Harvard-Oxford
    llevado al T1 de la sesión A). Pico y centro, en esa región y en el hemisferio donde el promedio activa más.

Es una medida de repetibilidad, no de exactitud: dos mapas pueden coincidir y estar equivocados los dos.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import unicodedata

import nibabel as nib
import numpy as np
from scipy import ndimage
from scipy.linalg import expm, logm
from scipy.ndimage import map_coordinates

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "pipeline"))
import atlas_sujeto  # noqa: E402
import p2_lateralidad  # noqa: E402

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
ENV = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
CLUSTER_MM3, PASO = 160, 2.0
# Dónde se busca el pico: códigos de Harvard-Oxford (1–48).
REGIONES = [
    (r"mano|dedo|finger|hand", "manos y dedos", [7, 17]),
    (r"pie|foot|feet", "pies", [7, 17, 26]),
    (r"labio|lengua|cara|lips|tongue", "labios y lengua", [7, 17, 42]),
]
LENGUAJE = [("region", p2_lateralidad.ROIS["frontal"]), ("temporoparietal", p2_lateralidad.ROIS["temporoparietal"])]  # las mismas de la lateralidad


def sh(*a):
    subprocess.run([str(x) for x in a], check=True, env=ENV, stdout=subprocess.DEVNULL)


def leer(f):
    with open(f, encoding="utf-8") as h:
        return json.load(h)


def guardar(o, f):
    with open(f, "w", encoding="utf-8") as h:
        json.dump(o, h, ensure_ascii=False, indent=1)


def sin_acentos(x):
    return "".join(c for c in unicodedata.normalize("NFD", x.lower()) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------- registro
def vox_a_fsl(img):
    """Coordenadas de FLIRT: milímetros desde la esquina, con x invertida si la imagen es neurológica."""
    z = np.array(img.header.get_zooms()[:3], float)
    F = np.diag([*z, 1.0])
    if np.linalg.det(img.affine[:3, :3]) > 0:
        F[0, 0], F[0, 3] = -z[0], (img.shape[0] - 1) * z[0]
    return F


def a_mundo(mat, src, ref):
    return ref.affine @ np.linalg.inv(vox_a_fsl(ref)) @ mat @ vox_a_fsl(src) @ np.linalg.inv(src.affine)


def rigida(M):
    """La rotación más cercana, para quitar el redondeo de FLIRT."""
    u, _, v = np.linalg.svd(M[:3, :3])
    R = M.copy(); R[:3, :3] = u @ v
    return R


def alinear(t1a, t1b, S):
    """Devuelve H, tal que x_A = H·x_medio y x_B = H⁻¹·x_medio, y cuánto difieren los dos sentidos del registro (mm)."""
    for k, t in (("a", t1a), ("b", t1b)):
        if not os.path.exists(S(f"cerebro_{k}.nii.gz")):
            # Los ejes en orden estándar: un T1 sagital y uno axial no se encuentran con giros de ±30°. El espacio de mundo no cambia.
            # La suite entrega el T1 ya sin cráneo (afni_proc): no se le vuelve a quitar.
            sh("fslreorient2std", t, S(f"cerebro_{k}"))
    a, b = nib.load(S("cerebro_a.nii.gz")), nib.load(S("cerebro_b.nii.gz"))
    for src, ref, out in (("b", "a", "b_a"), ("a", "b", "a_b")):
        if not os.path.exists(S(out + ".mat")):
            sh("flirt", "-in", S(f"cerebro_{src}"), "-ref", S(f"cerebro_{ref}"), "-omat", S(out + ".mat"), "-dof", 6,
               "-searchrx", -30, 30, "-searchry", -30, 30, "-searchrz", -30, 30)
    ba = rigida(a_mundo(np.loadtxt(S("b_a.mat")), b, a))
    ab = np.linalg.inv(rigida(a_mundo(np.loadtxt(S("a_b.mat")), a, b)))
    L = (np.real(logm(ba)) + np.real(logm(ab))) / 2
    ijk = np.argwhere(np.asanyarray(b.dataobj).squeeze() > 0)[::97]
    x = nib.affines.apply_affine(b.affine, ijk)
    dif = np.linalg.norm(nib.affines.apply_affine(ba, x) - nib.affines.apply_affine(ab, x), axis=1)
    mov = np.linalg.norm(nib.affines.apply_affine(expm(L), x) - x, axis=1)
    return expm(L / 2), {"error_medio_mm": round(float(dif.mean()), 2), "error_max_mm": round(float(dif.max()), 2),
                         "cambio_de_posicion_mm": round(float(mov.mean()), 1)}


# ---------------------------------------------------------------- mapas de un caso
def mapas(caso):
    """Los mapas de tarea del reporte, con su umbral, por las dos vías."""
    r = leer(f"{caso}/reporte/datos/resumen.json")
    cj = leer(f"{caso}/caso.json")["corridas"]
    par = {c["nombre"]: c.get("paradigma") or c["nombre"] for c in cj}
    sv = leer(f"{caso}/segunda_via.json") if os.path.exists(f"{caso}/segunda_via.json") else {}
    out, veces = [], {}
    for m in r["mapas"]:
        f = f"{caso}/mapas/t_{m['lab']}_par.nii.gz"
        if m.get("fuente") != "tarea" or not os.path.exists(f):
            continue
        k = (sin_acentos(re.sub(r"\s*\(\d+\)$", "", par.get(m["serie"], m["serie"]))), sin_acentos(m["nombre"]))
        veces[k] = veces.get(k, 0) + 1
        vias = {"AFNI": (f, float(m["umbral"]))}
        z = f"{caso}/segunda_via/z_{m['lab']}_par.nii.gz"
        if os.path.exists(z) and sv.get("mapas", {}).get(m["lab"], {}).get("comparable"):
            vias["FSL"] = (z, float(sv["umbral_z"]))
        out.append(dict(clave=k, vez=veces[k], nombre=m["nombre"], serie=m["serie"], dominio=m["dominio"], vias=vias))
    qc = {q["serie"]: {x: q.get(x) for x in ("mov", "tsnr", "censura", "gl", "r_mov")} for q in r.get("qc", [])}
    lat = r.get("lateralidad") or {}
    li = {k: v["li_bootstrap"] for k, v in {**lat.get("rois", {}), **({"global": lat["global"]} if "global" in lat else {})}.items()
          if v.get("li_bootstrap") is not None}
    return out, qc, li


def tomar(f, M, malla, orden=1):
    i = nib.load(f) if isinstance(f, str) else f
    d = np.asanyarray(i.dataobj).astype(np.float32).squeeze()
    xyz = nib.affines.apply_affine(np.linalg.inv(i.affine) @ M, malla["mundo"]).T
    return map_coordinates(d, xyz, order=orden, mode="constant").reshape(malla["forma"])


def hacer_malla(t1):
    """Malla isotrópica de 2 mm que cubre el cerebro de la sesión A."""
    i = nib.load(t1)
    ijk = np.argwhere(np.asanyarray(i.dataobj).squeeze() > 0)
    x = nib.affines.apply_affine(i.affine, ijk)
    lo, hi = x.min(0) - 8, x.max(0) + 8
    forma = tuple(np.ceil((hi - lo) / PASO).astype(int) + 1)
    A = np.diag([PASO] * 3 + [1.0]); A[:3, 3] = lo
    return dict(forma=forma, affine=A, mundo=nib.affines.apply_affine(A, np.indices(forma).reshape(3, -1).T))


# ---------------------------------------------------------------- medidas
def activo(t, u):
    lab, n = ndimage.label(t > u, structure=np.ones((3, 3, 3)))
    if not n:
        return t > u
    tam = ndimage.sum(t > u, lab, range(1, n + 1)) * PASO ** 3
    return np.isin(lab, 1 + np.flatnonzero(tam >= CLUSTER_MM3))


def dice(a, b):
    s = a.sum() + b.sum()
    return None if s == 0 else round(float(2 * (a & b).sum() / s), 3)


def mismo_tamano(ta, tb, dentro, n):
    """Dice con el mismo número de vóxeles en las dos sesiones: quita el efecto de que un día active más fuerte."""
    if n < 20:
        return None
    corte = lambda t: (t >= np.partition(t[dentro], -n)[-n]) & dentro
    return dice(corte(ta), corte(tb))


def en_region(ta, tb, aa, ab, atlas, codigos, malla):
    """Pico y centro de cada sesión dentro de la región, en el hemisferio que más activa en promedio."""
    prom = np.clip((ta + tb) / 2, 0, None)
    lados = {"izquierdo": np.isin(atlas, codigos), "derecho": np.isin(atlas, [c + 100 for c in codigos])}
    fuerza = {k: float(np.sort(prom[r])[-60:].sum()) if r.sum() > 60 else 0.0 for k, r in lados.items()}
    lado = max(fuerza, key=fuerza.get); R = lados[lado]
    if not (aa & R).any() or not (ab & R).any():
        return {"hemisferio": lado, "pico_mm": None, "centro_mm": None, "nota": "no pasó el umbral en las dos sesiones"}
    mundo = malla["mundo"].reshape(*malla["forma"], 3)
    pico = [mundo[np.unravel_index(np.argmax(np.where(R & a, t, -np.inf)), t.shape)] for t, a in ((ta, aa), (tb, ab))]
    centro = [np.average(mundo[R & a], axis=0, weights=t[R & a]) for t, a in ((ta, aa), (tb, ab))]
    return {"hemisferio": lado, "pico_mm": round(float(np.linalg.norm(pico[0] - pico[1])), 1),
            "centro_mm": round(float(np.linalg.norm(centro[0] - centro[1])), 1),
            "t_pico": [round(float(np.where(R & a, t, 0).max()), 1) for t, a in ((ta, aa), (tb, ab))],
            "punto": [round(float(v), 1) for v in (pico[0] + pico[1]) / 2]}


def medir(ta, tb, ua, ub, codigos, atlas, malla):
    """codigos: [(nombre, códigos del atlas)]; el primero es la región de la tarea."""
    dentro = (ta != 0) & (tb != 0)
    ta, tb = np.where(dentro, ta, 0), np.where(dentro, tb, 0)
    aa, ab = activo(ta, ua), activo(tb, ub)
    zona = dentro & np.isin(atlas, [c + k for c in codigos[0][1] for k in (0, 100)])  # los dos hemisferios
    za, zb = aa & zona, ab & zona
    ml = PASO ** 3 / 1000
    return {"volumen_ml": [round(float(aa.sum() * ml), 1), round(float(ab.sum() * ml), 1)], "dice": dice(aa, ab),
            "volumen_region_ml": [round(float(za.sum() * ml), 1), round(float(zb.sum() * ml), 1)], "dice_region": dice(za, zb),
            "dice_region_mismo_tamano": mismo_tamano(ta, tb, zona, int((za.sum() + zb.sum()) / 2)),
            "r_region": round(float(np.corrcoef(ta[zona], tb[zona])[0, 1]), 3) if zona.sum() > 60 else None,
            **{n: en_region(ta, tb, aa, ab, atlas, c, malla) for n, c in codigos}}, aa, ab, ta, tb


def regiones_de(m):
    """Manda el nombre del contraste; el de la corrida sólo si el contraste no lo aclara («Motor · mano, pie y labios» trae los tres)."""
    if m["dominio"] == "lenguaje":
        return LENGUAJE
    for texto in (sin_acentos(m["nombre"]), m["clave"][0]):
        for patron, _, cod in REGIONES:
            if re.search(patron, texto):
                return [("region", cod)]
    return [("region", list(range(1, 49)))]


# ---------------------------------------------------------------- una persona
def comparar(A, B, salida, figura=True):
    os.makedirs(salida, exist_ok=True)
    S = lambda f: os.path.join(salida, f)
    misma = os.path.realpath(A) == os.path.realpath(B)
    t1a, t1b = f"{A}/anat.nii.gz", f"{B}/anat.nii.gz"
    H, reg = alinear(t1a, t1b, S)
    # Atlas en la persona: el registro al MNI de la sesión A; si la suite no lo hizo (sin lenguaje), se hace aquí.
    warp = f"{A}/lateralidad/mni2t1_warp.nii.gz"
    if not os.path.exists(warp):
        warp = S("mni2t1_warp.nii.gz")
        if not os.path.exists(warp):
            p2_lateralidad.registrar(t1a, S, sin_craneo=True)
    if not os.path.exists(S("ho_a.nii.gz")):
        subprocess.run([sys.executable, atlas_sujeto.__file__, "--t1", t1a, "--warp", warp, "--salida", S("ho_a.nii.gz")], check=True)
    malla = hacer_malla(S("cerebro_a.nii.gz"))
    Hi = np.linalg.inv(H)
    atlas = np.rint(tomar(S("ho_a.nii.gz"), H, malla, 0)).astype(int)
    ma, qa, la = mapas(A); mb, qb, lb = mapas(B)
    res = {"sesiones": [os.path.basename(os.path.normpath(A)), os.path.basename(os.path.normpath(B))], "registro": reg,
           "umbral": "p < 0.001 bilateral por corrida, clúster mínimo de 160 mm³", "entre_sesiones": [], "misma_sesion": [],
           "calidad": [qa, qb], "lateralidad": {k: [la[k], lb[k], round(abs(la[k] - lb[k]), 3)] for k in la if k in lb},
           "sin_pareja": sorted({m["nombre"] for m in ma + mb if m["clave"] not in {x["clave"] for x in ma} & {x["clave"] for x in mb}})}
    capas = {}

    def par(x, y, Mx, My, tipo):
        fila = {"tarea": x["nombre"], "serie": x["serie"], "corridas": [x["vez"], y["vez"]], "vias": {}}
        for v in x["vias"]:
            if v in y["vias"]:
                (fx, ux), (fy, uy) = x["vias"][v], y["vias"][v]
                fila["vias"][v], *c = medir(tomar(fx, Mx, malla), tomar(fy, My, malla), ux, uy, regiones_de(x), atlas, malla)
                capas.setdefault((x["nombre"], tipo), {})[v] = (c, ux, uy, fila["vias"][v])
        res[tipo].append(fila)

    if not misma:
        for x in ma:
            for y in mb:
                if x["clave"] == y["clave"] and x["vez"] == y["vez"]:
                    par(x, y, H, Hi, "entre_sesiones")
    for grupo, M in ((ma, H), (mb, Hi)) if not misma else ((ma, H),):
        for i, x in enumerate(grupo):
            for y in grupo[i + 1:]:
                if x["clave"] == y["clave"]:
                    par(x, y, M, M, "misma_sesion")
    guardar(res, S("repetibilidad.json"))
    if figura and capas:
        import repetibilidad_figuras as F
        F.persona(res, capas, tomar(t1a, H, malla), malla, S)
    return res


# ---------------------------------------------------------------- grupo de referencia
def grupo(carpeta, salida, procesos=5):
    from concurrent.futures import ProcessPoolExecutor
    os.makedirs(salida, exist_ok=True)
    pares = [(a, a.replace("_ses-test", "_ses-retest")) for a in sorted(glob.glob(f"{carpeta}/sub-*_ses-test"))]
    pares = [(a, b) for a, b in pares if all(os.path.exists(f"{x}/reporte/datos/resumen.json") for x in (a, b))]
    with ProcessPoolExecutor(procesos) as ex:
        todos = list(ex.map(_uno, [(a, b, f"{salida}/{os.path.basename(a).split('_')[0]}") for a, b in pares]))
    guardar(todos, f"{salida}/pares.json")
    ref = resumir(todos)
    guardar(ref, f"{salida}/referencia.json")
    return ref


def _uno(a):
    return comparar(*a, figura=False)


MEDIDAS = {**{k: (lambda v, k=k: v[k]) for k in ("dice", "dice_region", "dice_region_mismo_tamano", "r_region")},
           "pico_mm": lambda v: v["region"]["pico_mm"], "centro_mm": lambda v: v["region"]["centro_mm"],
           "volumen_ml": lambda v: round(float(np.mean(v["volumen_ml"])), 1),
           "razon_volumen": lambda v: round(max(v["volumen_ml"]) / min(v["volumen_ml"]), 2) if min(v["volumen_ml"]) > 0 else None}


def resumir(todos):
    out = {"personas": len({r["sesiones"][0].split("_")[0] for r in todos}), "tareas": {}}
    for r in todos:
        for f in r["entre_sesiones"]:
            for v, m in f["vias"].items():
                d = out["tareas"].setdefault(f["tarea"], {}).setdefault(v, {k: [] for k in MEDIDAS})
                for k, fn in MEDIDAS.items():
                    d[k].append(fn(m))
    for vias in out["tareas"].values():
        for v, d in vias.items():
            for k, x in list(d.items()):
                y = [z for z in x if z is not None]
                d[k] = {"mediana": round(float(np.median(y)), 3) if y else None, "min": min(y, default=None), "max": max(y, default=None),
                        "n": len(y), "valores": x}
    out["registro_error_max_mm"] = [r["registro"]["error_max_mm"] for r in todos]
    lado = lambda x: "izquierdo" if x >= 0.2 else "derecho" if x <= -0.2 else "bilateral"  # los cortes del reporte
    for k in sorted({k for r in todos for k in r["lateralidad"]}):
        v = [r["lateralidad"][k] for r in todos if k in r["lateralidad"]]; d = [x[2] for x in v]
        out.setdefault("lateralidad", {})[k] = {"n": len(v), "diferencia_mediana": round(float(np.median(d)), 3), "min": min(d), "max": max(d),
                                                "mismo_lado": sum(lado(a) == lado(b) for a, b, _ in v), "valores": v}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="que", required=True)
    c = s.add_parser("comparar"); c.add_argument("a"); c.add_argument("b"); c.add_argument("salida")
    g = s.add_parser("grupo"); g.add_argument("carpeta"); g.add_argument("salida")
    u = s.add_parser("unir", help="junta los pares.json de varios grupos en una sola referencia"); u.add_argument("pares", nargs="+"); u.add_argument("salida")
    x = ap.parse_args()
    if x.que == "unir":
        return guardar(resumir([r for f in x.pares for r in leer(f)]), x.salida)
    if x.que == "grupo":
        r = grupo(x.carpeta, x.salida)
        for k, d in r.get("lateralidad", {}).items():
            print(f"LI {k}: mismo lado en {d['mismo_lado']} de {d['n']}, diferencia mediana {d['diferencia_mediana']} ({d['min']}–{d['max']})")
        for t, vias in r["tareas"].items():
            for v, d in vias.items():
                print(f"{t:10s} {v:5s} " + "  ".join(f"{k} {d[k]['mediana']} ({d[k]['min']}–{d[k]['max']}, n={d[k]['n']})" for k in ("dice", "dice_region", "dice_region_mismo_tamano", "r_region", "pico_mm", "centro_mm", "razon_volumen")))
    else:
        r = comparar(x.a, x.b, x.salida)
        for f in r["entre_sesiones"] + r["misma_sesion"]:
            for v, d in f["vias"].items():
                print(f"{f['tarea']:10s} {v:5s} dice {d['dice']}  en su región {d['dice_region']}  mismo tamaño {d['dice_region_mismo_tamano']}  r {d['r_region']}  pico {d['region']['pico_mm']} mm  centro {d['region']['centro_mm']} mm  {d['volumen_ml']} mL")


if __name__ == "__main__":
    main()

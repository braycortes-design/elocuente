#!/usr/bin/env python3
"""Segunda opinión de los tractos con DSI Studio (AutoTrack, Yeh 2020), en una capa aparte del reporte.

Los tractos oficiales siguen siendo los de p3_tractos.py: el bisturí, las distancias y el DICOM no usan nada de aquí.
Este paso repite el corticoespinal y el arqueado con otro programa, mide en qué coinciden, y agrega vías que p3 no hace.

  1. DSI Studio corre como programa externo, en un contenedor sin red y con los datos del caso de sólo lectura. Parte de
     la misma difusión que p3 (ya corregida por eddy, con los bvecs rotados) y la reconstruye con GQI.
  2. Qué vías se siguen: el corticoespinal y el arqueado siempre, para comparar. Con lesión, las que en el atlas pasan a
     CERCA_MM o menos de ella. Sin lesión, las de SIN_LESION. Es una regla fija a propósito: probamos que el modelo local
     propusiera vías en 12 lesiones simuladas y dejaba fuera algunas cercanas, como la radiación óptica a 16 mm.
  3. Cada vía se lleva al T1 con el registro de p3. Si cae fuera del cerebro o en el otro hemisferio, no se muestra.
  4. Coincidencia: qué parte del núcleo de cada programa tiene alguna fibra del otro a 4 mm o menos, y dónde está lo que sobra.

DSI Studio tiene licencia CC BY-NC-SA 4.0: no se distribuye con Elocuente ni sirve para uso comercial. Si no está
instalado, la etapa se omite. SUITE_DSI es su carpeta y SUITE_DSI_IMAGEN la imagen de Docker en que corre.

Uso: python p10_dsi.py --tractos DIR --dwi F --bval F --bvec F --t1 T1 --marco ANAT --cache DIR --salida DIR
     [--lesion mascara.nii.gz] [--hilos 12]
"""
import argparse
import gzip
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile

import nibabel as nib
import numpy as np
from nibabel.affines import apply_affine
from nibabel.streamlines import ArraySequence, Tractogram
from scipy.ndimage import distance_transform_edt, label, map_coordinates

import atlas_sujeto

H = os.path.expanduser("~")
DSI = os.path.realpath(os.environ.get("SUITE_DSI", f"{H}/herramientas/dsistudio"))
IMAGEN = os.environ.get("SUITE_DSI_IMAGEN", "dsistudio-spark:local")
PROGRAMA = f"{DSI}/dsi-studio-spark/dsi_studio"
ATLAS = f"{DSI}/dsi-studio-spark/tract/human"
FSL = os.environ.get("FSLDIR", f"{H}/fsl")
FA_MNI = f"{FSL}/data/standard/FMRIB58_FA_1mm.nii.gz"
CERCA_MM = 20        # se siguen las vías que en el atlas pasan a esta distancia o menos de la lesión; criterio nuestro
JUNTO_MM = 4.0       # hay coincidencia si el otro programa tiene alguna fibra a esta distancia o menos
DIFERENCIA_MM = 2.0  # desde aquí se avisa que las dos distancias a la lesión no son iguales
NUCLEO = 0.05        # núcleo: vóxeles con al menos 5 % de la densidad del percentil 99
SOBRA_ML = 0.5       # lo que sólo dibuja un método se nombra desde este volumen
ALTA, MEDIA = 80, 60  # % del núcleo; criterio nuestro, sin validar
FIBRAS_VISOR = 600

_A, _P = "Association_", "ProjectionBasalGanglia_"
# «{}» es el lado (L o R) en los nombres de AutoTrack; una vía puede juntar varios haces de DSI Studio.
VIAS = {
    "CST": {"nombre": "Corticoespinal", "funcion": "movimiento del lado contrario", "haces": ["ProjectionBrainstem_CorticospinalTract{}"]},
    "AF": {"nombre": "Arqueado", "funcion": "lenguaje: repetir y armar los sonidos de las palabras", "haces": [_A + "ArcuateFasciculus{}"]},
    "SLF": {"nombre": "Longitudinal superior II y III", "funcion": "articulación del habla y atención al espacio",
            "haces": [_A + "SuperiorLongitudinalFasciculus{}_2", _A + "SuperiorLongitudinalFasciculus{}_3"]},
    "FAT": {"nombre": "Frontal oblicuo", "funcion": "inicio y fluidez del habla", "haces": [_A + "FrontalAslantTract{}"]},
    "IFOF": {"nombre": "Frontooccipital inferior", "funcion": "significado de las palabras", "haces": [_A + "InferiorFrontoOccipitalFasciculus{}"]},
    "UF": {"nombre": "Uncinado", "funcion": "nombrar, sobre todo personas", "haces": [_A + "UncinateFasciculus{}"]},
    "OR": {"nombre": "Radiación óptica", "funcion": "campo visual del lado contrario", "haces": [_P + "OpticRadiation{}"]},
    "CG": {"nombre": "Cíngulo", "funcion": "memoria y control de la conducta",
           "haces": [_A + "Cingulum{}_FrontalParietal", _A + "Cingulum{}_Parahippocampal"]},
}
COMPARADAS = ("CST", "AF")          # las que también hace p3_tractos.py
SIN_LESION = ("CST", "AF", "FAT", "IFOF", "OR")
LADOS = {"izq": ("L", "izquierdo"), "der": ("R", "derecho")}


def nombre(via, lado):
    n = VIAS[via]["nombre"]
    lado = LADOS[lado][1]
    return f"{n} {lado[:-1] + 'a' if n.startswith('Radiación') else lado}"


def instalado():
    """(True, "") si DSI Studio puede correr aquí; si no, (False, motivo)."""
    if not (os.path.exists(PROGRAMA) and os.path.exists(ATLAS + ".tt.gz")):
        return False, "DSI Studio no está instalado en esta máquina"
    if not shutil.which("docker") or subprocess.run(["docker", "image", "inspect", IMAGEN], capture_output=True).returncode:
        return False, "falta la imagen de Docker en que corre DSI Studio"
    return True, ""


def dsi(trabajo, *args):
    """Corre DSI Studio sin red. Sólo puede escribir en la carpeta de trabajo."""
    print("DSI Studio", args[0], flush=True)
    r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--user", f"{os.getuid()}:{os.getgid()}",
                        "-v", f"{DSI}:{DSI}:ro", "-v", f"{os.path.abspath(trabajo)}:/w", "-w", "/w", "-e", "HOME=/tmp",
                        "-e", "QT_QPA_PLATFORM=offscreen", IMAGEN, PROGRAMA, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    salida = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)
    print(salida[max(0, salida.find("DSI Studio (doi")):], flush=True)   # sin el aviso de NVIDIA que imprime el contenedor
    return salida


def afin_simple(img):
    """Mismo orden y sentido de los ejes, sin la oblicuidad: DSI Studio trabaja en un marco recto y las fibras vuelven al
    del paciente con la matriz completa."""
    ejes = nib.io_orientation(img.affine)
    A = np.eye(4)
    A[:3, :3] = 0
    for i, z in enumerate(img.header.get_zooms()[:3]):
        A[int(ejes[i, 0]), i] = ejes[i, 1] * z
    A[:3, 3] = -A[:3, :3] @ ((np.array(img.shape[:3]) - 1) / 2)
    return A


# ---------------------------------------------------------------- reconstrucción y seguimiento (en caché, espacio de difusión)
def reconstruir(a):
    if os.path.exists(os.path.join(a.cache, "dwi.gqi.fz")):
        return False
    os.makedirs(a.cache, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.cache) as T:
        img = nib.load(a.dwi)
        nib.save(nib.Nifti1Image(np.asanyarray(img.dataobj).astype(np.float32), afin_simple(img)), os.path.join(T, "dwi.nii.gz"))
        shutil.copy(a.bval, os.path.join(T, "bval")); shutil.copy(a.bvec, os.path.join(T, "bvec"))
        dsi(T, "--action=src", "--source=/w/dwi.nii.gz", "--bval=/w/bval", "--bvec=/w/bvec", "--output=/w/dwi.sz")
        dsi(T, "--action=rec", "--source=/w/dwi.sz", "--method=4", "--template=human", "--check_btable=0", "--other_output=fa,md,iso",
            "--output=/w/dwi.gqi.fz")
        if not os.path.exists(os.path.join(T, "dwi.gqi.fz")):
            raise RuntimeError("DSI Studio no pudo reconstruir la difusión")
        os.replace(os.path.join(T, "dwi.gqi.fz"), os.path.join(a.cache, "dwi.gqi.fz"))
    return True


def seguir(cache, vias, hilos):
    """Sigue los haces que falten en la caché. Los que AutoTrack no encuentra quedan anotados para no repetirlos."""
    ruta = os.path.join(cache, "hechos.json")
    hechos = []
    if os.path.exists(ruta):
        with open(ruta) as f:
            hechos = json.load(f)
    faltan = [h.format(LADOS[l][0]) for v in vias for l in LADOS for h in VIAS[v]["haces"] if h.format(LADOS[l][0]) not in hechos]
    if not faltan:
        return 0
    os.makedirs(os.path.join(cache, "atk"), exist_ok=True)
    salida = dsi(cache, "--action=atk", "--source=/w/dwi.gqi.fz", "--template=human", f"--track_id={','.join(faltan)}", "--output=/w/atk",
                 "--trk_format=trk.gz", "--overwrite=1", f"--thread_count={hilos}")
    if not any(archivo(cache, h) for h in faltan):
        raise RuntimeError("AutoTrack no dejó ninguna vía" + (": " + salida.split("❌")[1].split("\n")[0] if "❌" in salida else ""))
    with open(ruta, "w") as f:
        json.dump(hechos + faltan, f)
    return len(faltan)


def archivo(cache, haz):
    f = os.path.join(cache, "atk", f"dwi.{haz}.trk.gz")
    return f if os.path.exists(f) else None


# ---------------------------------------------------------------- atlas de fibras de DSI Studio, para saber qué pasa cerca
def leer_atlas(ruta):
    """Fibras del atlas en mm del MNI: {haz: [puntos]}. El archivo es un MATLAB v4 comprimido; cada fibra guarda su primer
    punto en enteros de 32 bits y los pasos en 8 bits, todo en 1/32 de vóxel."""
    b, i, V = gzip.open(ruta + ".tt.gz").read(), 0, {}
    while i < len(b):
        t, m, n, _, largo = struct.unpack_from("<5i", b, i); i += 20
        k = b[i:i + largo - 1].decode(); i += largo
        tipo = np.dtype({0: "f8", 1: "f4", 2: "i4", 3: "i2", 4: "u2", 5: "u1"}[(t // 10) % 10])
        V[k] = np.frombuffer(b, tipo, m * n, i); i += m * n * tipo.itemsize
    pista, M = V["track"].tobytes(), V["trans_to_mni"].reshape(4, 4)
    with open(ruta + ".txt") as f:
        nombres = [r.strip() for r in f if r.strip()]
    out, p = {}, 0
    for c in V["cluster"]:
        n = struct.unpack_from("<I", pista, p)[0]
        ini = np.frombuffer(pista, "<i4", 3, p + 4)
        pasos = np.frombuffer(pista, np.int8, n - 3, p + 16).reshape(-1, 3)
        xyz = np.cumsum(np.vstack([ini, pasos]).astype(np.int64), 0) / 32
        out.setdefault(nombres[c], []).append(apply_affine(M, xyz))
        p += n + 13
    return out


def aplicar(entrada, ref, warp, salida):
    subprocess.run([f"{FSL}/bin/applywarp", "-i", entrada, "-r", ref, "-w", warp, "-o", salida, "--interp=nn"], check=True,
                   env=dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ"))


def llevar_atlas(tractos, cache):
    """Territorio de cada vía y nombres de región en el espacio de difusión, con el registro no lineal de p3_tractos.py."""
    fv, fl = os.path.join(cache, "vias_atlas.nii.gz"), os.path.join(cache, "lugares.nii.gz")
    fa, warp = os.path.join(tractos, "fa.nii.gz"), os.path.join(tractos, "mni2fa_warp.nii.gz")
    if not os.path.exists(fv):
        ref, todas = nib.load(FA_MNI), leer_atlas(ATLAS)
        v = np.zeros(ref.shape[:3] + (2 * len(VIAS),), np.uint8)
        for k, (via, l) in enumerate((v_, l_) for v_ in VIAS for l_ in LADOS):
            fibras = [f for h in VIAS[via]["haces"] for f in todas[h.format(LADOS[l][0])]]
            v[..., k] = contar(fibras, np.linalg.inv(ref.affine), ref.shape[:3]) > 0
        with tempfile.TemporaryDirectory(dir=cache) as T:
            nib.save(nib.Nifti1Image(v, ref.affine), os.path.join(T, "v.nii.gz"))
            aplicar(os.path.join(T, "v.nii.gz"), fa, warp, os.path.join(T, "vias.nii.gz"))
            os.replace(os.path.join(T, "vias.nii.gz"), fv)
    if not os.path.exists(fl):
        # Harvard-Oxford partido en lados (1–48 izquierdo, 101–148 derecho), más cerebelo y tronco.
        hi = nib.load(atlas_sujeto.HO)
        at, x = np.asanyarray(hi.dataobj).astype(np.int16), apply_affine(hi.affine, np.indices(hi.shape).reshape(3, -1).T)[:, 0].reshape(hi.shape)
        der = x >= 0
        at = np.where((at > 0) & der, at + 100, at)
        cb = np.asanyarray(nib.load(f"{FSL}/data/atlases/Cerebellum/Cerebellum-MNIfnirt-maxprob-thr25-1mm.nii.gz").dataobj) > 0
        tr = np.asanyarray(nib.load(atlas_sujeto.HO.replace("-cort-", "-sub-")).dataobj) == 8
        at[(at == 0) & cb] = 200; at[(at == 200) & der] = 201; at[(at == 0) & tr] = 202
        # El atlas del cerebelo sólo trae la corteza: su sustancia blanca toma el nombre de lo más cercano.
        mm = apply_affine(hi.affine, np.indices(hi.shape).reshape(3, -1).T).reshape(*hi.shape, 3)
        d, i = distance_transform_edt(at < 200, return_indices=True)
        hueco = (at == 0) & (mm[..., 2] < -15) & (mm[..., 1] < -30) & (d <= 12)
        at[hueco] = at[tuple(i[:, hueco])]
        with tempfile.TemporaryDirectory(dir=cache) as T:
            nib.save(nib.Nifti1Image(at.astype(np.int16), hi.affine), os.path.join(T, "l.nii.gz"))
            aplicar(os.path.join(T, "l.nii.gz"), fa, warp, os.path.join(T, "lugares.nii.gz"))
            os.replace(os.path.join(T, "lugares.nii.gz"), fl)
    return np.asanyarray(nib.load(fv).dataobj) > 0, np.asanyarray(nib.load(fl).dataobj).astype(np.int16)


def lugar(codigo):
    return {200: "hemisferio cerebeloso izquierdo", 201: "hemisferio cerebeloso derecho", 202: "tronco del encéfalo"}.get(codigo) \
        or atlas_sujeto.nombre(codigo)


# ---------------------------------------------------------------- qué vías seguir
def elegir(les, vias_atlas, zooms):
    """les: lesión en la rejilla de difusión, o None. Devuelve {via: motivo} y las distancias del atlas con que se eligió."""
    if les is None or not les.any():
        return {v: "siempre" if v in COMPARADAS else "sin lesion" for v in SIN_LESION}, {"regla_mm": CERCA_MM}
    d, mm = distance_transform_edt(~les, sampling=zooms), {}
    for k, via in enumerate(v for v in VIAS for _ in LADOS):
        t = vias_atlas[..., k]
        if t.any():
            mm[via] = min(mm.get(via, np.inf), round(float(d[t].min()), 1))
    elegidas = {v: "siempre" for v in COMPARADAS}
    elegidas.update({v: "cerca" for v, x in mm.items() if x <= CERCA_MM and v not in elegidas})
    return elegidas, {"regla_mm": CERCA_MM, "atlas_mm": mm}


# ---------------------------------------------------------------- medidas
def contar(fibras, a_voxel, forma):
    """Densidad de puntos por vóxel. Se intercalan dos puntos entre cada par para no dejar huecos."""
    v = np.zeros(forma, np.float32)
    if not len(fibras):
        return v
    n = np.array([len(f) for f in fibras])
    p = apply_affine(a_voxel, np.concatenate([np.asarray(f) for f in fibras]))
    sigue = np.ones(len(p), bool); sigue[np.cumsum(n) - 1] = False
    a, b = p[sigue], p[np.flatnonzero(sigue) + 1]
    for q in (p, a + (b - a) / 3, a + 2 * (b - a) / 3):
        i = np.round(q).astype(int)
        i = i[np.all((i >= 0) & (i < np.array(forma)), 1)]
        np.add.at(v, tuple(i.T), 1)
    return v


def nucleo(dens):
    return dens > NUCLEO * np.percentile(dens[dens > 0], 99) if (dens > 0).any() else dens > 0


def comparar(elo, otro, zooms, lugar_de):
    """Coincidencia de dos densidades en la misma rejilla y lo que sólo dibuja cada una, con su lugar."""
    vol = float(np.prod(zooms)) / 1000
    A, B = nucleo(elo), nucleo(otro)
    # Lo que se busca es dónde un programa no puso ninguna fibra, así que se mide contra todo el haz del otro y no sólo su núcleo.
    dA, dB = distance_transform_edt(~(elo > 0), sampling=zooms), distance_transform_edt(~(otro > 0), sampling=zooms)
    a, b = 100 * float((dB[A] <= JUNTO_MM).mean()), 100 * float((dA[B] <= JUNTO_MM).mean())
    r = {"elocuente_pct": round(a), "dsi_pct": round(b), "dice": round(2 * float((A & B).sum()) / float(A.sum() + B.sum()), 2),
         "elocuente_ml": round(float(A.sum()) * vol, 1), "dsi_ml": round(float(B.sum()) * vol, 1)}
    r["acuerdo"] = "alto" if min(a, b) >= ALTA else "parcial" if min(a, b) >= MEDIA else "bajo"
    for clave, sobra in (("solo_elocuente", A & (dB > JUNTO_MM)), ("solo_dsi", B & (dA > JUNTO_MM))):
        g, n = label(sobra, np.ones((3, 3, 3)))
        t = np.bincount(g.ravel())[1:] if n else np.array([])
        r[clave] = [{"ml": round(float(t[k]) * vol, 1), **lugar_de(g == k + 1)} for k in np.argsort(-t)[:2] if t[k] * vol >= SOBRA_ML]
    return r


def minuscula(n):
    return n[0].lower() + n[1:]


def notas(info):
    """Frases de la comparación, cada una con el punto del T1 al que mover la cruz."""
    out = []
    donde = lambda x: "en contacto" if x == 0 else f"a {x:g} mm"  # noqa: E731
    for v in info["vias"]:   # primero lo que cambia la distancia a la lesión
        a, b = v.get("lesion_mm"), v.get("elocuente_mm")
        if a is not None and b is not None and min(a, b) <= CERCA_MM and abs(a - b) > DIFERENCIA_MM:
            out.append({"texto": f"{v['nombre']} y la lesión: {donde(a)} con DSI Studio, {donde(b)} con Elocuente. Conviene revisar ese borde.",
                        "mm": v["cerca_mm"], "via": v["via"]})
    for c in info["comparacion"]:
        if c.get("motivo"):
            out.append({"texto": f"{c['nombre']}: {c['motivo']}."})
            continue
        t = {"alto": "los dos programas coinciden en lo principal", "parcial": "coinciden sólo en parte", "bajo": "no coinciden"}[c["acuerdo"]]
        out.append({"texto": f"{c['nombre']}: {t}. El {c['elocuente_pct']} % del haz de Elocuente tiene fibras de DSI Studio a {JUNTO_MM:g} mm o menos, "
                             f"y el {c['dsi_pct']} % al revés."})
        for clave, quien in (("solo_elocuente", "Elocuente"), ("solo_dsi", "DSI Studio")):
            for s in c[clave]:
                out.append({"texto": f"{c['nombre']}, sólo {quien}: {s['ml']:g} mL" + (f" hacia {s['lugar']}" if s["lugar"] else "") + ".",
                            "mm": s["mm"], "via": c["id"].split("_")[0]})
    return out


def articulo(l):
    if not l:
        return None
    return ("la " if l.split()[0] in ("ínsula", "corteza") else "el ") + l


def texto(info):
    """Párrafo para el borrador del reporte estructurado."""
    if not info.get("vias"):
        return ""
    t = ("SEGUNDA OPINIÓN DE LOS TRACTOS (DSI Studio, AutoTrack)\nMisma difusión con otro programa. Los tractos oficiales y sus distancias son los "
         "de Elocuente.\n")
    t += "".join(f"- {n['texto']}\n" for n in info["notas"])
    con = [v for v in info["vias"] if v.get("lesion_mm") is not None and v["lesion_mm"] <= CERCA_MM]
    if con:
        t += f"Vías a {CERCA_MM} mm o menos de la lesión según DSI Studio: " + "; ".join(
            f"{minuscula(v['nombre'])} {'en contacto' if v['lesion_mm'] == 0 else format(v['lesion_mm'], 'g') + ' mm'}" for v in sorted(con, key=lambda v: v["lesion_mm"])) + ".\n"
    faltan = [minuscula(v["nombre"]) for v in info["vias"] if not v["fibras"]]
    if faltan:
        t += "Sin fibras: " + ", ".join(faltan) + ". Eso no demuestra que falte el haz.\n"
    return t + "Método sin validar en este centro. Que coincidan apoya el trazo, no demuestra función."


# ---------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser()
    for k in ("tractos", "dwi", "bval", "bvec", "t1", "marco", "cache", "salida"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--lesion"); ap.add_argument("--hilos", type=int, default=12)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    nueva = reconstruir(a)
    vias_atlas, lugares = llevar_atlas(a.tractos, a.cache)

    fai = nib.load(os.path.join(a.tractos, "fa.nii.gz")); fa = np.asanyarray(fai.dataobj)
    hemi = np.asanyarray(nib.load(os.path.join(a.tractos, "hemisferios_en_dwi.nii.gz")).dataobj)   # 1 derecho, 2 izquierdo
    dwi = nib.load(a.dwi); mi, t1 = nib.load(a.marco), nib.load(a.t1)
    zooms = mi.header.get_zooms()[:3]; vol = float(np.prod(zooms)) / 1000
    recto = dwi.affine @ np.linalg.inv(afin_simple(dwi))                              # marco recto de DSI Studio -> mm de difusión
    dwi_vox_t1 = np.linalg.inv(t1.affine) @ np.linalg.inv(np.loadtxt(os.path.join(a.tractos, "t1_a_dwi_mundo.txt")))
    a_marco = mi.affine @ dwi_vox_t1                                                  # el T1 y su marco comparten vóxeles

    les = les_dwi = dist = None
    if a.lesion:
        l = nib.load(a.lesion)
        if l.shape[:3] != mi.shape[:3]:
            raise RuntimeError("la lesión no está en la rejilla del T1")
        les = np.asanyarray(l.dataobj) > 0
        dist, idx = distance_transform_edt(~les, sampling=zooms, return_indices=True)
        g = np.indices(fa.shape).reshape(3, -1).T
        les_dwi = map_coordinates(les.astype(np.float32), apply_affine(dwi_vox_t1 @ fai.affine, g).T, order=1).reshape(fa.shape) > 0.3
    elegidas, eleccion = elegir(les_dwi, vias_atlas, fai.header.get_zooms()[:3])
    print("Vías:", json.dumps(elegidas, ensure_ascii=False), flush=True)
    seguidas = seguir(a.cache, elegidas, a.hilos)

    def en_mm(ijk):
        return [round(float(x), 1) for x in apply_affine(mi.affine, ijk)]

    vox_a_dwi = np.linalg.inv(fai.affine) @ np.linalg.inv(a_marco) @ mi.affine

    def lugar_de(mascara):
        p = np.argwhere(mascara)
        centro = p[np.argmin(np.linalg.norm(p - p.mean(0), axis=1))]
        i = np.clip(np.round(apply_affine(vox_a_dwi, p)).astype(int), 0, np.array(lugares.shape) - 1)
        c = lugares[tuple(i.T)]; c = c[c > 0]
        return {"mm": en_mm(centro), "lugar": articulo(lugar(int(np.bincount(c).argmax()))) if len(c) >= 0.2 * len(p) else None}

    with open(os.path.join(a.tractos, "metricas.json")) as f:
        met = json.load(f)["tractos"]
    vias, comparacion, rng = [], [], np.random.default_rng(42)
    for via, motivo in sorted(elegidas.items(), key=lambda t: list(VIAS).index(t[0])):
        for l, (letra, _) in LADOS.items():
            v = {"id": f"{via}_{l}", "via": via, "nombre": nombre(via, l), "funcion": VIAS[via]["funcion"], "elegida": motivo, "fibras": 0, "vol_ml": 0,
                 "lesion_mm": None, "elocuente_mm": None}
            fibras = []
            for h in VIAS[via]["haces"]:
                f = archivo(a.cache, h.format(letra))
                if f:
                    fibras += [apply_affine(recto, s) for s in nib.streamlines.load(f).streamlines if len(s) > 1]
            dens = None
            if fibras:
                i = np.round(apply_affine(np.linalg.inv(fai.affine), np.concatenate(fibras))).astype(int)
                i = np.clip(i, 0, np.array(fa.shape) - 1)
                dentro, h = float((fa[tuple(i.T)] > 0.05).mean()), hemi[tuple(i.T)]
                propio, otro = (h == (2 if l == "izq" else 1)).mean(), (h == (1 if l == "izq" else 2)).mean()
                v.update(dentro_pct=round(100 * dentro), otro_lado_pct=round(100 * float(otro)))
                if dentro < 0.8 or otro > 0.1 * propio:
                    v["motivo"] = "no pasó la revisión: las fibras caen fuera del cerebro o en el otro hemisferio"
                    fibras = []
            if fibras:
                en_t1 = [apply_affine(a_marco, f) for f in fibras]
                dens = contar(en_t1, np.linalg.inv(mi.affine), mi.shape[:3])
                v.update(fibras=len(fibras), vol_ml=round(float((dens > 0).sum()) * vol, 1), archivo=f"dsi_{via}_{l}.tck")
                ver = en_t1 if len(en_t1) <= FIBRAS_VISOR else [en_t1[k] for k in np.sort(rng.choice(len(en_t1), FIBRAS_VISOR, replace=False))]
                nib.streamlines.save(Tractogram(ArraySequence([np.asarray(f, np.float32) for f in ver]), affine_to_rasmm=np.eye(4)), os.path.join(a.salida, v["archivo"]))
                if dist is not None:   # mismo criterio que el bisturí: cualquier vóxel con fibra
                    d = np.where(dens > 0, dist, np.inf); c = np.unravel_index(np.argmin(d), d.shape)
                    v.update(lesion_mm=round(float(d[c]), 1), cerca_mm=en_mm(c))
            if via in COMPARADAS:
                c = {"id": v["id"], "nombre": v["nombre"]}
                de = os.path.join(a.tractos, f"densidad_{via}_{l}.nii.gz")
                hay = bool(met.get(v["id"], {}).get("fibras")) and os.path.exists(de)
                if hay:
                    elo = np.asanyarray(nib.load(de).dataobj)
                    if dist is not None:
                        v["elocuente_mm"] = round(float(dist[elo > 0].min()), 1)
                if hay and dens is not None:
                    c.update(comparar(elo, dens, zooms, lugar_de))
                else:
                    c["motivo"] = ("ninguno de los dos programas encontró fibras" if not hay and dens is None
                                   else "sólo Elocuente encontró fibras" if hay else "sólo DSI Studio encontró fibras")
                comparacion.append(c)
            vias.append(v)
            print(v["nombre"], v["fibras"], "fibras", v["lesion_mm"], "mm", flush=True)
    R = {"programa": "DSI Studio, AutoTrack", "vias": vias, "comparacion": comparacion, "eleccion": eleccion, "junto_mm": JUNTO_MM,
         "criterio_pct": [ALTA, MEDIA], "reutilizado": not nueva and not seguidas}
    R["notas"] = notas(R)
    with open(os.path.join(a.salida, "dsi.json"), "w") as f:
        json.dump(R, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()

"""Inferencia bilateral de tarea sobre la rejilla del GLM, antes del recorte visual.

Una familia reúne todos los pares (vóxel de la máscara EPI, contraste de tarea)
de las corridas analizadas del caso. Nunca incluye redes de reposo ni variantes.
Uso independiente: python estadistica.py CASO/para_reporte.json --salida DIR
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import nibabel as nib
import numpy as np
import scipy
from scipy.stats import t as student

AFNI = Path(os.environ.get("SUITE_AFNI", "~/abin")).expanduser()
ALFA = 0.05
METODOS = ("by", "bh", "holm")


def ajustar(p):
    """P ajustadas de BY y BH (FDR) y Holm (FWER), devueltas en el orden original."""
    p = np.asarray(p, dtype=np.float64)
    if p.ndim != 1 or not p.size or not np.all((p >= 0) & (p <= 1)):
        raise ValueError("La familia debe contener probabilidades finitas entre 0 y 1.")
    ix = np.argsort(p, kind="stable")
    s = p[ix]
    i = np.arange(1, p.size + 1, dtype=np.float64)
    bh = np.minimum.accumulate((s * p.size / i)[::-1])[::-1]
    holm = np.maximum.accumulate(s * i[::-1])
    def original(a):
        r = np.empty_like(a)
        r[ix] = np.minimum(1.0, a)
        return r
    return {"bh": original(bh), "by": original(bh * np.sum(1 / i)), "holm": original(holm)}


def diagnostico(matriz):
    """Rango numérico y κ₂ normalizada de X tras censura, antes del blanqueo de REML."""
    x = np.asarray(matriz, dtype=float)
    if x.ndim != 2 or not x.size or not np.isfinite(x).all():
        raise ValueError("La matriz de diseño está vacía o tiene valores no finitos.")
    n, k = x.shape
    norma = np.linalg.norm(x, axis=0)
    xn = x / np.where(norma > 0, norma, 1)
    rango = int(np.linalg.matrix_rank(xn))
    if rango < k or n <= rango:
        raise ValueError(f"Diseño no identificable o sin grados de libertad tras censura. "
                         f"Filas {n}, columnas {k}, rango {rango}.")
    return dict(filas=n, columnas=k, rango=rango, gl=n - rango, condicion=float(np.linalg.cond(xn)))


def grados(aux, indice):
    """BRICK_STATAUX se organiza en grupos de índice, código, longitud y parámetros."""
    v = list(map(float, aux.split()))
    j = 0
    while j + 3 <= len(v):
        k, codigo, n = map(int, v[j:j + 3])
        if n < 0 or j + 3 + n > len(v):
            break
        if k == indice and codigo == 3 and n == 1 and 0 < v[j + 3] < np.inf:
            return v[j + 3]
        j += 3 + n
    raise ValueError(f"AFNI no declara un estadístico t con grados de libertad válidos en el índice {indice}.")


def _sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _corrida(ruta):
    archivo = Path(ruta)
    x = archivo.with_name("X.xmat.1D")
    mask = archivo.with_name("mascara.nii.gz")
    diseno = diagnostico(np.loadtxt(x, ndmin=2))
    etiquetas = subprocess.check_output([AFNI / "3dinfo", "-label", archivo], text=True).strip().split("|")
    aux = subprocess.check_output([AFNI / "3dAttribute", "BRICK_STATAUX", archivo], text=True)
    img = nib.load(archivo)
    mi = nib.load(mask)
    if mi.shape[:3] != img.shape[:3] or not np.allclose(mi.affine, img.affine, atol=1e-4, rtol=0):
        raise ValueError("La máscara EPI y los estadísticos tienen geometrías distintas.")
    m = np.asarray(mi.dataobj).reshape(img.shape[:3])
    if not np.isfinite(m).all() or not np.any(m > 0):
        raise ValueError("Máscara EPI vacía o no finita.")
    m = m > 0
    data = np.asarray(img.dataobj).reshape(img.shape[:3] + (-1,))
    if data.shape[3] != len(etiquetas) or len(set(etiquetas)) != len(etiquetas):
        raise ValueError("Etiquetas de AFNI ambiguas o incompatibles con los mapas.")
    huellas = {f.name: _sha(f) for f in (archivo, x, mask)}
    return img, m, data, etiquetas, aux, diseno, huellas


def _guardar(destino, nombre, valores, img, m, fondo=0):
    v = np.full(m.shape, fondo, dtype=valores.dtype)
    v[m] = valores
    out = nib.Nifti1Image(v, img.affine)
    out.header.set_xyzt_units("mm")
    nib.save(out, destino / nombre)
    return nombre


def inferir(mapas, salida):
    """No remuestrea los t ni excluye voxeles según su efecto, signo o p."""
    grupos = {}
    for mp in mapas:
        if mp.get("fuente") != "reposo":
            grupos.setdefault(mp["stats"], []).append(mp)
    if not grupos:
        return None
    dest = Path(salida)
    dest.mkdir(parents=True, exist_ok=True)
    partes, filas = [], []
    vistos = set()
    for ruta, grupo in grupos.items():
        img, m, datos, labs, aux, x, huellas = _corrida(ruta)
        for mp in grupo:
            lab, sub = mp["lab"], mp["subbrick"]
            if not re.fullmatch(r"[A-Za-z0-9_]+", lab) or lab in vistos:
                raise ValueError(f"Identificador de mapa inválido o duplicado ({lab}).")
            vistos.add(lab)
            it = labs.index(sub)
            ib = labs.index(sub.replace("_Tstat", "_Coef"))
            gl = grados(aux, it)
            if gl != x["gl"] or mp.get("gl", gl) != gl:
                raise ValueError(f"{lab} tiene grados de libertad incompatibles entre AFNI, X y el informe.")
            t, beta = datos[..., it][m], datos[..., ib][m]
            if not (np.isfinite(t).all() and np.isfinite(beta).all()):
                raise ValueError(f"Estadísticos no finitos dentro de la máscara de {lab}.")
            p = 2 * student.sf(np.abs(t.astype(float)), gl)
            partes.append((p, t, m, img.affine))
            archivos = {"mascara": _guardar(dest, lab + "_mascara.nii.gz", np.ones(t.size, np.uint8), img, m),
                        "t": _guardar(dest, lab + "_t.nii.gz", t, img, m),
                        "beta": _guardar(dest, lab + "_beta.nii.gz", beta, img, m)}
            filas.append(dict(lab=lab, nombre=mp["nombre"], serie=mp["serie"], subbrick=sub,
                              pesos=mp.get("pesos"), referencia=mp.get("referencia"), gl=gl,
                              diseno=x, sha256=huellas, pruebas=int(t.size), archivos=archivos,
                              avisos=mp.get("avisos", [])))
        del datos

    p_todas = np.concatenate([a[0] for a in partes])
    ajustadas = ajustar(p_todas)
    inicio = 0
    for f, (p, t, m, affine) in zip(filas, partes):
        fin = inicio + p.size
        f["conteos"] = {}
        for metodo, vals in [("sin_ajuste", p)] + [(k, ajustadas[k][inicio:fin]) for k in METODOS]:
            umbral = 0.001 if metodo == "sin_ajuste" else ALFA
            pasa = vals < umbral if metodo == "sin_ajuste" else vals <= umbral
            f["conteos"][metodo] = dict(positivos=int(np.sum(pasa & (t > 0))), negativos=int(np.sum(pasa & (t < 0))))
            nombre = f["lab"] + "_p_" + metodo + ".nii.gz"
            v = np.ones(m.shape, dtype=np.float64)
            v[m] = vals
            out = nib.Nifti1Image(v, affine)
            out.header.set_xyzt_units("mm")
            nib.save(out, dest / nombre)
            f["archivos"][metodo] = nombre
        inicio = fin
    informe = dict(version=1, alfa=ALFA, pruebas=int(p_todas.size), contrastes=filas,
                   familia="Vóxeles de full_mask de AFNI por contraste de tarea incluido, todas las corridas procesadas",
                   bilateral=True, umbral_sin_ajuste=0.001, principal="by", sensibilidad=["bh", "holm"],
                   versiones={"numpy": np.__version__, "scipy": scipy.__version__, "nibabel": nib.__version__})
    (dest / "inferencia.json").write_text(json.dumps(informe, ensure_ascii=False, allow_nan=False, indent=2))
    return informe


def texto(informe):
    lineas = ["INFERENCIA DE TAREA · INVESTIGACIÓN",
              f"{informe['pruebas']} pruebas bilaterales en una sola familia. Rejilla y máscara del GLM, sin filtro por tamaño.",
              "Vóxeles positivos/negativos con p ajustada ≤ 0.05. Principal BY (FDR). Sensibilidad BH (FDR) y Holm (FWER)."]
    for c in informe["contrastes"]:
        pares = [f"{k.upper()} {c['conteos'][k]['positivos']}/{c['conteos'][k]['negativos']}" for k in METODOS]
        lineas.append(f"{c['serie']} · {c['nombre']} frente a {', '.join(c['referencia'] or ['referencia sin declarar'])} "
                      f"({c['gl']:g} gl). " + ", ".join(pares) + ".")
        lineas.extend(c["avisos"])
    lineas.append("Los mapas de visualización, la lateralidad y las distancias son descriptivos. "
                  "Un resultado negativo no descarta función. Revisar adquisición, ejecución, registro y acoplamiento neurovascular.")
    return "\n".join(lineas)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("entradas")
    cli.add_argument("--salida", required=True)
    a = cli.parse_args()
    informe = inferir(json.loads(Path(a.entradas).read_text())["mapas"], a.salida)
    print(texto(informe) if informe else "Sin contrastes de tarea.")

#!/usr/bin/env python3
"""Exporta fsaverage6 y Destrieux para el mapa de referencia del Copiloto.

Necesita numpy y nibabel. No descarga datos ni procesa estudios de pacientes.
Ejemplo: python generar_atlas.py --fsaverage6 /ruta/a/fsaverage6 \
    --version-freesurfer 8.2.0 --salida app/atlas_datos.js

La procedencia y las condiciones de los datos se conservan en FreeSurfer.txt.
"""

import argparse
import base64
from datetime import datetime
import json
from pathlib import Path
import re
import shutil

import nibabel as nib
import numpy as np


def codificar(datos, tipo):
    """Orden C; el tipo fija el signo, el ancho y el orden de bytes."""
    return base64.b64encode(np.asarray(datos, dtype=tipo).tobytes(order="C")).decode("ascii")


def limites(datos):
    return {"min": datos.min(axis=0).tolist(), "max": datos.max(axis=0).tolist()}


def coordenadas(datos):
    if datos.ndim != 2 or datos.shape[1] != 3 or not np.isfinite(datos).all():
        raise ValueError("La superficie debe contener coordenadas XYZ finitas")
    enteros = np.rint(datos * 100)
    if enteros.min() < -32768 or enteros.max() > 32767:
        raise ValueError("Las coordenadas en centésimas de mm no caben en Int16")
    error = float(np.abs(enteros / 100 - datos).max())
    if error > 0.005000001:
        raise ValueError("Error de cuantización mayor de media centésima de mm")
    return codificar(enteros, "<i2"), error


def leer_hemisferio(raiz, hemisferio):
    pial, caras = nib.freesurfer.read_geometry(str(raiz / "surf" / f"{hemisferio}.pial"))
    inflada, caras_inflada = nib.freesurfer.read_geometry(str(raiz / "surf" / f"{hemisferio}.inflated"))
    etiquetas, _, nombres = nib.freesurfer.read_annot(
        str(raiz / "label" / f"{hemisferio}.aparc.a2009s.annot"), orig_ids=False
    )
    surcos = nib.freesurfer.read_morph_data(str(raiz / "surf" / f"{hemisferio}.sulc"))
    nombres = [re.sub(r"^(?:ctx[-_])?(?:lh|rh)[-_.]", "", n.decode("utf-8")) for n in nombres]
    n = len(pial)
    if n != 40962 or caras.shape != (81920, 3):
        raise ValueError(f"{hemisferio}: la geometría no corresponde a fsaverage6")
    if inflada.shape != pial.shape or not np.array_equal(caras, caras_inflada):
        raise ValueError(f"{hemisferio}: pial e inflated no comparten topología")
    if caras.min() < 0 or caras.max() >= n or caras.max() > 65535:
        raise ValueError(f"{hemisferio}: índices de caras fuera de rango")
    if etiquetas.shape != (n,) or surcos.shape != (n,) or not np.isfinite(surcos).all():
        raise ValueError(f"{hemisferio}: etiquetas o surcos no corresponden a los vértices")
    if etiquetas.min() < -1 or etiquetas.max() >= len(nombres):
        raise ValueError(f"{hemisferio}: etiqueta sin nombre")
    if len(nombres) != len(set(nombres)) or len(nombres) > 256 or "Unknown" not in nombres:
        raise ValueError(f"{hemisferio}: tabla de nombres inválida para Uint8")
    # Las superficies pueden cruzar ligeramente la línea media. Se comprueba
    # el hemisferio completo, sin recortar ni mover ninguno de sus vértices.
    signo = -1 if hemisferio == "lh" else 1
    if float(np.median(pial[:, 0])) * signo <= 0:
        raise ValueError(f"{hemisferio}: orientación izquierda/derecha inesperada")
    return {"pial": pial, "inflada": inflada, "caras": caras,
            "etiquetas": etiquetas, "surcos": surcos, "nombres": nombres}


def generar(raiz):
    originales = {lado: leer_hemisferio(raiz, hemi) for lado, hemi in (("izq", "lh"), ("der", "rh"))}
    nombres = originales["izq"]["nombres"]
    if set(nombres) != set(originales["der"]["nombres"]):
        raise ValueError("Las tablas de nombres de ambos hemisferios no coinciden")
    indices = {nombre: i for i, nombre in enumerate(nombres)}
    datos = {"id": "fsaverage6-a2009s-v1", "nombres": nombres, "encuadre": {
        superficie: limites(np.vstack([h[superficie] for h in originales.values()]))
        for superficie in ("pial", "inflada")
    }}
    resumen = {}
    for lado, h in originales.items():
        # read_annot devuelve índices de tabla, no los identificadores RGB.
        # Se remapean por nombre para compartir una sola tabla entre lados.
        mapa = np.asarray([indices[nombre] for nombre in h["nombres"]], dtype=np.uint8)
        etiquetas = np.full(len(h["etiquetas"]), indices["Unknown"], dtype=np.uint8)
        conocidos = h["etiquetas"] >= 0
        etiquetas[conocidos] = mapa[h["etiquetas"][conocidos]]
        pial, error_pial = coordenadas(h["pial"])
        inflada, error_inflada = coordenadas(h["inflada"])
        surcos = np.rint(h["surcos"].astype(np.float64) * 20)
        recortados = int(np.count_nonzero((surcos < -128) | (surcos > 127)))
        datos[lado] = {"pial": pial, "inflada": inflada,
                       "caras": codificar(h["caras"], "<u2"),
                       "etiquetas": codificar(etiquetas, "u1"),
                       "surcos": codificar(np.clip(surcos, -128, 127), "i1")}
        resumen[lado] = {"vertices": len(h["pial"]), "caras": len(h["caras"]),
                         "pial_mm": limites(h["pial"]), "inflada_mm": limites(h["inflada"]),
                         "error_maximo_mm": max(error_pial, error_inflada),
                         "surcos_originales": [float(h["surcos"].min()), float(h["surcos"].max())],
                         "surcos_recortados": recortados}
    return datos, resumen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fsaverage6", type=Path, required=True, help="Plantilla fsaverage6 de FreeSurfer")
    parser.add_argument("--version-freesurfer", required=True, help="Versión de la distribución de origen")
    parser.add_argument("--salida", type=Path, default=Path(__file__).resolve().parents[1] / "app" / "atlas_datos.js")
    args = parser.parse_args()
    if not re.fullmatch(r"\d+(?:\.\d+){1,3}", args.version_freesurfer):
        parser.error("La versión debe tener formato numérico, por ejemplo 8.2.0")
    datos, resumen = generar(args.fsaverage6)
    comentario = f"""/*
Referencia anatómica: FreeSurfer {args.version_freesurfer}, plantilla fsaverage6.
Superficies pial/inflated, surcos sulc y atlas Destrieux (aparc.a2009s).
Procedencia, referencias y condiciones de redistribución: FreeSurfer.txt.
Generado con herramientas/generar_atlas.py. Modificaciones: coordenadas
surface RAS en Int16 little-endian (dividir entre 100 para obtener mm),
caras Uint16 little-endian con el orden original, etiquetas Uint8 referidas
a nombres, surcos Int8 (dividir entre 20), y codificación base64.
Encuadre: mínimos y máximos originales en mm de ambos hemisferios.
No se han trasladado, reflejado ni rotado las superficies. Los hemisferios
inflados se superponen en sus coordenadas originales; cualquier separación
en pantalla es sólo una transformación de visualización.
Plantilla de referencia: no representa la anatomía ni la función de un paciente.
*/
"""
    contenido = comentario + "window.AtlasDatos = " + json.dumps(datos, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + ";\n"
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    if args.salida.exists():
        respaldo = args.salida.with_name(args.salida.name + ".bak_atlas_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
        shutil.copy2(args.salida, respaldo)
    args.salida.write_text(contenido, encoding="utf-8")
    print(json.dumps({"id": datos["id"], "nombres": len(datos["nombres"]), "bytes": len(contenido.encode("utf-8")),
                      "hemisferios": resumen}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Borrador topográfico T1/FLAIR sin BOLD, para revisión humana.

API: analizar_topografia(directorio, timeout_s=1800) -> dict serializable.
CLI: python topografia_lesion.py DIRECTORIO [--timeout 1800]
Entradas: una serie 3D en entradas/t1 y otra en entradas/flair (NIfTI o
DICOM). No consulta configuración del servidor, casos ajenos ni bitácoras.
Los controles son criterios operativos conservadores, no validación clínica.
"""

import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import nibabel as nib
from nibabel.processing import resample_to_output, resample_from_to
import numpy as np
from scipy import ndimage as ndi

if __package__:
    from .escena_exportar import exportar_escena
else:
    from escena_exportar import exportar_escena

try:
    from .atlas_sujeto import NOMBRES
except ImportError:
    from atlas_sujeto import NOMBRES


FUENTES = [
    "p8_lesion.py: hiperintensidad FLAIR frente al hemisferio de menor señal; z > 2, suavizado de 2 mm y componente mayor.",
    "FSL BET (-R -f 0.35), FLIRT rígido FLAIR/T1 y FLIRT afín T1/MNI152 (12 grados de libertad).",
    "FSL Harvard-Oxford cortical: probabilidad máxima, umbral 25 %, resolución 2 mm; etiquetas 1–48.",
    "Solapamientos calculados por conteo de vóxeles de máscara y atlas en la rejilla T1 de análisis de 2 mm; interpolación de etiquetas por vecino más próximo.",
    "topografia_lesion.py: auditoría del mapa FLAIR z > 2 de p8 antes de filtrar por lado; bloqueo si ese filtro excluye un componente de al menos 1 mL.",
]
LIMITACIONES = [
    "Borrador de investigación: requiere revisar y corregir segmentación y registro. Los controles automáticos no demuestran exactitud clínica.",
    "La hiperintensidad FLAIR puede incluir edema u otras alteraciones; no equivale al borde tumoral. El método no es adecuado para lesiones pequeñas, bilaterales o cavidades con LCR.",
    "p8 compara medianas FLAIR de ambos lados para elegir la referencia: puede fallar en focos pequeños, elegir el lado equivocado u omitir focos del otro lado. El control de componentes descartados no detecta ni excluye multifocalidad. Un resultado bloqueado o sin máscara no descarta alteración.",
    "Registro afín a una plantilla: no corrige desplazamiento local por masa ni establece anatomía individual con precisión quirúrgica.",
    "Harvard-Oxford cortical no cubre toda la sustancia blanca ni todas las estructuras profundas. La fracción sin etiqueta se informa por separado.",
    "El solapamiento anatómico no demuestra función, dominancia, infiltración ni seguridad de resección. No se estima distancia a tractos.",
    "Las imágenes de revisión no incluyen identificadores directos ni cara; siguen siendo información anatómica sensible.",
]
MENSAJES = {
    "opciones": "Revisa el método y las series requeridas para esta modalidad.",
    "anterior": "No se pudo verificar el registro entre ambos T1. Revisa la RM actual y delimita la lesión de nuevo.",
    "correccion": "La corrección no coincide con el T1 de esta revisión. No se ha aplicado.",
    "tumor": "El modelo solicitado no produjo una máscara utilizable. Verifica las cuatro series y el perfil. Puedes elegir el trazado manual.",
    "entrada_ausente": "Falta una serie T1 o FLAIR.",
    "serie_ambigua": "Cada entrada debe contener una sola serie estructural 3D inequívoca; selecciona la serie antes de continuar.",
    "imagen_invalida": "No se pudo validar una imagen 3D con intensidad, orientación y unidades espaciales utilizables.",
    "entrada_excesiva": "La entrada supera los límites de archivos, tamaño o rejilla para este borrador.",
    "estudios_incompatibles": "Los DICOM no permiten confirmar un mismo estudio y paciente, con una serie distinta por entrada.",
    "dependencia_ausente": "No están disponibles todas las herramientas o plantillas necesarias en el servidor.",
    "conversion_fallida": "No se pudo convertir la serie DICOM.",
    "cerebro_no_utilizable": "La extracción cerebral no supera los controles operativos; hace falta revisión manual.",
    "segmentacion_no_utilizable": "El borrador FLAIR no supera los controles operativos; no se proponen regiones. El método compara medianas de ambos lados y puede fallar en focos pequeños, elegir el lado equivocado u omitir focos del otro lado; no descarta alteración ni multifocalidad.",
    "registro_no_utilizable": "El registro no supera los controles operativos; no se proponen regiones.",
    "tiempo_agotado": "El procesamiento excedió el tiempo disponible y se detuvo.",
    "procesamiento_fallido": "No se pudo completar el borrador; revisa las series con el equipo responsable.",
}


class Bloqueado(Exception):
    def __init__(self, codigo):
        self.codigo = codigo
        super().__init__(codigo)


def _resultado(codigo="procesamiento_fallido"):
    return {"version": 1, "estado": "bloqueado", "codigo": codigo,
            "mensaje": MENSAJES[codigo], "revision_humana_obligatoria": True,
            "hemisferio": None, "lesion": None, "regiones": [], "propuestas": [],
            "controles": [], "fuentes": list(FUENTES), "limitaciones": list(LIMITACIONES),
            "mosaico_png": None}


def _ejecutar(cmd, env, limite, codigo="procesamiento_fallido"):
    restante = limite - time.monotonic()
    if restante <= 0:
        raise Bloqueado("tiempo_agotado")
    # No se crean logs y nunca se devuelve stdout/stderr de herramientas externas.
    proceso = subprocess.Popen([str(x) for x in cmd], env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        retorno = proceso.wait(timeout=restante)
    except subprocess.TimeoutExpired:
        os.killpg(proceso.pid, signal.SIGKILL)
        proceso.wait()
        raise Bloqueado("tiempo_agotado") from None
    if retorno:
        raise Bloqueado(codigo)


def _entorno(trabajo):
    fsl = Path(os.environ.get("SUITE_FSL", os.environ.get("FSLDIR", str(Path.home() / "fsl"))))
    env = dict(os.environ, FSLDIR=str(fsl), FSLOUTPUTTYPE="NIFTI_GZ", OMP_NUM_THREADS="2",
               MPLCONFIGDIR=str(trabajo / "matplotlib"), PYTHONDONTWRITEBYTECODE="1",
               PATH=f"{fsl / 'share/fsl/bin'}:{fsl / 'bin'}:" + os.environ.get("PATH", ""))
    graficos = Path(os.environ.get("SUITE_PYA", str(Path.home() / "miniconda/envs/hippunfold24/bin/python")))
    referencia = fsl / "data/standard/MNI152_T1_2mm_brain.nii.gz"
    atlas = fsl / "data/atlases/HarvardOxford/HarvardOxford-cort-maxprob-thr25-2mm.nii.gz"
    if not all(shutil.which(x, path=env["PATH"]) for x in ("bet", "flirt", "convert_xfm", "dcm2niix")):
        raise Bloqueado("dependencia_ausente")
    if not all(p.is_file() for p in (referencia, atlas, graficos)):
        raise Bloqueado("dependencia_ausente")
    return env, referencia, atlas, graficos


def _guardar(datos, afin, salida):
    imagen = nib.Nifti1Image(datos, afin)
    imagen.header.set_xyzt_units("mm")
    imagen.set_qform(afin, code=1)
    imagen.set_sform(afin, code=1)
    nib.save(imagen, str(salida))


def _imagen(ruta):
    try:
        img = nib.load(str(ruta))
        if len(img.shape) != 3 or min(img.shape) < 16 or np.prod(img.shape) > 64000000:
            raise ValueError
        zooms = np.asarray(img.header.get_zooms()[:3])
        if not np.isfinite(img.affine).all() or not np.isfinite(zooms).all() or np.any((zooms < .2) | (zooms > 5)):
            raise ValueError
        if abs(np.linalg.det(img.affine[:3, :3])) < .01 or img.header.get_xyzt_units()[0] != "mm":
            raise ValueError
        escalas = nib.affines.voxel_sizes(img.affine)
        campo = np.asarray(img.shape) * escalas
        if np.any(campo > 500) or np.prod(np.ceil(campo / 2) + 2) > 16000000:
            raise Bloqueado("entrada_excesiva")
        direccion = img.affine[:3, :3] / escalas
        if not np.allclose(direccion.T @ direccion, np.eye(3), atol=.05):
            raise ValueError
        q, qc = img.get_qform(coded=True)
        s, sc = img.get_sform(coded=True)
        if not (qc or sc) or (qc and sc and not np.allclose(q, s, atol=.1)):
            raise ValueError
        d = img.get_fdata(dtype=np.float32)
        if not np.isfinite(d).all() or np.count_nonzero(d > 0) < 1000 or np.ptp(d) <= 0:
            raise ValueError
        return img
    except (OSError, ValueError, nib.filebasedimages.ImageFileError):
        raise Bloqueado("imagen_invalida") from None


def _archivos_entrada(carpeta):
    if not carpeta.is_dir() or carpeta.is_symlink():
        raise Bloqueado("entrada_ausente")
    archivos = []
    tamano = 0
    for p in carpeta.rglob("*"):
        if p.is_symlink():
            raise Bloqueado("serie_ambigua")
        if p.is_file() and not p.name.startswith("."):
            archivos.append(p)
            tamano += p.stat().st_size
            if len(archivos) > 5000 or tamano > 2 * 1024 ** 3:
                raise Bloqueado("entrada_excesiva")
    if not archivos:
        raise Bloqueado("entrada_ausente")
    return sorted(archivos)


def _validar_estudio(raiz, env, limite, roles=("t1", "flair")):
    carpetas = []
    for rol in roles:
        carpeta = raiz / "entradas" / rol
        archivos = _archivos_entrada(carpeta)
        if not any(p.name.endswith((".nii", ".nii.gz")) for p in archivos):
            carpetas.append(carpeta)
    if not carpetas:
        return False
    pyh = Path(os.environ.get("SUITE_PYH", str(Path.home() / "venvs/hdlab/bin/python")))
    if not pyh.is_file():
        raise Bloqueado("dependencia_ausente")
    # Los identificadores se comparan solo en este proceso; no salen por stdout
    # ni se copian al resultado o a un archivo intermedio.
    codigo = '''
import sys
from pathlib import Path
import pydicom
try:
 grupos=[]
 for carpeta in sys.argv[1:]:
  identidades=set()
  for p in Path(carpeta).rglob('*'):
   if not p.is_file() or p.name.startswith('.') or p.suffix.lower()=='.json': continue
   d=pydicom.dcmread(p,stop_before_pixels=True,specific_tags=['StudyInstanceUID','SeriesInstanceUID','PatientID','IssuerOfPatientID'])
   estudio=str(d.get('StudyInstanceUID','')).strip(); serie=str(d.get('SeriesInstanceUID','')).strip()
   paciente=str(d.get('PatientID','')).strip(); emisor=str(d.get('IssuerOfPatientID','')).strip()
   if not estudio or not serie or not paciente: raise ValueError()
   identidades.add((estudio,serie,paciente,emisor))
  if len(identidades)!=1: raise ValueError()
  grupos.append(next(iter(identidades)))
 if len({(a[0],a[2],a[3]) for a in grupos})!=1 or len({a[1] for a in grupos})!=len(grupos): raise ValueError()
except Exception:
 sys.exit(2)
'''
    _ejecutar([pyh, "-B", "-c", codigo, *carpetas], env, limite, "estudios_incompatibles")
    return len(carpetas) == len(roles)


def _entrada(carpeta, destino, env, limite, nativo=None):
    archivos = _archivos_entrada(carpeta)
    niis = [p for p in archivos if p.name.endswith((".nii", ".nii.gz"))]
    otros = [p for p in archivos if p not in niis and p.suffix.lower() != ".json"]
    if niis and (len(niis) != 1 or otros):
        raise Bloqueado("serie_ambigua")
    if not niis:
        if any(p.suffix.lower() in (".zip", ".gz", ".bval", ".bvec") for p in archivos):
            raise Bloqueado("serie_ambigua")
        conversion = destino.parent / (destino.stem + "_conversion")
        conversion.mkdir()
        _ejecutar(["dcm2niix", "-z", "y", "-b", "n", "-ba", "y", "-m", "n",
                   "-f", "volumen", "-o", conversion, carpeta], env, limite, "conversion_fallida")
        niis = list(conversion.glob("*.nii*"))
        if len(niis) != 1:
            raise Bloqueado("serie_ambigua" if niis else "conversion_fallida")
    imagen = _imagen(niis[0])
    if nativo:
        _guardar(imagen.get_fdata(dtype=np.float32), imagen.affine, nativo)
    # Rejilla explícita de 2 mm para este borrador; sin copiar encabezados clínicos.
    remuestreada = resample_to_output(imagen, voxel_sizes=(2, 2, 2), order=1)
    _guardar(remuestreada.get_fdata(dtype=np.float32), remuestreada.affine, destino)
    return "NIfTI" if not otros else "DICOM"


def _nmi(a, b, mascara):
    a, b = np.asarray(a[mascara], float), np.asarray(b[mascara], float)
    if len(a) < 1000 or np.ptp(a) == 0 or np.ptp(b) == 0:
        return 0.0
    paso = max(1, len(a) // 200000)
    a, b = a[::paso], b[::paso]
    hist = np.histogram2d(a, b, bins=48)[0]
    p = hist / hist.sum()
    px, py = p.sum(1), p.sum(0)
    h = lambda x: float(-np.sum(x[x > 0] * np.log(x[x > 0])))
    return (h(px) + h(py) - h(p)) * 2 / max(h(px) + h(py), 1e-12)


def _control(controles, nombre, valor, criterio, aceptado):
    controles.append({"nombre": nombre, "valor": valor, "criterio": criterio,
                      "aceptado": bool(aceptado), "validacion": "Criterio operativo no validado clínicamente"})
    return bool(aceptado)


def _componente_descartado_por_lateralidad(brain, flair):
    """Mayor componente z > 2 que el filtro de lado de p8 descartaría.

    Reproduce mediana/MAD, erosión y suavizado de p8, antes de seleccionar
    un lado. Es una auditoría específica de ese filtro, no una búsqueda de
    otras lesiones ni una prueba de ausencia de multifocalidad.
    """
    a = brain.get_fdata(dtype=np.float32)
    f = flair.get_fdata(dtype=np.float32)
    zooms = brain.header.get_zooms()[:3]
    cer = ndi.distance_transform_edt(ndi.binary_fill_holes(a > 0), sampling=zooms) > 2
    i, j, k = np.ogrid[:a.shape[0], :a.shape[1], :a.shape[2]]
    x = brain.affine[0, 0] * i + brain.affine[0, 1] * j + brain.affine[0, 2] * k + brain.affine[0, 3]
    if not cer.any():
        raise Bloqueado("segmentacion_no_utilizable")
    xm = float(x[cer].mean())
    izq, der = cer & (x < xm - 5), cer & (x > xm + 5)
    if not izq.any() or not der.any():
        raise Bloqueado("segmentacion_no_utilizable")
    referencia_derecha = bool(np.median(f[der]) <= np.median(f[izq]))
    referencia = der if referencia_derecha else izq
    mediana = float(np.median(f[referencia]))
    mad = float(np.median(np.abs(f[referencia] - mediana)) * 1.4826)
    if not np.isfinite(mad) or mad <= 0:
        raise Bloqueado("segmentacion_no_utilizable")
    z = (f - mediana) / mad
    sigma = [2.0 / q for q in zooms]
    z = ndi.gaussian_filter(np.where(cer, z, 0), sigma) / np.maximum(ndi.gaussian_filter(cer.astype(np.float32), sigma), 1e-3)
    etiquetas, _ = ndi.label(cer & (z > 2))
    cuentas = np.bincount(etiquetas.ravel())
    cuentas[0] = 0
    lado_elegido = (x < xm) if referencia_derecha else (x > xm)
    dentro = np.bincount(etiquetas.ravel(), weights=lado_elegido.ravel(), minlength=len(cuentas))
    descartados = (cuentas > 0) & (dentro <= cuentas * .5)
    mayor = int(cuentas[descartados].max()) if descartados.any() else 0
    return mayor * abs(float(np.linalg.det(brain.affine[:3, :3]))) / 1000


def _validar_segmentacion(brain, flair, lesion, info, controles):
    cerebro = brain.get_fdata(dtype=np.float32) > 0
    f = flair.get_fdata(dtype=np.float32)
    l = lesion.get_fdata(dtype=np.float32)
    if l.shape != cerebro.shape or f.shape != cerebro.shape or not np.allclose(lesion.affine, brain.affine) or not np.allclose(flair.affine, brain.affine):
        raise Bloqueado("segmentacion_no_utilizable")
    if not np.isfinite(f).all() or not np.isfinite(l).all() or not np.all(np.isin(l, [0, 1])):
        raise Bloqueado("segmentacion_no_utilizable")
    l = l > 0
    vv = abs(float(np.linalg.det(brain.affine[:3, :3]))) / 1000
    volumen = float(l.sum() * vv)
    fraccion = float(l.sum() / max(cerebro.sum(), 1))
    cobertura = float(np.count_nonzero((f > 0) & cerebro) / max(cerebro.sum(), 1))
    nmi = _nmi(brain.get_fdata(dtype=np.float32), f, cerebro & (f > 0))
    candidatos = info.get("otros_componentes_ml") or []
    segundo = max([float(x) for x in candidatos], default=0.0)
    ok = _control(controles, "volumen_borrador_ml", round(volumen, 3), "1–300 mL y no más del 25 % del cerebro extraído", 1 <= volumen <= 300 and fraccion <= .25)
    ok &= _control(controles, "cobertura_FLAIR_del_cerebro", round(cobertura, 4), "Al menos 95 % con señal positiva", cobertura >= .95)
    ok &= _control(controles, "informacion_mutua_T1_FLAIR", round(nmi, 4), "NMI 2I/(H1+H2), histograma 48×48, al menos 0.05", nmi >= .05)
    ok &= _control(controles, "otro_componente_ml", round(segundo, 3), "Solo componentes del lado elegido por p8; menor que la mitad del seleccionado", segundo < volumen * .5)
    descartado = _componente_descartado_por_lateralidad(brain, flair)
    ok &= _control(controles, "componente_descartado_por_lateralidad_ml", round(descartado, 3), "Ningún componente z > 2 de al menos 1 mL excluido por el filtro de lado de p8; no evalúa multifocalidad", descartado < 1)
    ok &= _control(controles, "mascara_dentro_cerebro", bool(not np.any(l & ~cerebro)), "Toda la máscara dentro del cerebro extraído", not np.any(l & ~cerebro))
    if not ok:
        raise Bloqueado("segmentacion_no_utilizable")
    return l, cerebro


def _validar_registro(registrado, referencia, matriz, controles):
    a, b = registrado.get_fdata(dtype=np.float32), referencia.get_fdata(dtype=np.float32)
    if a.shape != b.shape or not np.allclose(registrado.affine, referencia.affine) or not np.isfinite(a).all():
        raise Bloqueado("registro_no_utilizable")
    ma, mb = a > 0, b > 0
    dice = float(2 * np.count_nonzero(ma & mb) / max(ma.sum() + mb.sum(), 1))
    m = ma & mb
    correlacion = float(np.corrcoef(a[m], b[m])[0, 1]) if m.sum() > 1000 else 0.0
    if not np.isfinite(correlacion):
        correlacion = 0.0
    escalas = np.linalg.svd(matriz[:3, :3], compute_uv=False)
    geometria = bool(np.isfinite(matriz).all() and np.linalg.det(matriz[:3, :3]) > 0 and np.all((escalas > .6) & (escalas < 1.6)))
    ok = _control(controles, "dice_cerebro_T1_MNI", round(dice, 4), "Dice de máscaras positivas al menos 0.75", dice >= .75)
    ok &= _control(controles, "correlacion_T1_MNI", round(correlacion, 4), "Pearson de intensidades en intersección cerebral al menos 0.35", correlacion >= .35)
    ok &= _control(controles, "geometria_afin", geometria, "Sin reflexión y escalas singulares entre 0.6 y 1.6", geometria)
    if not ok:
        raise Bloqueado("registro_no_utilizable")


def _solapamientos(mascara, atlas, hemisferios, afin, cerebro, bilateral=False):
    vv = abs(float(np.linalg.det(afin[:3, :3]))) / 1000
    n = int(mascara.sum())
    if not n:
        raise Bloqueado("segmentacion_no_utilizable")
    if not np.all(np.isin(atlas, [0, *range(1, 49), *range(101, 149)])):
        raise Bloqueado("registro_no_utilizable")
    cuentas = {lado: int(np.count_nonzero(mascara & (hemisferios == valor))) for lado, valor in (("izq", 1), ("der", 2))}
    if sum(cuentas.values()) < .95 * n or (not bilateral and min(cuentas.values()) > .2 * n):
        raise Bloqueado("segmentacion_no_utilizable")
    lado = "medial" if min(cuentas.values()) > .2*n else max(cuentas, key=cuentas.get)
    regiones = []
    for codigo in sorted(int(x) for x in np.unique(atlas[mascara]) if x):
        cuenta = int(np.count_nonzero(mascara & (atlas == codigo)))
        denominador = int(np.count_nonzero(cerebro & (atlas == codigo)))
        regiones.append({"atlas_codigo": codigo % 100, "nombre": NOMBRES[codigo % 100 - 1],
                         "hemisferio": "der" if codigo > 100 else "izq", "voxeles": cuenta,
                         "solapamiento_ml": round(cuenta * vv, 3),
                         "fraccion_lesion_pct": round(100 * cuenta / n, 3),
                         "fraccion_region_pct": round(100 * cuenta / max(denominador, 1), 3),
                         "voxeles_region_en_cerebro": denominador,
                         "fuente": "Harvard-Oxford cortical 25 %; atlas llevado al T1 con inversa afín FLIRT y vecino más próximo"})
    regiones.sort(key=lambda r: r["voxeles"], reverse=True)
    asignados = sum(r["voxeles"] for r in regiones)
    lesion = {"volumen_ml": round(n * vv, 3), "voxeles": n, "voxel_ml": vv,
              "hemisferios_ml": {k: round(v * vv, 3) for k, v in cuentas.items()},
              "sin_etiqueta_cortical_ml": round((n - asignados) * vv, 3),
              "sin_etiqueta_cortical_pct": round(100 * (n - asignados) / n, 3),
              "fuente": "Conteo de vóxeles de lesion.nii.gz, sobre T1 remuestreado a 2 mm; mL = vóxeles × abs(det(afín))/1000",
              "denominadores": "fraccion_lesion_pct: máscara completa; fraccion_region_pct: parcela del atlas dentro del cerebro extraído, en la rejilla T1 de análisis"}
    return lado, lesion, regiones


MAPEO = {
    "ams": ("Área motora suplementaria", {26}),
    "sensitivo": ("Giro poscentral", {17}),
    "broca": ("Frontal inferior (Broca)", {5, 6}),
    "frontal": ("Frontal dorsolateral / premotor", {4}),
    "wernicke": ("Temporal superior posterior (Wernicke)", {10}),
    "parietal_inf": ("Parietal inferior (supramarginal / angular)", {19, 20, 21}),
    "insula": ("Ínsula", {2}),
    "temporal_lat": ("Temporal lateral / anterior", {8, 9, 11, 12, 13, 14, 15, 16}),
    "occipital": ("Occipital / vía visual", {22, 23, 24, 32, 36, 40, 47, 48}),
}


def _propuestas(regiones):
    propuestas = []
    for clave, (nombre, codigos) in MAPEO.items():
        filas = [r for r in regiones if r["atlas_codigo"] in codigos]
        if not filas:
            continue
        propuestas.append({"id": clave, "nombre": nombre,
                           "atlas_codigos": sorted({r["atlas_codigo"] for r in filas}),
                           "solapamiento_ml": round(sum(r["solapamiento_ml"] for r in filas), 3),
                           "fraccion_lesion_pct": round(sum(r["fraccion_lesion_pct"] for r in filas), 3),
                           "motivo": "Correspondencia anatómica orientativa con " + ", ".join(sorted({r["nombre"] for r in filas})) + ". Confirmar región; no demuestra función ni dominancia.",
                           "fuente": "Solapamiento medido con parcelas Harvard-Oxford; correspondencia editorial con las opciones del Copiloto, no validada clínicamente"})
    return propuestas


def _dibujar_mosaico(trabajo):
    """Se ejecuta con el entorno de gráficos; sin textos de las entradas."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    trabajo = Path(trabajo)
    t1 = resample_to_output(nib.load(str(trabajo / "brain.nii.gz")), voxel_sizes=(2, 2, 2), order=1)
    flair = resample_from_to(nib.load(str(trabajo / "lesion/flair_anat.nii.gz")), t1, order=1)
    les = resample_from_to(nib.load(str(trabajo / "lesion/lesion.nii.gz")), t1, order=0).get_fdata() > 0
    a = t1.get_fdata(); f = np.where(a > 0, flair.get_fdata(), 0)
    ref = nib.as_closest_canonical(nib.load(str(trabajo / "referencia.nii.gz")))
    reg = resample_from_to(nib.load(str(trabajo / "t1_mni.nii.gz")), ref, order=1).get_fdata()
    lm = resample_from_to(nib.load(str(trabajo / "lesion_mni.nii.gz")), ref, order=0).get_fdata() > 0
    b = ref.get_fdata()

    def normalizar(d):
        positivos = d[d > 0]
        bajo, alto = np.percentile(positivos, (2, 98))
        return np.clip((d - bajo) / max(alto - bajo, 1e-6), 0, 1)

    aj, fj, bj, rj = map(normalizar, (a, f, b, reg))
    rejilla = np.indices(b.shape)
    alternar = ((rejilla[0] // 8 + rejilla[1] // 8) % 2) == 0
    tablero = np.where(alternar, bj, rj)
    fig, axes = plt.subplots(3, 4, figsize=(12, 10), facecolor="#101417")
    for fila, (imagen, mascara, matriz, titulo) in enumerate(((aj, les, t1.affine, "T1 / borrador"),
            (fj, les, t1.affine, "FLAIR / borrador"), (tablero, lm, ref.affine, "MNI / T1 afín (damero)"))):
        indices = np.flatnonzero(mascara.any(axis=(0, 1)))
        cortes = np.quantile(indices, (.1, .35, .65, .9)).astype(int)
        for columna, k in enumerate(cortes):
            ax = axes[fila, columna]
            ax.imshow(imagen[:, :, k].T, cmap="gray", origin="lower", vmin=0, vmax=1)
            overlay = np.zeros((*mascara[:, :, k].T.shape, 4))
            overlay[mascara[:, :, k].T] = (1, .25, .1, .55)
            ax.imshow(overlay, origin="lower")
            ax.set_title(f"{titulo}\nz = {(matriz @ [0, 0, k, 1])[2]:.0f} mm", color="white", fontsize=9)
            for x, y, letra in ((.03, .5, "L"), (.97, .5, "R"), (.5, .97, "A"), (.5, .03, "P")):
                ax.text(x, y, letra, transform=ax.transAxes, color="#59dbdc", ha="center", va="center", fontsize=10)
            ax.axis("off")
    fig.suptitle("BORRADOR — revisar segmentación y registro\nAxial, convención neurológica: izquierda del paciente a la izquierda", color="white", fontsize=13)
    fig.text(.5, .025, "Rojo: máscara en revisión. Fila inferior: alternancia plantilla MNI y T1 registrado. No es una delimitación quirúrgica.", color="white", ha="center", fontsize=9)
    fig.subplots_adjust(top=.86, bottom=.06, hspace=.22, wspace=.04)
    fig.savefig(trabajo / "mosaico.png", dpi=100, facecolor=fig.get_facecolor(), metadata={"Software": "Elocuente; borrador topográfico"})
    plt.close(fig)


def _tiempos_plan(resultado, inicio):
    """Mediciones del caso en la Spark, separadas de la transferencia y del visor."""
    tiempos = resultado.setdefault("tiempos", {})
    tiempos["total_s"] = round(time.perf_counter() - inicio, 4)
    fuentes = resultado["fuentes"]
    if "nnunet" in tiempos:
        red = tiempos["nnunet"]
        dispositivo = "GPU (CUDA)" if red["dispositivo"] == "cuda" else "CPU"
        frase = (f"Segmentación con nnU-Net en {dispositivo}, {red['segundos']:.2f} s con carga del modelo. "
                 f"De ese tiempo, {red['prediccion_s']:.2f} s corresponden a la predicción y su remuestreo.")
        if red["reintento_cpu"]:
            frase += " Incluye un intento fallido en GPU."
        fuentes.append(frase)
    if "registro_series_s" in tiempos:
        fuentes.append(f"Registro rígido de las series al T1 con FLIRT en CPU, {tiempos['registro_series_s']:.2f} s.")
    if "p8_con_registro_s" in tiempos:
        fuentes.append(f"Borrador FLAIR con p8 en CPU, {tiempos['p8_con_registro_s']:.2f} s incluido el registro.")
    nombres = {"synthstrip": "SynthStrip", "hdbet": "HD-BET", "fastsurfer": "FastSurfer", "bet": "BET"}
    for metodo, ejecucion in resultado.get("anatomia", {}).get("ejecucion", {}).items():
        dispositivo = "GPU (CUDA)" if ejecucion["dispositivo"] == "cuda" else "CPU"
        detalle = " Incluye un intento fallido en GPU." if ejecucion["reintento_cpu"] else ""
        fuentes.append(f"{nombres[metodo]} en {dispositivo}, {ejecucion['segundos']:.2f} s.{detalle}")
    fuentes.append(f"Procesamiento de la RM previa en la Spark, {tiempos['total_s']:.2f} s en total. "
                   "Tiempos medidos con reloj monotónico desde la lectura de las series hasta la "
                   "preparación del resultado. Se excluyen la transferencia y la revisión manual.")


def analizar_topografia(directorio, *, timeout_s=1800):
    resultado = _resultado()
    inicio = time.perf_counter()
    try:
        if not np.isfinite(timeout_s) or timeout_s <= 0:
            raise Bloqueado("tiempo_agotado")
        limite = time.monotonic() + timeout_s
        raiz = Path(directorio)
        with tempfile.TemporaryDirectory(prefix="elocuente_topografia_") as temporal:
            trabajo = Path(temporal)
            env, referencia, atlas, graficos = _entorno(trabajo)
            if __package__:
                from . import previa
            else:
                import previa
            o = previa.opciones(raiz)
            roles = ["t1"] if o["metodo"] == "registrada" else ["t1", "flair"]
            if o["metodo"].startswith("glioma_"):
                roles.extend(("t1c", "t2"))
            mismo_estudio = _validar_estudio(raiz, env, limite, roles)
            if not mismo_estudio:
                resultado["limitaciones"].append("Verifica manualmente que todas las series NIfTI sean del mismo estudio y paciente.")
            formatos = {rol: _entrada(raiz / "entradas" / rol, trabajo / f"{rol}.nii.gz", env, limite,
                        trabajo/"nativo.nii.gz" if rol == "t1" and o.get("corteza") else None) for rol in roles}
            a = previa.anatomia(trabajo, o, env, limite)
            resultado["anatomia"] = a
            resultado["fuentes"][1] = "Extracción con " + a["metodo"] + ". FLIRT rígido al T1 y afín al MNI152."
            resultado["limitaciones"].extend(a.get("avisos", []))
            brain = nib.load(str(trabajo / "brain.nii.gz"))
            volumen = float(np.count_nonzero(brain.get_fdata() > 0) * abs(np.linalg.det(brain.affine[:3, :3])) / 1000)
            if not _control(resultado["controles"], "cerebro_extraido_ml", round(volumen, 3), "Entre 150 y 2500 mL; no es una validación clínica de la extracción", 150 <= volumen <= 2500):
                raise Bloqueado("cerebro_no_utilizable")
            if o["metodo"] == "registrada":
                return previa.registrar(raiz/"entradas/anterior/1.eloc", trabajo, brain, env, limite, resultado)
            mascara = previa.segmentar(raiz, trabajo, brain, o, env, limite, resultado, roles)
            if mascara is None:
                _tiempos_plan(resultado, inicio)
                return resultado
            cerebro = brain.get_fdata() > 0
            peso = cerebro & (ndi.distance_transform_edt(~mascara, sampling=brain.header.get_zooms()[:3]) > 4)
            _guardar(peso.astype(np.uint8), brain.affine, trabajo / "peso.nii.gz")
            shutil.copyfile(referencia, trabajo / "referencia.nii.gz")
            _ejecutar(["flirt", "-in", trabajo / "brain.nii.gz", "-ref", referencia, "-inweight", trabajo / "peso.nii.gz",
                       "-out", trabajo / "t1_mni.nii.gz", "-omat", trabajo / "t1_mni.mat", "-dof", "12", "-cost", "corratio"], env, limite)
            ref = nib.load(str(referencia))
            _validar_registro(nib.load(str(trabajo / "t1_mni.nii.gz")), ref, np.loadtxt(trabajo / "t1_mni.mat"), resultado["controles"])
            _ejecutar(["convert_xfm", "-omat", trabajo / "mni_t1.mat", "-inverse", trabajo / "t1_mni.mat"], env, limite)
            ai = nib.load(str(atlas))
            ad = ai.get_fdata()
            x = nib.affines.apply_affine(ai.affine, np.indices(ai.shape).reshape(3, -1).T)[:, 0].reshape(ai.shape)
            lados = np.where(x < 0, 1, 2).astype(np.uint8)
            lateralizado = np.where((ad > 0) & (x >= 0), ad + 100, ad).astype(np.int16)
            _guardar(lateralizado, ai.affine, trabajo / "atlas_mni.nii.gz")
            _guardar(lados, ai.affine, trabajo / "hemisferios_mni.nii.gz")
            for tipo in ("atlas", "hemisferios"):
                _ejecutar(["flirt", "-in", trabajo / f"{tipo}_mni.nii.gz", "-ref", trabajo / "brain.nii.gz", "-applyxfm",
                           "-init", trabajo / "mni_t1.mat", "-interp", "nearestneighbour", "-out", trabajo / f"{tipo}_t1.nii.gz"], env, limite)
            lado, lesion, regiones = _solapamientos(mascara, nib.load(str(trabajo / "atlas_t1.nii.gz")).get_fdata(),
                nib.load(str(trabajo / "hemisferios_t1.nii.gz")).get_fdata(), brain.affine, cerebro, bilateral=resultado["origen"] != "p8")
            _ejecutar(["flirt", "-in", trabajo / "lesion/lesion.nii.gz", "-ref", referencia, "-applyxfm", "-init", trabajo / "t1_mni.mat",
                       "-interp", "nearestneighbour", "-out", trabajo / "lesion_mni.nii.gz"], env, limite)
            codigo = "import sys;sys.path.insert(0,sys.argv[1]);from topografia_lesion import _dibujar_mosaico;_dibujar_mosaico(sys.argv[2])"
            _ejecutar([graficos, "-c", codigo, Path(__file__).parent, trabajo], env, limite)
            png = (trabajo / "mosaico.png").read_bytes()
            resultado.update(estado="borrador_revision", codigo="revision_necesaria",
                mensaje="Borrador topográfico disponible. Revisa la máscara y el registro antes de confirmar cualquier región.",
                hemisferio=lado, lesion=lesion, regiones=regiones, propuestas=_propuestas(regiones),
                mosaico_png="data:image/png;base64," + base64.b64encode(png).decode("ascii"),
                orientacion="Mosaico axial en RAS, convención neurológica: izquierda del paciente a la izquierda; L/R/A/P marcados.",
                procedencia={"entradas": formatos, "rejilla_analisis_mm": [2, 2, 2], "registro": "FLIRT afín de 12 grados de libertad; lesión y margen de 4 mm excluidos del costo",
                    "atlas": "Harvard-Oxford cortical maxprob thr25 2mm", "segmentacion": resultado["metodo"]})
            if any(r["atlas_codigo"] in (7, 25, 34, 35) for r in regiones):
                resultado["limitaciones"].append("Hay solapamiento con parcelas que no distinguen mano/cara/pie o hipocampo; esas opciones no se proponen automáticamente.")
            # El modelo pertenece sólo a esta RM previa. No reutilizar fibras ni mapas de otro estudio.
            resultado["escena3d"] = exportar_escena(trabajo, previa=True, timeout=limite - time.monotonic())
            if not resultado["escena3d"]:
                resultado["limitaciones"].append("El modelo 3D no está disponible. Revisa los cortes y las imágenes originales.")
        _tiempos_plan(resultado, inicio)
        json.dumps(resultado, allow_nan=False)
    except Bloqueado as exc:
        resultado.update(codigo=exc.codigo, mensaje=MENSAJES[exc.codigo])
    except Exception:
        # Ninguna excepción, nombre de archivo, cabecera o salida de programa cruza la API.
        resultado.update(estado="bloqueado", codigo="procesamiento_fallido", mensaje=MENSAJES["procesamiento_fallido"],
                         hemisferio=None, lesion=None, regiones=[], propuestas=[], mosaico_png=None)
    if resultado["estado"] == "bloqueado":
        resultado.pop("editor", None)
        resultado.pop("escena3d", None)
    return resultado


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directorio", type=Path)
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()
    print(json.dumps(analizar_topografia(args.directorio, timeout_s=args.timeout), ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()

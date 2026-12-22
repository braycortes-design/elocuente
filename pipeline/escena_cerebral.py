#!/usr/bin/env python3
"""Exporta geometría de imágenes reales, sin registrar ni inventar capas.

Uso con el entorno de gráficos de la suite:
  python escena_cerebral.py --previa DIRECTORIO
  python escena_cerebral.py --reporte DIRECTORIO_DATOS

El único resultado de stdout es JSON. Las coordenadas conservan el marco
RAS y los milímetros del T1; no se centran ni se normalizan. La superficie
cerebral proviene de etiquetas DKT cuando están disponibles y de las
intensidades T1 en los demás casos. No es una reconstrucción pial.
"""

import argparse
import base64
import json
from pathlib import Path
import re

import nibabel as nib
import numpy as np
from scipy import ndimage as ndi
import vtk
from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

try:
    from .atlas_sujeto import NOMBRES
except ImportError:
    from atlas_sujeto import NOMBRES


MAX_VOXELES = 32_000_000
MAX_CARAS_CAPA = 300_000
MAX_CARAS_ESCENA = 900_000
MAX_PUNTOS_TRACTOS = 125_000
MAX_FIBRAS_HAZ = 250
MAX_ARCHIVO = 256 * 1024 ** 2
MAX_MAPAS = 24
MAX_TRACTOS = 16
TRACTOS = {
    "CST": "Corticoespinal", "AF": "Arqueado", "IFOF": "Frontooccipital inferior",
    "UF": "Uncinado", "UNC": "Uncinado", "SLF": "Longitudinal superior",
    "SLS": "Longitudinal superior", "CB": "Corticobulbar",
}
DOMINIOS = {"lenguaje": "lenguaje", "motor": "motor", "visual": "visual",
            "sensitivo": "sensitivo", "reposo": "reposo"}
CONTRASTES = {"verbos": "Verbos", "dedos": "Dedos", "pie": "Pie", "labios": "Labios",
              "mano": "Mano", "lengua": "Lengua", "fluencia": "Fluencia", "semantica": "Semántica",
              "semántica": "Semántica", "visual": "Visual"}
ERRORES = {
    "ruta": "Archivo ausente, enlace no permitido o ruta fuera del directorio de datos.",
    "tamano": "Se superó un límite de tamaño; la capa no se recorta ni se representa parcialmente.",
    "imagen": "Imagen 3D no válida o con coordenadas, intensidades o unidades no utilizables.",
    "rejilla": "La rejilla o el afín no coincide con el T1. Hace falta confirmar y preparar el registro antes de visualizar esta capa.",
    "malla": "No se pudo obtener una superficie finita con tamaño controlado.",
    "umbral": "Falta un umbral válido del reporte o es inferior al recorte t = 2 aplicado por p5.",
    "mascara": "La lesión no es una máscara binaria; no se ha elegido un umbral implícito.",
    "subregion": "Las etiquetas de las subregiones son desconocidas o incompatibles con la máscara de la lesión.",
    "tracto": "El haz no contiene fibras finitas compatibles con el campo de visión del T1.",
    "resumen": "El resumen no tiene una estructura utilizable para exportar la escena.",
    "fallo": "No se pudo completar esta capa; no se incluyen detalles privados del archivo.",
}


class CapaNoUtilizable(Exception):
    def __init__(self, codigo):
        self.codigo = codigo
        super().__init__(codigo)


def _b64(datos, dtype):
    return base64.b64encode(np.asarray(datos, dtype=dtype).tobytes(order="C")).decode("ascii")


def _ruta(raiz, nombre):
    if not isinstance(nombre, str) or not nombre or len(nombre) > 256 or "\\" in nombre:
        raise CapaNoUtilizable("ruta")
    p = Path(nombre)
    if p.is_absolute() or ".." in p.parts or raiz.is_symlink():
        raise CapaNoUtilizable("ruta")
    archivo = raiz / p
    if any((raiz / Path(*p.parts[:i])).is_symlink() for i in range(1, len(p.parts) + 1)):
        raise CapaNoUtilizable("ruta")
    if not archivo.is_file() or not archivo.resolve().is_relative_to(raiz.resolve()):
        raise CapaNoUtilizable("ruta")
    if archivo.stat().st_size > MAX_ARCHIVO:
        raise CapaNoUtilizable("tamano")
    return archivo


def _json(archivo):
    if archivo.stat().st_size > 2 * 1024 ** 2:
        raise CapaNoUtilizable("tamano")
    try:
        r = json.loads(archivo.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, OSError):
        raise CapaNoUtilizable("resumen") from None
    if not isinstance(r, dict):
        raise CapaNoUtilizable("resumen")
    return r


def _imagen(archivo, permitir_unidad_heredada=False):
    try:
        im = nib.load(str(archivo))
        if len(im.shape) != 3 or min(im.shape) < 3 or max(im.shape) > 512 or np.prod(im.shape) > MAX_VOXELES:
            raise CapaNoUtilizable("tamano")
        afin = im.affine
        if not np.isfinite(afin).all() or not np.allclose(afin[3], [0, 0, 0, 1]):
            raise ValueError
        escalas = nib.affines.voxel_sizes(afin)
        if np.any(escalas < .2) or np.any(escalas > 5) or np.any(np.asarray(im.shape) * escalas > 500):
            raise ValueError
        if abs(np.linalg.det(afin[:3, :3])) < .01 or np.max(np.abs(afin[:3, 3])) > 1000:
            raise ValueError
        q, qc = im.get_qform(coded=True)
        s, sc = im.get_sform(coded=True)
        if not (qc or sc) or (qc and sc and not np.allclose(q, s, atol=.1)):
            raise ValueError
        unidad = im.header.get_xyzt_units()[0]
        if unidad != "mm" and not (unidad == "unknown" and permitir_unidad_heredada):
            raise ValueError
        datos = im.get_fdata(dtype=np.float32)
        if not np.isfinite(datos).all():
            raise ValueError
        return im, datos, unidad
    except (OSError, ValueError, nib.filebasedimages.ImageFileError):
        raise CapaNoUtilizable("imagen") from None


def _misma_rejilla(im, ref):
    if im.shape != ref.shape or not np.allclose(im.affine, ref.affine, atol=1e-3, rtol=0):
        raise CapaNoUtilizable("rejilla")


def _isosuperficie(datos, umbral, afin, cerebro=False):
    """FlyingEdges en índices de vóxel, seguido del afín completo del NIfTI.

    Un borde vacío cierra también los componentes que tocan el campo de
    visión. FlyingEdges orienta hacia fuera de la región de mayor valor;
    un afín con reflexión exige invertir cada triángulo después.
    """
    if not np.isfinite(datos).all() or not np.isfinite(umbral):
        raise CapaNoUtilizable("imagen")
    if not np.any(datos > umbral):
        return None
    acolchado = np.pad(datos.astype(np.float32, copy=False), 1)
    imagen = vtk.vtkImageData()
    imagen.SetDimensions(*acolchado.shape)
    imagen.SetOrigin(-1, -1, -1)
    imagen.SetSpacing(1, 1, 1)
    imagen.GetPointData().SetScalars(numpy_to_vtk(acolchado.ravel(order="F"), deep=True))
    extractor = vtk.vtkFlyingEdges3D()
    extractor.SetInputData(imagen)
    extractor.SetValue(0, float(umbral))
    extractor.ComputeNormalsOff()
    extractor.ComputeGradientsOff()
    extractor.Update()
    malla = extractor.GetOutput()
    if cerebro:
        suave = vtk.vtkWindowedSincPolyDataFilter()
        suave.SetInputData(malla)
        suave.SetNumberOfIterations(8)
        suave.SetPassBand(.15)
        suave.BoundarySmoothingOff()
        suave.FeatureEdgeSmoothingOff()
        suave.NonManifoldSmoothingOff()
        suave.NormalizeCoordinatesOn()
        suave.Update()
        malla = suave.GetOutput()
        if malla.GetNumberOfPolys() > 90_000:
            reducir = vtk.vtkQuadricDecimation()
            reducir.SetInputData(malla)
            reducir.SetTargetReduction(1 - 90_000 / malla.GetNumberOfPolys())
            reducir.VolumePreservationOn()
            reducir.Update()
            malla = reducir.GetOutput()
    n = malla.GetNumberOfPolys()
    if not n:
        raise CapaNoUtilizable("malla")
    if n > MAX_CARAS_CAPA:
        raise CapaNoUtilizable("tamano")
    vertices = vtk_to_numpy(malla.GetPoints().GetData())
    celdas = vtk_to_numpy(malla.GetPolys().GetConnectivityArray())
    desplazamientos = vtk_to_numpy(malla.GetPolys().GetOffsetsArray())
    if celdas.size != n * 3 or not np.all(np.diff(desplazamientos) == 3):
        raise CapaNoUtilizable("malla")
    caras = celdas.reshape(-1, 3).astype(np.uint32)
    vertices = nib.affines.apply_affine(afin, vertices).astype(np.float32)
    if np.linalg.det(afin[:3, :3]) < 0:
        caras = caras[:, [0, 2, 1]]
    if not np.isfinite(vertices).all() or caras.max() >= len(vertices):
        raise CapaNoUtilizable("malla")
    return {"vertices": _b64(vertices, "<f4"), "caras": _b64(caras, "<u4"),
            "numero_vertices": len(vertices), "numero_triangulos": n,
            "limites_mm": [vertices.min(axis=0).tolist(), vertices.max(axis=0).tolist()]}


def _cerebro(datos, im):
    positivos = datos[datos > 0]
    if positivos.size < 1000 or np.ptp(positivos) <= 0:
        raise CapaNoUtilizable("imagen")
    # El percentil mantiene una regla reproducible frente a escalas T1 y a la
    # exportación de 8 bits de p5. No rellena surcos ni elige una superficie pial.
    umbral = float(np.percentile(positivos, 20))
    suavizado = ndi.gaussian_filter(datos, .55 / nib.affines.voxel_sizes(im.affine), mode="constant")
    malla = _isosuperficie(suavizado, umbral, im.affine, cerebro=True)
    if malla is None:
        raise CapaNoUtilizable("malla")
    return {"id": "cerebro", "tipo": "cerebro", "nombre": "Superficie T1",
            "fuente": "T1 desprovisto de cráneo; isosuperficie del percentil 20 de intensidades positivas, suavizado gaussiano de 0.55 mm, FlyingEdges, alisado sinc de 8 iteraciones y reducción cuadrática a unos 90000 triángulos. Visualización de intensidad, no superficie pial validada.",
            "umbral": umbral, "borrador": True,
            "alineacion": "Afín completo del T1 aplicado a cada vértice, sin centrar ni normalizar coordenadas.", **malla}


def _volumen_capa(raiz, archivo, ref, tipo, capa_id, nombre, umbral, heredadas=False, borrador=False, simulada=False):
    im, d, unidad = _imagen(_ruta(raiz, archivo), heredadas)
    _misma_rejilla(im, ref)
    if tipo == "lesion" and not np.all(np.isin(d, [0, 1])):
        raise CapaNoUtilizable("mascara")
    mascara = d > umbral
    malla = _isosuperficie(mascara.astype(np.float32), .5, im.affine)
    if malla is None:
        return None
    componentes = int(ndi.label(mascara)[1])
    fuente = ("Máscara de lesión aportada en el directorio de trabajo" if tipo == "lesion" else
              "Mapa de reposo exportado por p5" if tipo == "reposo" else "Mapa t de contraste exportado por p5")
    fuente += "; valor estrictamente mayor que el umbral indicado. FlyingEdges sobre máscara binaria a 0.5, sin alisado, reducción ni eliminación de componentes."
    if simulada:
        fuente = "LESIÓN SIMULADA PARA DEMOSTRACIÓN. " + fuente
    if unidad == "unknown":
        fuente += " El encabezado no declara unidad; hereda los milímetros del T1 únicamente después de comprobar igual rejilla y afín."
    return {"id": capa_id, "tipo": tipo, "nombre": nombre, "fuente": fuente,
            "umbral": float(umbral), "borrador": bool(borrador), "simulada": bool(simulada),
            "voxeles_sobre_umbral": int(mascara.sum()), "componentes_voxel": componentes,
            "alineacion": "Misma forma y afín que el T1, tolerancia de afín 0.001 mm; sin remuestreo.", **malla}


def _tracto(archivo, ref, capa_id, nombre, presupuesto):
    if archivo.suffix.lower() != ".tck" or presupuesto < 2:
        raise CapaNoUtilizable("tamano")
    try:
        tck = nib.streamlines.load(str(archivo), lazy_load=True)
        if not isinstance(tck, nib.streamlines.TckFile) or not np.allclose(tck.tractogram.affine_to_rasmm, np.eye(4)):
            raise CapaNoUtilizable("tracto")
        rng = np.random.default_rng(0)
        muestra = []
        total_fibras = total_puntos = 0
        inversa = np.linalg.inv(ref.affine)
        for i, fibra in enumerate(tck.tractogram.streamlines):
            puntos = np.asarray(fibra, dtype=np.float32)
            total_fibras += 1
            total_puntos += len(puntos)
            if total_fibras > 100_000 or total_puntos > 8_000_000 or len(puntos) > 20_000:
                raise CapaNoUtilizable("tamano")
            if puntos.ndim != 2 or puntos.shape[1] != 3 or len(puntos) < 2 or not np.isfinite(puntos).all():
                raise CapaNoUtilizable("tracto")
            indices = nib.affines.apply_affine(inversa, puntos)
            if np.any(indices < -1) or np.any(indices > np.asarray(ref.shape) + 0):
                raise CapaNoUtilizable("tracto")
            if i < MAX_FIBRAS_HAZ:
                muestra.append((i, puntos.copy()))
            else:
                j = int(rng.integers(0, i + 1))
                if j < MAX_FIBRAS_HAZ:
                    muestra[j] = (i, puntos.copy())
        if not muestra:
            raise CapaNoUtilizable("tracto")
        muestra.sort(key=lambda x: x[0])
        conservadas, usados = [], 0
        for _, fibra in muestra:
            if usados + len(fibra) <= presupuesto:
                conservadas.append(fibra)
                usados += len(fibra)
        if not conservadas:
            raise CapaNoUtilizable("tamano")
        vertices = np.concatenate(conservadas)
        capa = {"id": capa_id, "tipo": "tracto", "nombre": nombre,
                "fuente": "Fibras TCK reales exportadas por p3/p5 en RAS mm del T1. Muestreo determinista con semilla 0, máximo 250 fibras por haz y presupuesto total de 125000 puntos; se conservan las coordenadas y todos los puntos de cada fibra elegida.",
                "alineacion": "Marco T1 declarado por p3/p5; todas las fibras comprobadas dentro del campo de visión T1 con margen de un vóxel. TCK no permite verificar por sí solo el registro anatómico.",
                "vertices": _b64(vertices, "<f4"), "longitudes": _b64([len(x) for x in conservadas], "<u4"),
                "numero_vertices": len(vertices), "fibras_originales": total_fibras,
                "fibras_mostradas": len(conservadas), "muestreo": len(conservadas) != total_fibras,
                "limites_mm": [vertices.min(axis=0).tolist(), vertices.max(axis=0).tolist()]}
        return capa, usados
    except CapaNoUtilizable:
        raise
    except Exception:
        raise CapaNoUtilizable("tracto") from None


def _parcelas(raiz, ref):
    """Parcelas completas de referencia, ordenadas por solapamiento en mL."""
    atlas_im, atlas, _ = _imagen(_ruta(raiz, "atlas_t1.nii.gz"))
    lesion_im, lesion, _ = _imagen(_ruta(raiz, "lesion/lesion.nii.gz"), permitir_unidad_heredada=True)
    _misma_rejilla(atlas_im, ref)
    _misma_rejilla(lesion_im, ref)
    if not np.all(np.isin(lesion, [0, 1])):
        raise CapaNoUtilizable("mascara")
    if not np.all(np.isin(atlas, [0, *range(1, 49), *range(101, 149)])) or not np.any(atlas > 100):
        # El atlas de topografía tiene hemisferios codificados antes de su
        # registro al T1. No se infiere el lado usando x nativa del paciente.
        raise CapaNoUtilizable("imagen")
    codigos, cuentas = np.unique(atlas[lesion > .5], return_counts=True)
    orden = sorted(((int(c), int(n)) for c, n in zip(codigos, cuentas) if c > 0), key=lambda par: (-par[1], par[0]))[:6]
    vv = abs(float(np.linalg.det(ref.affine[:3, :3]))) / 1000
    capas = []
    for codigo, n in orden:
        malla = _isosuperficie((atlas == codigo).astype(np.float32), .5, ref.affine)
        if malla is None:
            continue
        lado = "der" if codigo > 100 else "izq"
        base = codigo % 100
        capas.append({"id": f"parcela_{lado}_{base}", "tipo": "parcela", "codigo": base, "lado": lado,
                      "nombre": NOMBRES[base - 1] + (" derecho" if lado == "der" else " izquierdo"),
                      "fuente": "Parcela completa Harvard-Oxford cortical maxprob thr25 2mm, registrada al T1 por el proceso de topografía; referencia anatómica poblacional, no activación funcional ni parcelación individual validada. Selección por solapamiento de vóxeles con la máscara.",
                      "solapamiento_ml": n * vv, "voxeles_solapamiento": n, "borrador": True,
                      "alineacion": "Misma forma y afín que el T1; hemisferio codificado en MNI antes de llevar el atlas al T1.", **malla})
    return capas


EXTRACCIONES = {"synthstrip": "SynthStrip v1", "hdbet": "HD-BET", "bet": "FSL BET"}
ORIGENES = {
    "p8": "Borrador por hiperintensidad FLAIR (p8)",
    "manual": "Máscara manual",
    "editada": "Máscara editada",
    "brats": "Borrador multimodal BraTS",
    "registrada": "Máscara registrada",
}
SUBREGIONES = {1: "FLAIR periférico", 2: "Núcleo sin realce", 3: "Realce", 4: "Cavidad de resección"}


def _superficie(raiz, ref, t1, avisos):
    info = {}
    if (raiz / "anatomia.json").exists():
        try:
            info = _json(_ruta(raiz, "anatomia.json"))
        except CapaNoUtilizable:
            avisos.append("Se omitieron los metadatos de extracción cerebral porque no se pudieron verificar.")
    if info.get("superficie") == "fastsurfer":
        try:
            im, etiquetas, _ = _imagen(_ruta(raiz, "corteza.nii.gz"))
            _misma_rejilla(im, ref)
            corteza = (etiquetas >= 1000) & (etiquetas < 3000)
            if (not np.all((etiquetas == 0) | corteza) or not np.all(etiquetas == np.round(etiquetas))
                    or not np.any(corteza & (etiquetas < 2000)) or not np.any(etiquetas >= 2000)):
                raise CapaNoUtilizable("imagen")
            malla = _isosuperficie(corteza.astype(np.float32), .5, ref.affine, cerebro=True)
            if malla is None:
                raise CapaNoUtilizable("malla")
            avisos.append("Se muestra la corteza segmentada con FastSurferCNN. Revisa los bordes y el registro en los cortes del T1.")
            capa = {"id": "cerebro", "tipo": "cerebro", "nombre": "Corteza individual · DKT",
                    "fuente": "FastSurferCNN VINN sobre el T1. Superficie de la unión de etiquetas corticales DKT de ambos hemisferios. FlyingEdges a 0.5, alisado sinc de 8 iteraciones y reducción a unos 90 000 triángulos. No equivale a la superficie pial de recon-all.",
                    "alineacion": "Etiquetas DKT llevadas al T1 de análisis por vecino más próximo en coordenadas de escáner.",
                    "umbral": .5, "borrador": True, **malla}
        except CapaNoUtilizable as exc:
            avisos.append("Corteza de FastSurfer omitida. " + ERRORES[exc.codigo])
            capa = _cerebro(t1, ref)
    else:
        capa = _cerebro(t1, ref)
    if capa["nombre"] == "Superficie T1":
        avisos.append("La superficie se calculó a partir de la intensidad T1. No es una reconstrucción pial o cortical validada.")
    metodo = info.get("metodo")
    if isinstance(metodo, str) and metodo in EXTRACCIONES:
        capa["fuente"] += " Extracción cerebral del T1 con " + EXTRACCIONES[metodo] + "."
    dice = info.get("dice_synthstrip_hdbet")
    if type(dice) in (float, int) and 0 <= dice <= 1:
        capa["fuente"] += (f" Dice SynthStrip / HD-BET de {dice:.3f}, calculado como el doble del número de vóxeles "
                           "comunes dividido por la suma de los tamaños de ambas máscaras. Mide concordancia, no exactitud.")
    return capa


def _lesion_previa(raiz, ref):
    metodo = "p8"
    if (raiz / "lesion/origen.json").exists():
        metodo = _json(_ruta(raiz, "lesion/origen.json")).get("metodo")
    if not isinstance(metodo, str) or metodo not in ORIGENES:
        raise CapaNoUtilizable("resumen")
    capa = _volumen_capa(raiz, "lesion/lesion.nii.gz", ref, "lesion", "lesion",
                         ORIGENES[metodo], .5, heredadas=True, borrador=True)
    if capa is not None:
        capa["metodo"] = metodo
        capa["fuente"] = ORIGENES[metodo] + ". " + capa["fuente"]
    return capa


def _subregiones(raiz, ref, metodo):
    nombres = dict(SUBREGIONES)
    if metodo == "brats":
        indicacion = _json(_ruta(raiz, "lesion/lesion.json")).get("indicacion")
        if indicacion == "glioma_adulto_previo":
            # Los códigos 1 y 2 del modelo BAMF y el reto BraTS 2021 difieren.
            # No traducir esos dos valores a edema o núcleo sin verificarlo.
            nombres = {1: "Zona 1 · BAMF", 2: "Zona 2 · BAMF", 3: "Componente con realce"}
        elif indicacion != "glioma_adulto_tratado":
            raise CapaNoUtilizable("subregion")
    im, etiquetas, _ = _imagen(_ruta(raiz, "lesion/subregiones.nii.gz"), permitir_unidad_heredada=True)
    _misma_rejilla(im, ref)
    lesion_im, lesion, _ = _imagen(_ruta(raiz, "lesion/lesion.nii.gz"), permitir_unidad_heredada=True)
    _misma_rejilla(lesion_im, ref)
    # La cavidad postoperatoria se exporta por separado y no forma parte del
    # volumen de la lesión ni de los solapamientos del plan.
    if (not np.all(np.isin(etiquetas, [0, *nombres]))
            or np.any(np.isin(etiquetas, [1, 2, 3]) & (lesion != 1))
            or np.any((etiquetas == 4) & (lesion != 0))):
        raise CapaNoUtilizable("subregion")
    vv = abs(np.linalg.det(ref.affine[:3, :3])) / 1000
    for codigo, nombre in nombres.items():
        voxeles = etiquetas == codigo
        if not voxeles.any():
            continue
        malla = _isosuperficie(voxeles.astype(np.float32), .5, im.affine)
        if malla is None:
            continue
        yield {"id": f"subregion_{codigo}", "tipo": "subregion", "codigo": codigo,
               "nombre": nombre, "borrador": True, "volumen_ml": float(voxeles.sum() * vv),
               "fuente": f"{ORIGENES[metodo]}. Etiqueta {codigo} de subregiones.nii.gz. Volumen calculado por número de vóxeles de esta etiqueta × volumen del vóxel del T1 de análisis / 1000. Requiere revisión.",
               "alineacion": "Misma rejilla y afín que el T1. " + ("La cavidad queda fuera de la máscara de lesión."
                             if codigo == 4 else "Subregión limitada a la máscara."), **malla}


def exportar_escena(directorio, modo="reporte"):
    """Devuelve solo geometría y metadatos de procedencia no identificativos."""
    resultado = {"version": 1, "espacio": "T1-RAS-mm", "capas": [], "avisos": [
        "Borrador de visualización para revisión humana; no permite inferir función, infiltración ni márgenes quirúrgicos.",
    ]}
    vtk.vtkObject.GlobalWarningDisplayOff()
    raiz = Path(directorio)
    total_caras = 0

    def agregar(capa, etiqueta):
        nonlocal total_caras
        if capa is None:
            resultado["avisos"].append(etiqueta + ": no hay vóxeles por encima del umbral; no se genera geometría.")
            return
        n = capa.get("numero_triangulos", 0)
        if total_caras + n > MAX_CARAS_ESCENA:
            raise CapaNoUtilizable("tamano")
        total_caras += n
        resultado["capas"].append(capa)

    def intentar(etiqueta, funcion):
        try:
            agregar(funcion(), etiqueta)
        except CapaNoUtilizable as exc:
            resultado["avisos"].append(etiqueta + ": " + ERRORES[exc.codigo])
        except Exception:
            resultado["avisos"].append(etiqueta + ": " + ERRORES["fallo"])

    try:
        if modo not in ("previa", "reporte"):
            raise CapaNoUtilizable("resumen")
        resumen = _json(_ruta(raiz, "resumen.json")) if modo == "reporte" else {}
        ref, t1, unidad = _imagen(_ruta(raiz, resumen.get("anat", "anat.nii.gz") if modo == "reporte" else "brain.nii.gz"), modo == "reporte")
        if unidad == "unknown":
            resultado["avisos"].append("El T1 de p5 no conserva la unidad del encabezado. Se usan los milímetros del afín de la suite; es necesario comprobar esta procedencia antes de utilizar datos de otra fuente.")
        agregar(_superficie(raiz, ref, t1, resultado["avisos"]), "Cerebro")
        if modo == "previa":
            intentar("Lesión", lambda: _lesion_previa(raiz, ref))
            metodo = next((c.get("metodo") for c in resultado["capas"] if c["tipo"] == "lesion"), None)
            if metodo and (raiz / "lesion/subregiones.nii.gz").exists():
                try:
                    for capa in _subregiones(raiz, ref, metodo):
                        agregar(capa, "Subregión")
                except CapaNoUtilizable as exc:
                    resultado["avisos"].append("Subregiones omitidas. " + ERRORES[exc.codigo])
            if (raiz / "atlas_t1.nii.gz").exists() or (raiz / "atlas_t1.nii.gz").is_symlink():
                try:
                    for parcela in _parcelas(raiz, ref):
                        agregar(parcela, "Parcela")
                    resultado["avisos"].append("Hasta seis parcelas anatómicas completas, ordenadas por mL de solapamiento con la máscara. Representan un atlas registrado; no son activaciones ni prueban función.")
                except CapaNoUtilizable as exc:
                    resultado["avisos"].append("Parcelas: " + ERRORES[exc.codigo])
                except Exception:
                    resultado["avisos"].append("Parcelas: " + ERRORES["fallo"])
            if metodo == "p8":
                resultado["avisos"].append("La máscara FLAIR es el borrador de p8. Puede omitir focos o elegir un lado incorrecto.")
            resultado["avisos"].append("Confirma la máscara en las imágenes originales. Esta vista previa no incluye activaciones ni tractos adquiridos.")
        else:
            bisturi = resumen.get("bisturi")
            if isinstance(bisturi, dict) and bisturi.get("lesion"):
                def lesion_reporte():
                    bi = _json(_ruta(raiz, bisturi.get("archivo", "bisturi.json")))
                    l = bi.get("lesion")
                    if not isinstance(l, dict):
                        raise CapaNoUtilizable("resumen")
                    simulada = bool(l.get("simulada", bi.get("simulada", False)))
                    nombre = "Lesión simulada — demostración" if simulada else "Lesión — revisión requerida"
                    previa = not simulada and bisturi.get("origen") == "previa_registrada_revisada"
                    if previa:
                        nombre = "Máscara previa registrada y revisada"
                    capa = _volumen_capa(raiz, l.get("archivo"), ref, "lesion", "lesion", nombre, .5,
                                          heredadas=True, borrador=not previa and bool(bisturi.get("borrador", True)),
                                          simulada=simulada)
                    if previa and capa:
                        capa["metodo"] = "previa_registrada_revisada"
                        capa["fuente"] = ("Máscara de la RM previa registrada al T1 del estudio actual y revisada por el operador. "
                                          "Superficie de la máscara binaria a 0.5, sin eliminar componentes.")
                    return capa
                intentar("Lesión", lesion_reporte)
            mapas = resumen.get("mapas", [])
            if not isinstance(mapas, list) or len(mapas) > MAX_MAPAS:
                resultado["avisos"].append("Mapas: " + ERRORES["tamano"])
                mapas = []
            for i, mapa in enumerate(mapas):
                def funcional(i=i, mapa=mapa):
                    if not isinstance(mapa, dict):
                        raise CapaNoUtilizable("resumen")
                    u = mapa.get("umbral")
                    u = resumen.get("umbral") if u is None else u
                    if isinstance(u, bool) or not isinstance(u, (float, int)) or not np.isfinite(u) or u < 2:
                        raise CapaNoUtilizable("umbral")
                    reposo = mapa.get("fuente") == "reposo"
                    dominio = DOMINIOS.get(mapa.get("dominio"), "sin dominio especificado")
                    nombre = CONTRASTES.get(str(mapa.get("nombre", "")).strip().lower(), f"Contraste {i + 1} · {dominio}")
                    if reposo:
                        nombre = f"Reposo {i + 1} · {dominio}"
                    return _volumen_capa(raiz, mapa.get("archivo"), ref, "reposo" if reposo else "fmri",
                                         f"reposo_{i}" if reposo else f"fmri_{i}", nombre, u, heredadas=True)
                intentar(f"Mapa {i + 1}", funcional)
            tractos = resumen.get("tractos", [])
            if not isinstance(tractos, list) or len(tractos) > MAX_TRACTOS:
                resultado["avisos"].append("Tractos: " + ERRORES["tamano"])
                tractos = []
            puntos = 0
            for i, tracto in enumerate(tractos):
                def fibras(i=i, tracto=tracto):
                    nonlocal puntos
                    if not isinstance(tracto, dict):
                        raise CapaNoUtilizable("resumen")
                    clave = tracto.get("clave", "")
                    m = re.fullmatch(r"(CST|AF|IFOF|UF|UNC|SLF|SLS|CB)_(izq|der)", clave) if isinstance(clave, str) else None
                    capa_id = clave if m else f"tracto_{i}"
                    nombre = f"{TRACTOS[m[1]]} {'izquierdo' if m[2] == 'izq' else 'derecho'}" if m else f"Haz {i + 1}"
                    # Reparto del presupuesto entre los haces restantes; las fibras
                    # seleccionadas nunca se recortan ni se interpolan.
                    presupuesto = (MAX_PUNTOS_TRACTOS - puntos) // (len(tractos) - i)
                    capa, n = _tracto(_ruta(raiz, tracto.get("archivo")), ref, capa_id, nombre, presupuesto)
                    puntos += n
                    return capa
                intentar(f"Haz {i + 1}", fibras)
            if tractos:
                resultado["avisos"].append("La ubicación TCK procede del registro de p3/p5; la comprobación del campo de visión no valida ese registro. La ausencia de fibras representadas no demuestra ausencia anatómica del haz.")
        if any(c.get("simulada") for c in resultado["capas"]):
            resultado["avisos"].append("Hay una lesión simulada para demostración; no corresponde a una lesión observada.")
        json.dumps(resultado, allow_nan=False)
    except CapaNoUtilizable as exc:
        resultado["avisos"].append("Escena: " + ERRORES[exc.codigo])
    except Exception:
        resultado["avisos"].append("Escena: " + ERRORES["fallo"])
    return resultado


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--previa", type=Path)
    grupo.add_argument("--reporte", type=Path)
    args = parser.parse_args()
    resultado = exportar_escena(args.previa or args.reporte, "previa" if args.previa else "reporte")
    print(json.dumps(resultado, ensure_ascii=False, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Escena reproducible del demo público ds000114 con una lesión simulada.

Uso: ~/venvs/dipy/bin/python -B herramientas/demo_escena.py --salida /tmp/escena-demo.json

Lee demo/reporte/datos y opcionalmente las etiquetas verificadas de sub-07. Materializa una copia temporal del T1, los mapas y
los tractos públicos; la lesión se crea con p6_bisturi.simular_lesion. El módulo
escena_cerebral.py se ejecuta con el Python de hippunfold24. No consulta servidores.
"""

import argparse
import base64
from collections import Counter
from datetime import datetime
import importlib.util
import os
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import nibabel as nib
import numpy as np
from scipy.ndimage import binary_fill_holes, label
from dipy.tracking.utils import density_map


RAIZ = Path(__file__).resolve().parents[1]
PUBLICO = RAIZ / "demo" / "reporte" / "datos"
PYTHON_ESCENA = Path.home() / "miniconda" / "envs" / "hippunfold24" / "bin" / "python"
NOTA = (
    "Demostración con datos públicos de OpenNeuro ds000114, sujeto 07. "
    "La anatomía, las activaciones y los tractos proceden del demo público; "
    "la lesión es SIMULADA con p6_bisturi.simular_lesion y no corresponde a una lesión real. "
    "La escena sirve para probar el visor, no para planificar una intervención."
)


def incorporar_corteza_publica(destino, archivo):
    """Sólo se admite la segmentación comprobada del voluntario público."""
    sys.path.insert(0, str(RAIZ))
    from pipeline.suite import etiquetas_en_anatomia
    base = Path(os.environ.get("SUITE_DEMO_BIDS", Path.home() / "datos/ds000114"))
    t1 = base/"sub-07/ses-test/anat/sub-07_ses-test_T1w.nii.gz"
    def verificar(imagen, esperado):
        contenido = imagen.affine.tobytes() + np.asanyarray(imagen.dataobj).tobytes()
        if hashlib.sha256(contenido).hexdigest() != esperado:
            raise ValueError("La corteza debe corresponder a la segmentación DKT verificada de ds000114.")
    verificar(nib.load(t1), "bf636ce00918916445a0f5cda0bd2bb9d7000682cedbfdf0d56fcbfe5d9aa915")
    etiquetas = nib.load(archivo)
    verificar(etiquetas, "0a35cd2751ab0e6ca7cfad9634802f0e5eb6fffb87765245a2db09aea0ab7932")
    cortical = etiquetas_en_anatomia(t1, destino/"anat.nii.gz", etiquetas)
    nib.save(cortical, destino/"corteza.nii.gz")
    (destino/"anatomia.json").write_text(json.dumps({"metodo":"synthstrip", "superficie":"fastsurfer",
                                                     "version":1, "avisos":[]}))


def modulo_bisturi():
    """Importa la función existente sin ejecutar la CLI ni modificar el pipeline."""
    carpeta = str(RAIZ / "pipeline")
    sys.path.insert(0, carpeta)
    try:
        spec = importlib.util.spec_from_file_location("bisturi_demo", RAIZ / "pipeline" / "p6_bisturi.py")
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo
    finally:
        sys.path.remove(carpeta)


def copiar_entrada(nombre, destino):
    """Materializa exclusivamente un nombre simple referido por el demo público."""
    if not isinstance(nombre, str) or Path(nombre).name != nombre or nombre in ("", ".", ".."):
        raise ValueError("Nombre de entrada del demo no válido")
    origen = PUBLICO / nombre
    salida = destino / nombre
    if origen.is_file():
        shutil.copy2(origen, salida)
    else:
        codificada = PUBLICO / (nombre + ".b64.txt")
        if not codificada.is_file():
            raise FileNotFoundError(f"Falta una entrada pública del demo: {nombre}")
        # El repositorio conserva estos datos públicos como texto base64.
        contenido = b"".join(codificada.read_bytes().split())
        salida.write_bytes(base64.b64decode(contenido, validate=True))
    return salida


def preparar_fuente(destino):
    """Construye datos/ en una carpeta temporal nueva y devuelve su ruta.

    La máscara de parénquima aquí es sólo un soporte geométrico de la simulación:
    componente mayor del T1 de demostración no nulo, con sus huecos rellenados.
    No se presenta como una segmentación de tejido validada.
    """
    destino = Path(destino).resolve()
    if destino == RAIZ or RAIZ in destino.parents:
        raise ValueError("La fuente del demo debe quedar fuera del repositorio")
    destino.mkdir(parents=True, exist_ok=False)
    resumen = json.loads((PUBLICO / "resumen.json").read_text())
    nombres = [resumen["anat"]]
    nombres += [mapa["archivo"] for mapa in resumen.get("mapas", [])]
    nombres += [haz["archivo"] for haz in resumen.get("tractos", [])]
    for nombre in dict.fromkeys(nombres):
        copiar_entrada(nombre, destino)

    bisturi = modulo_bisturi()
    ref = nib.load(destino / resumen["anat"])
    if len(ref.shape) != 3:
        raise ValueError("El T1 del demo debe ser tridimensional")
    anat = np.asanyarray(ref.dataobj)
    componentes, cantidad = label(np.isfinite(anat) & (anat > 0))
    if not cantidad:
        raise ValueError("El T1 del demo está vacío")
    principal = np.argmax(np.bincount(componentes.ravel())[1:]) + 1
    parenquima = binary_fill_holes(componentes == principal)
    del componentes, anat
    zooms = ref.header.get_zooms()[:3]
    estructuras = []
    fuentes = []
    for mapa in resumen.get("mapas", []):
        imagen = nib.load(destino / mapa["archivo"])
        valores = bisturi.a_rejilla(np.asanyarray(imagen.dataobj).astype(np.float32), imagen.affine, ref)
        umbral = float(mapa.get("umbral", resumen["umbral"]))
        mascara = np.isfinite(valores) & (valores > umbral)
        if not mascara.any():
            raise ValueError(f"El mapa público no tiene activación sobre su umbral: {mapa['archivo']}")
        estructuras.append({
            "id": "fmri_" + mapa["archivo"].split(".")[0], "tipo": "corteza",
            "dominio": mapa.get("dominio", "motor"), "mascara": mascara,
        })
        mapa["umbral"] = umbral
        mapa.setdefault("fuente", "tarea")
        fuentes.append({"archivo": mapa["archivo"], "umbral": umbral, "voxeles": int(mascara.sum())})
    if not estructuras:
        raise ValueError("El demo necesita al menos un mapa para situar la lesión simulada")

    tractos = []
    for haz in resumen.get("tractos", []):
        fibras = nib.streamlines.load(destino / haz["archivo"]).tractogram.streamlines
        # TCK se interpreta en coordenadas RAS+ mm. La ocupación se calcula en el
        # afín del T1; no se mueve ni se modifica ninguna trayectoria original.
        ocupacion = density_map(fibras, ref.affine, ref.shape) > 0
        if not ocupacion.any():
            raise ValueError(f"Haz público vacío en la rejilla del T1: {haz['archivo']}")
        estructuras.append({"id": haz["clave"], "tipo": "haz", "dominio": "tracto", "mascara": ocupacion})
        tractos.append({"archivo": haz["archivo"], "fibras": len(fibras), "voxeles_ocupados": int(ocupacion.sum())})

    lesion = bisturi.simular_lesion(estructuras, parenquima, ref, zooms)
    if lesion.shape != ref.shape or not lesion.any():
        raise ValueError("La lesión simulada no coincide con el T1 o está vacía")
    archivo_lesion = destino / "lesion.nii.gz"
    nib.save(nib.Nifti1Image(lesion.astype(np.uint8), ref.affine), archivo_lesion)
    _, componentes_lesion = label(lesion)
    volumen_ml = float(lesion.sum()) * float(np.prod(zooms)) / 1000
    centro_mm = bisturi.mundo(ref, np.argwhere(lesion).mean(axis=0))
    info_lesion = {
        "archivo": archivo_lesion.name, "simulada": True,
        "vol_ml": round(volumen_ml, 4), "componentes": int(componentes_lesion),
        "centro_mm": centro_mm, "puntos": bisturi.superficie_mm(lesion, ref),
        "origen": "pipeline/p6_bisturi.py:simular_lesion",
    }
    procedencia = {
        "dataset": "OpenNeuro ds000114", "sujeto_publico": "sub-07", "entradas": "demo/reporte/datos",
        "lesion": "Esfera de radio 9 mm situada por p6_bisturi.simular_lesion y recortada por la máscara de apoyo; no es una lesión real.",
        "mascara_simulacion": "Componente conexo mayor del T1 no nulo, con huecos rellenados; sólo para la simulación.",
        "ocupacion_tractos": "dipy.tracking.utils.density_map en la rejilla y el afín del T1 público.",
        "volumen_lesion": "Número de vóxeles de la máscara simulada por volumen del vóxel del T1, dividido por 1000.",
        "centro_lesion": "Promedio de índices de la máscara transformado por el afín del T1; redondeo de p6_bisturi.mundo.",
        "unidades": "Afín y tamaño de vóxel del reporte legado p5 interpretados en mm; su cabecera anatómica no declara unidades.",
        "activaciones": fuentes, "tractos": tractos,
    }
    (destino / "bisturi.json").write_text(json.dumps({
        "demo": True, "simulada": True, "nota_demo": NOTA, "lesion": info_lesion,
        "procedencia_demo": procedencia,
    }, ensure_ascii=False, separators=(",", ":")))
    resumen.update({
        "demo": True, "nota_demo": NOTA, "caso": "Demo público ds000114 · lesión simulada",
        "bisturi": {"archivo": "bisturi.json", "lesion": True, "simulada": True,
                    "borrador": False, "centro_mm": centro_mm},
        "inicio_mm": centro_mm, "procedencia_demo": procedencia,
    })
    (destino / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2))
    return destino


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--salida", required=True, type=Path, help="JSON de escena fuera del repositorio; por ejemplo /tmp/escena-demo.json")
    parser.add_argument("--python-escena", type=Path, default=PYTHON_ESCENA, help="Python del entorno que ejecuta escena_cerebral.py")
    parser.add_argument("--conservar-fuente", action="store_true", help="Conserva y anuncia la carpeta temporal para revisar el visor")
    args = parser.parse_args()
    salida = args.salida.expanduser().resolve()
    if salida == RAIZ or RAIZ in salida.parents:
        parser.error("La salida de la demostración debe quedar fuera del repositorio")
    python_escena = args.python_escena.expanduser()
    exportador = RAIZ / "pipeline" / "escena_cerebral.py"
    if not python_escena.is_file() or not exportador.is_file():
        parser.error("No están disponibles el Python de escena o pipeline/escena_cerebral.py")
    with tempfile.TemporaryDirectory(prefix="elocuente-demo-escena-", delete=not args.conservar_fuente) as temporal:
        fuente = preparar_fuente(Path(temporal) / "datos")
        if os.getenv("ELOCUENTE_DKT_DEMO"):
            incorporar_corteza_publica(fuente, os.environ["ELOCUENTE_DKT_DEMO"])
        if args.conservar_fuente:
            print(f"Fuente temporal del demo: {fuente}", file=sys.stderr)
        proceso = subprocess.run(
            [str(python_escena), "-B", str(exportador), "--reporte", str(fuente)],
            check=True, capture_output=True, text=True,
        )
        if proceso.stderr:
            print(proceso.stderr.rstrip(), file=sys.stderr)
        escena = json.loads(proceso.stdout)
        if not isinstance(escena, dict):
            raise ValueError("El exportador no devolvió un objeto JSON de escena")
        resumen = json.loads((fuente / "resumen.json").read_text())
        capas = escena.get("capas", [])
        esperadas = Counter({"cerebro": 1, "lesion": 1, "fmri": len(resumen["mapas"]), "tracto": len(resumen["tractos"])})
        if not isinstance(capas, list) or Counter(c.get("tipo") for c in capas if isinstance(c, dict)) != esperadas:
            raise ValueError("La escena del demo quedó incompleta: se requieren cerebro, lesión, todos los mapas y todos los tractos")
        if not all(c.get("simulada") is True for c in capas if c["tipo"] == "lesion"):
            raise ValueError("El exportador no identificó explícitamente la lesión como simulada")
        if os.getenv("ELOCUENTE_DKT_DEMO") and not any("DKT" in c["nombre"] for c in capas):
            raise ValueError("El visor no pudo representar la corteza de ds000114.")
        escena["demo"] = True
        escena["nota_demo"] = NOTA
        escena["procedencia_demo"] = resumen["procedencia_demo"]
        salida.parent.mkdir(parents=True, exist_ok=True)
        if salida.exists():
            respaldo = salida.with_name(salida.name + ".bak_demo_escena_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
            shutil.copy2(salida, respaldo)
        salida.write_text(json.dumps(escena, ensure_ascii=False, separators=(",", ":")))
        print(json.dumps({"salida": str(salida), "demo": True, "lesion_simulada": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()

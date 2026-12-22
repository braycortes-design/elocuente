"""Puente entre los análisis de DIPY y el intérprete de visualización con VTK."""
import json
import os
from pathlib import Path
import subprocess


def exportar_escena(directorio, *, previa=False, timeout=80):
    programa = Path(__file__).with_name("escena_cerebral.py")
    python = Path(os.environ.get("SUITE_PYA", str(Path.home() / "miniconda/envs/hippunfold24/bin/python")))
    # Únicamente directorios elegidos por el proceso local. Nunca aceptar rutas del cliente.
    modo = "--previa" if previa else "--reporte"
    try:
        proceso = subprocess.run(
            [python, "-B", programa, modo, Path(directorio)], timeout=max(1, min(timeout, 80)),
            env=dict(os.environ, OMP_NUM_THREADS="2", VTK_SMP_MAX_THREADS="4"),
            check=True, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE)
        escena = json.loads(proceso.stdout)
        if (escena.get("version") == 1 and escena.get("espacio") == "T1-RAS-mm"
                and any(c.get("tipo") == "cerebro" for c in escena.get("capas", []))):
            json.dumps(escena, allow_nan=False)
            return escena
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, AttributeError):
        pass
    return None


def escena_del_reporte(carpeta):
    carpeta = Path(carpeta)
    try:
        archivo = carpeta / "estado.json"
        if carpeta.is_symlink() or archivo.is_symlink() or not archivo.is_file():
            return None
        estado = json.loads(archivo.read_text())
        if estado.get("estado") != "listo":
            return None
        datos = carpeta / "reporte" / "datos"
        if datos.resolve() != carpeta.resolve() / "reporte" / "datos" or not datos.is_dir():
            return None
        return exportar_escena(datos)
    except (OSError, ValueError, AttributeError, RuntimeError):
        return None

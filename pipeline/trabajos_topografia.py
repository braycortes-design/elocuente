"""Cola de borradores anatómicos sin BOLD. La respuesta de revisión vive sólo en memoria."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import queue
import re
import secrets
import subprocess
import tempfile
import threading
import time

PYTHON = Path.home() / "venvs" / "dipy" / "bin" / "python"
PROGRAMA = Path(__file__).with_name("topografia_lesion.py")
TIEMPO = 1800
MAX_BYTES = 2 * 1024**3


@dataclass
class Trabajo:
    carpeta: tempfile.TemporaryDirectory
    resultado: dict = field(default_factory=lambda: {"estado": "recibiendo"})
    bytes: int = 0
    actualizado: float = field(default_factory=time.monotonic)
    mutex: threading.Lock = field(default_factory=threading.Lock)


def procesar(ruta):
    try:
        resultado = subprocess.run([PYTHON, "-B", PROGRAMA, ruta], timeout=TIEMPO + 90,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        datos = json.loads(resultado.stdout)
        if isinstance(datos, dict) and datos.get("estado") in ("bloqueado", "borrador_revision", "dibujo_manual", "registro_revision"):
            return datos
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {"estado": "bloqueado", "mensaje": "No se pudo completar el análisis anatómico. Revisa las series."}


class Trabajos:
    def __init__(self, raiz, ejecutar=procesar):
        self.raiz = Path(raiz)
        self.raiz.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.trabajos = {}
        self.ejecutar = ejecutar
        self.cola = queue.Queue()
        self.mutex = threading.Lock()
        threading.Thread(target=self._procesar, daemon=True).start()
        threading.Thread(target=self._depurar, daemon=True).start()

    def _depurar(self):
        while True:
            time.sleep(60)
            with self.mutex:
                for clave, t in list(self.trabajos.items()):
                    if time.monotonic() - t.actualizado <= TIEMPO or not t.mutex.acquire(False):
                        continue
                    try:
                        if t.resultado["estado"] not in ("en_cola", "procesando"):
                            del self.trabajos[clave]
                            t.carpeta.cleanup()
                    finally:
                        t.mutex.release()

    def _procesar(self):
        while True:
            t = self.cola.get()
            with t.mutex:
                t.resultado = {"estado": "procesando"}
            try:
                datos = self.ejecutar(t.carpeta.name)
            except Exception:
                datos = {"estado": "bloqueado", "mensaje": "Análisis interrumpido."}
            finally:
                t.carpeta.cleanup()
            with t.mutex:
                t.resultado, t.actualizado = datos, time.monotonic()
            self.cola.task_done()

    def atender(self, peticion):
        def error(mensaje, codigo=400):
            peticion.close_connection = True
            return peticion.json_({"error": mensaje}, codigo)

        ruta, metodo = peticion.path, peticion.command
        if metodo == "POST" and peticion.headers.get("Content-Length", "0") != "0":
            return error("No se esperaba contenido.")
        with self.mutex:
            if ruta == "/api/topografias" and metodo == "POST":
                if len(self.trabajos) >= 12:
                    return error("Ya hay varias revisiones pendientes. Inténtalo más tarde.", 429)
                clave = secrets.token_hex(8)
                self.trabajos[clave] = Trabajo(tempfile.TemporaryDirectory(dir=self.raiz, prefix="atlas-"))
                return peticion.json_({"id": clave})
            partes = re.fullmatch(r"/api/topografias/([a-f0-9]{16})/(.+)", ruta)
            t = self.trabajos.get(partes[1]) if partes else None
        if t is None:
            return error("La revisión no existe o ha caducado.", 404)
        accion = partes[2]
        with t.mutex:
            if metodo == "GET" and accion == "estado":
                t.actualizado = time.monotonic()
                return peticion.json_(t.resultado)
            if t.resultado["estado"] != "recibiendo":
                return error("El análisis ya se inició.", 409)
            entradas = Path(t.carpeta.name) / "entradas"
            if metodo == "POST" and accion == "analizar":
                roles = ["t1", "anterior" if (entradas / "anterior/1.eloc").exists() else "flair"]
                if not all((entradas / r).is_dir() and any((entradas / r).glob("[0-9]*")) for r in roles):
                    return error("Se necesitan T1 3D y FLAIR 3D.")
                t.resultado = {"estado": "en_cola"}
                self.cola.put(t)
                return peticion.json_({"ok": True})
            archivo = re.fullmatch(r"archivos/(t1|flair|t2|t1c)/([0-9]{1,9}\.(?:nii(?:\.gz)?|dcm))", accion)
            especiales = {"archivos/opciones/1.json": 2048, "archivos/correccion/1.bin": 16_000_000,
                          "archivos/anterior/1.eloc": 46_000_000}
            if accion in especiales:
                archivo = accion.split("/")
            if metodo != "PUT" or not archivo:
                return error("Serie o archivo no admitido.")
            valor = peticion.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,10}", valor) or not 0 < int(valor) <= min(MAX_BYTES - t.bytes, especiales.get(accion, MAX_BYTES)):
                return error("Revisa el tamaño de las series.", 413)
            destino = entradas / archivo[1] / archivo[2]
            destino.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if destino.exists():
                return error("Archivo repetido.", 409)
            faltan = int(valor)
            # El socket TLS ya limita cada espera. Limitar también la duración acumulada
            # para que los envíos parciales no bloqueen la depuración de los temporales.
            limite = time.monotonic() + 600
            with tempfile.TemporaryDirectory(dir=t.carpeta.name) as parcial:
                ruta = Path(parcial) / "envio"
                with ruta.open("wb") as temporal:
                    while faltan:
                        if time.monotonic() >= limite:
                            return error("Tiempo de envío agotado.", 408)
                        b = peticion.rfile.read1(min(faltan, 1 << 20))
                        if not b:
                            return error("Envío incompleto.")
                        temporal.write(b)
                        faltan -= len(b)
                os.replace(ruta, destino)
            t.actualizado = time.monotonic()
            t.bytes += int(valor)
            return peticion.json_({"ok": True})

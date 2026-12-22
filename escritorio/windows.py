"""Genera el paquete para Windows (x64 y ARM). Instrucciones en LEEME.md.

python3 -B escritorio/windows.py HERRAMIENTAS ENTREGA [certificado.pem]
Va sin firma de editor: Windows mostrará el aviso de SmartScreen la primera vez.
"""
import hashlib
import subprocess
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from tempfile import mkdtemp

import cairosvg
from PIL import Image

from mac import ID, VERSION, llenar
from preparar import RAIZ, WEB

HUELLAS = {
    "x64": "995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3",
    "arm64": "5d12016a128e277d8f765daccd6102ceae349f526b6f77879fb7b75fe8a55e94",
}


def icono(destino):
    simbolo = (WEB / "marca/favicon.svg").read_text()
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
      <rect width="256" height="256" rx="46" fill="#172226"/>
      {simbolo.replace("<svg ", '<svg x="8" y="8" width="240" height="240" ', 1)}
    </svg>"""
    with Image.open(BytesIO(cairosvg.svg2png(bytestring=svg.encode()))) as icon:
        icon.save(destino, format="ICO", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])


def construir(herramientas, salida, certificado=None):
    if salida == RAIZ or RAIZ in salida.parents:
        raise ValueError("La entrega debe quedar fuera del repositorio")
    for arch, esperado in HUELLAS.items():
        archivo = herramientas / f"electron-v{VERSION}-win32-{arch}.zip"
        if hashlib.sha256(archivo.read_bytes()).hexdigest() != esperado:
            raise ValueError(f"Integridad incorrecta de {archivo.name}")
    salida.mkdir(parents=True, exist_ok=False)
    etapa = Path(mkdtemp(prefix="elocuente-win-"))
    llenar(etapa, certificado)
    ico = etapa / "Elocuente.ico"
    icono(ico)
    subprocess.run([herramientas / "node_modules/.bin/electron-packager", etapa / "app", "Elocuente",
                    "--platform=win32", "--arch=x64,arm64", "--no-prune",
                    "--electron-version=" + VERSION, "--electron-zip-dir=" + str(herramientas),
                    "--app-bundle-id=" + ID, "--icon=" + str(ico),
                    "--win32metadata.CompanyName=RadCortex", "--win32metadata.ProductName=Elocuente",
                    "--win32metadata.FileDescription=Elocuente",
                    "--tmpdir=" + str(etapa / "tmp"), "--out=" + str(etapa / "dist")], check=True)
    sumas = []
    for arch, nombre in [("x64", "Windows"), ("arm64", "Windows-ARM")]:
        carpeta = etapa / "dist" / ("Elocuente-win32-" + arch)
        assert (carpeta / "Elocuente.exe").read_bytes()[:2] == b"MZ"
        assert (carpeta / "resources/app.asar").is_file()
        (carpeta / "LICENSE-FreeSurfer.txt").write_bytes((WEB / "FreeSurfer.txt").read_bytes())
        carpeta = carpeta.rename(carpeta.with_name("Elocuente" if arch == "x64" else "Elocuente-ARM"))
        destino = salida / f"Elocuente-{nombre}.zip"
        subprocess.run(["zip", "-qr", "-2", destino, carpeta.name], cwd=carpeta.parent, check=True)
        with zipfile.ZipFile(destino) as archivo:
            assert archivo.testzip() is None
        sumas.append(hashlib.sha256(destino.read_bytes()).hexdigest() + "  " + destino.name)
    (salida / "SHA256SUMS.txt").write_text("\n".join(sumas) + "\n")


if __name__ == "__main__":
    construir(*(Path(a).resolve() for a in sys.argv[1:]))

"""Genera los dos paquetes para Mac. Instrucciones en LEEME.md; Windows se arma con windows.py."""
import hashlib
import plistlib
import subprocess
import sys
from pathlib import Path
from io import BytesIO
from tempfile import mkdtemp
import zipfile

import cairosvg
from PIL import Image

from preparar import RAIZ, WEB, preparar

VERSION = "45.8.2"
# SHASUMS256.txt de la publicación de Electron para esta versión.
HUELLAS = {
    "arm64": "4b70082b29acbb746d1a0d4f20290ca7f988f2c07a29a2082b2b3b88bac79b1e",
    "x64": "5f24b6b10fdc4c40ca1ff4927cc4f7f29a3743f63230a4970d10c282f5b8ab2f",
}
ID = "com.radcortex.elocuente"


def icono(destino):
    # El símbolo vectorial original de Elocuente sobre la base del icono del Dock.
    simbolo = (WEB / "marca/favicon.svg").read_text()
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
      <defs><linearGradient id="f" x2="0" y2="1">
        <stop stop-color="#233337"/><stop offset="1" stop-color="#0d1114"/>
      </linearGradient></defs>
      <rect x="100" y="100" width="824" height="824" rx="185" fill="url(#f)" stroke="#3a464b" stroke-width="3"/>
      {simbolo.replace("<svg ", '<svg x="116" y="116" width="792" height="792" ', 1)}
    </svg>"""
    with Image.open(BytesIO(cairosvg.svg2png(bytestring=svg.encode()))) as icon:
        icon.save(destino, format="ICNS")


def llenar(etapa, certificado=None):
    """La misma app para Mac y Windows: páginas, ejemplo 3D público y certificado del servidor personal."""
    print("Preparación en", etapa, flush=True)
    preparar(etapa)
    # Generar únicamente a partir de la demostración pública incluida en el repositorio.
    subprocess.run([Path.home() / "venvs/dipy/bin/python", "-B", RAIZ / "herramientas/demo_escena.py",
                    "--salida", etapa / "app" / "demo3d.json"], check=True)
    if certificado:
        import re
        pem = certificado.read_bytes().strip()
        if not re.fullmatch(rb"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----", pem):
            raise ValueError("Sólo se admite un certificado público")
        (etapa / "app" / "servidor.pem").write_bytes(pem + b"\n")


def construir(herramientas, firmador, salida, certificado=None):
    if salida == RAIZ or RAIZ in salida.parents:
        raise ValueError("La entrega debe quedar fuera del repositorio")
    for arch, esperado in HUELLAS.items():
        archivo = herramientas / f"electron-v{VERSION}-darwin-{arch}.zip"
        if hashlib.sha256(archivo.read_bytes()).hexdigest() != esperado:
            raise ValueError(f"Integridad incorrecta de {archivo.name}")
    salida.mkdir(parents=True, exist_ok=False)
    etapa = Path(mkdtemp(prefix="elocuente-build-"))
    llenar(etapa, certificado)
    icns = etapa / "Elocuente.icns"
    icono(icns)
    subprocess.run([herramientas / "node_modules/.bin/electron-packager", etapa / "app", "Elocuente",
                    "--platform=darwin", "--arch=arm64,x64", "--no-prune",
                    "--electron-version=" + VERSION, "--electron-zip-dir=" + str(herramientas),
                    "--app-bundle-id=" + ID, "--app-category-type=public.app-category.education",
                    "--icon=" + str(icns), "--tmpdir=" + str(etapa / "tmp"), "--out=" + str(etapa / "dist")], check=True)
    sumas = []
    for arch, modelo in [("arm64", "Apple-Silicon"), ("x64", "Intel")]:
        carpeta = etapa / "dist" / ("Elocuente-darwin-" + arch)
        app = carpeta / "Elocuente.app"
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        assert info["CFBundleIdentifier"] == ID and info["CFBundleExecutable"] == "Elocuente"
        assert (app / "Contents/Resources" / info["CFBundleIconFile"]).read_bytes() == icns.read_bytes()
        assert (app / "Contents/Resources/app.asar").is_file()
        subprocess.run([firmador, "sign", "--timestamp-url", "none", app], check=True)
        destino = salida / ("Elocuente-" + modelo + ".zip")
        (carpeta / "LICENSE-FreeSurfer.txt").write_bytes((WEB / "FreeSurfer.txt").read_bytes())
        # Conservar los enlaces relativos de los frameworks y el modo ejecutable.
        subprocess.run(["zip", "-qry", "-2", destino, "Elocuente.app",
                        *(p.name for p in carpeta.glob("LICENSE*") if p.is_file())], cwd=carpeta, check=True)
        with zipfile.ZipFile(destino) as archivo:
            assert archivo.testzip() is None
            assert archivo.getinfo("Elocuente.app/Contents/MacOS/Elocuente").external_attr >> 16 & 0o111
        sumas.append(hashlib.sha256(destino.read_bytes()).hexdigest() + "  " + destino.name)
    (salida / "SHA256SUMS.txt").write_text("\n".join(sumas) + "\n")


if __name__ == "__main__":
    construir(*(Path(a).resolve() for a in sys.argv[1:]))

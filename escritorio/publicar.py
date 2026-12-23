"""Publica en la Spark la versión actual de la app para que los equipos vinculados la bajen con «Actualizar».

    python3 -B escritorio/publicar.py HERRAMIENTAS "Qué cambió, en una frase"

Usa el número de escritorio/package.json, que debe ser mayor al publicado. Arma lo mismo que mac.py y windows.py, sin
Electron, y lo firma con la clave del certificado que esas apps ya traen. Corre antes pruebas/correr_todo.sh.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent / "pipeline"))
PREFIJO = "elocuente-paquete-1\n"  # igual que en paquetes.cjs


def cargador():
    return int(re.search(r"^const CARGADOR = (\d+);", (AQUI / "paquetes.cjs").read_text(), re.M)[1])


def firmar(datos, privada):
    """La ficha de una versión: los datos como texto y su firma ECDSA."""
    texto = json.dumps(datos, ensure_ascii=False, sort_keys=True)
    firma = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(privada)], input=(PREFIJO + texto).encode(),
                           stdout=subprocess.PIPE, check=True).stdout
    return json.dumps({"datos": texto, "firma": base64.b64encode(firma).decode()}, ensure_ascii=False)


def numero(v):
    return tuple(map(int, v.split(".")))


def publicada(destino):
    try:
        return json.loads(json.loads((destino / "version.json").read_text())["datos"])["version"]
    except OSError:
        return None


def dejar(paquete, version, notas, destino, privada):
    """Copia el paquete y al final cambia la ficha, para que nadie vea una versión a medias."""
    anterior = publicada(destino)
    if anterior and numero(version) <= numero(anterior):
        raise SystemExit(f"Ya está publicada la {anterior}. Sube el número en escritorio/package.json.")
    if not notas.strip():
        raise SystemExit("Falta decir qué cambió.")
    destino.mkdir(mode=0o700, parents=True, exist_ok=True)
    contenido = paquete.read_bytes()
    ficha = firmar({"version": version, "sha256": hashlib.sha256(contenido).hexdigest(), "bytes": len(contenido),
                    "cargador": cargador(), "notas": notas.strip(), "fecha": date.today().isoformat()}, privada)
    for nombre, datos in ((f"elocuente-{version}.asar", contenido), ("version.json", ficha.encode())):
        nuevo = destino / (nombre + ".nuevo")
        nuevo.write_bytes(datos)
        os.replace(nuevo, destino / nombre)
    # La anterior se queda por si alguien la estaba bajando.
    for viejo in destino.glob("elocuente-*.asar"):
        if viejo.stem.split("-")[1] not in (version, anterior):
            viejo.unlink()


def main(herramientas, notas):
    from mac import llenar
    from servidor_personal import DIRECTORIO, VERSIONES
    version = json.loads((AQUI / "package.json").read_text())["version"]
    anterior = publicada(VERSIONES)
    if anterior and numero(version) <= numero(anterior):
        raise SystemExit(f"Ya está publicada la {anterior}. Sube el número en escritorio/package.json.")
    etapa = Path(mkdtemp(prefix="elocuente-publicar-"))
    llenar(etapa, DIRECTORIO / "servidor.pem")
    paquete = etapa / "paquete.asar"
    subprocess.run([Path(herramientas) / "node_modules/.bin/asar", "pack", etapa / "app", paquete], check=True)
    dejar(paquete, version, notas, VERSIONES, DIRECTORIO / "privada.pem")
    shutil.rmtree(etapa)
    print(f"Publicada la {version} ({(VERSIONES / f'elocuente-{version}.asar').stat().st_size / 1e6:.0f} MB). En cada equipo vinculado aparece «Actualizar».")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])

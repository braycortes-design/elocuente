"""Arma giro.webp con los cuadros PNG (RGBA) que deja escena.py giro288.

  python giro_webp.py CARPETA_CUADROS SALIDA.webp

Toma uno de cada dos cuadros (144, una vuelta en 12 s a 12 por segundo), recorta al cerebro y deja el
fondo transparente. El vidrio se compone sobre el fondo oscuro de la marca y sólo la silueta lleva alfa,
así el archivo pesa unos 5 MB y el cerebro se ve igual en el tema claro y en el oscuro de GitHub.
"""
import glob
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

CAJA, ANCHO, FONDO = (196, 44, 1128, 720), 680, (10, 15, 18, 255)


def main(carpeta, salida):
    cuadros = []
    for f in sorted(glob.glob(os.path.join(carpeta, "c_*.png")))[::2]:
        im = Image.open(f).convert("RGBA").crop(CAJA)
        im = im.resize((ANCHO, round(im.height * ANCHO / im.width)), Image.LANCZOS)
        a = np.asarray(im)[..., 3]
        sil = Image.fromarray(((a > 6) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
        c = Image.new("RGBA", im.size, FONDO); c.alpha_composite(im); c.putalpha(sil)
        cuadros.append(c)
    cuadros[0].save(salida, save_all=True, append_images=cuadros[1:], duration=83, loop=0, quality=55, alpha_quality=40, method=6)
    print(salida, f"{os.path.getsize(salida) / 1e6:.1f} MB", len(cuadros), "cuadros")


if __name__ == "__main__":
    main(*sys.argv[1:3])

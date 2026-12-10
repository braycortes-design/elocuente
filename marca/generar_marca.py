#!/usr/bin/env python3
"""Genera el logo de Elocuente (SVG). La «e» es un fascículo arqueado: un haz de fibras que une dos nodos
de lenguaje (naranja, como el mapa de lenguaje del reporte) rodeando la cisura de Silvio (la barra).
El texto se convierte a trazos con fontTools desde la Atkinson Hyperlegible Next de la app, así el SVG no
depende de fuentes instaladas."""
import base64, io, math, os, re
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.varLib.instancer import instantiateVariableFont

AQUI = os.path.dirname(os.path.abspath(__file__))
CSS = os.path.join(AQUI, "..", "app", "fuentes", "atkinson.css")
PALETAS = {"oscuro": {"haz": "#4fb3b8", "barra": "#e4e8ea", "nodo": "#f0a23c", "texto": "#e4e8ea", "fondo": "#101417"},
           "claro": {"haz": "#2f6f73", "barra": "#1f2320", "nodo": "#c06f0e", "texto": "#1f2320", "fondo": "#f3f1ec"}}

# ---- geometría de la marca (caja 64 × 64)
C, R = (32.0, 32.0), 20.0
A = (C[0] + R, C[1])                                   # nodo frontal: donde la barra tocaría el ojo de la e
ang = math.radians(42)
B = (C[0] + R * math.cos(ang), C[1] + R * math.sin(ang))  # nodo temporal: la salida de la e
RADIOS = (18.4, 20.4, 22.6)                           # tres fibras por los mismos dos nodos: se juntan en los extremos


def haz(paleta, ancho=2.2, clase=""):
    out = []
    for i, r in enumerate(RADIOS):
        out.append(f'<path class="m-fibra{clase}" style="--i:{i}" d="M{A[0]:.2f} {A[1]:.2f} A{r} {r} 0 1 0 {B[0]:.2f} {B[1]:.2f}" '
                   f'fill="none" stroke="{paleta["haz"]}" stroke-width="{ancho}" stroke-linecap="round"/>')
    return "\n  ".join(out)


def marca(paleta, simple=False):
    barra = (f'<path class="m-barra" d="M18 32 H42" stroke="{paleta["barra"]}" stroke-width="4" stroke-linecap="round"/>' if not simple else
             f'<path class="m-barra" d="M15 32 H40" stroke="{paleta["barra"]}" stroke-width="6.5" stroke-linecap="round"/>')
    fibras = (f'<path class="m-fibra" d="M{A[0]:.2f} {A[1]:.2f} A{R} {R} 0 1 0 {B[0]:.2f} {B[1]:.2f}" fill="none" '
              f'stroke="{paleta["haz"]}" stroke-width="7" stroke-linecap="round"/>') if simple else haz(paleta)
    nodos = "".join(f'<circle class="m-nodo" cx="{x:.2f}" cy="{y:.2f}" r="{6.2 if simple else 4.4}" fill="{paleta["nodo"]}" '
                    f'stroke="{paleta["fondo"]}" stroke-width="{0 if simple else 1.6}"/>' for x, y in (A, B))
    return f"{barra}\n  {fibras}\n  {nodos}"


def fuente(peso):
    css = open(CSS).read()
    b64 = re.search(r"base64,([A-Za-z0-9+/=]+)\)", css).group(1)
    f = TTFont(io.BytesIO(base64.b64decode(b64)))
    if "fvar" in f:
        f = instantiateVariableFont(f, {"wght": peso})
    return f


def palabra(texto, f, alto_x, x0, base):
    """Trazos SVG del texto; escala para que la x mida alto_x."""
    gs, cmap, hmtx = f.getGlyphSet(), f.getBestCmap(), f["hmtx"]
    xh = getattr(f["OS/2"], "sxHeight", 0) or 500
    s = alto_x / xh
    x, partes = x0, []
    for ch in texto:
        g = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, (s, 0, 0, -s, x, base)))
        partes.append(pen.getCommands())
        x += hmtx[g][0] * s
    return " ".join(partes), x


def svg(cuerpo, ancho, alto, titulo="Elocuente", extra=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho:.1f} {alto:.1f}" role="img" aria-label="{titulo}">\n'
            f'  <title>{titulo}</title>{extra}\n  {cuerpo}\n</svg>\n')


def main():
    f = fuente(620)
    for nombre, p in PALETAS.items():
        open(os.path.join(AQUI, f"marca_{nombre}.svg"), "w").write(svg(marca(p), 64, 64))
        d, fin = palabra("elocuente", f, 21.0, 74, 42.5)
        lock = f'{marca(p)}\n  <path d="{d}" fill="{p["texto"]}"/>'
        open(os.path.join(AQUI, f"logo_{nombre}.svg"), "w").write(svg(lock, fin + 6, 64))
    # favicon: trazo único, más grueso, legible a 16 px
    open(os.path.join(AQUI, "favicon.svg"), "w").write(svg(marca(PALETAS["oscuro"], simple=True), 64, 64))
    # versión animada (carga): las fibras se dibujan de un nodo al otro y luego se encienden los nodos
    anim = """
  <style>
    .m-fibra { stroke-dasharray: 120; stroke-dashoffset: 120; animation: trazar 1.6s cubic-bezier(.5,0,.2,1) infinite; animation-delay: calc(var(--i) * .12s); }
    .m-nodo { transform-box: fill-box; transform-origin: center; animation: latir 1.6s ease-out infinite; }
    .m-barra { opacity: .9; }
    @keyframes trazar { 0% { stroke-dashoffset: 120; } 55%, 80% { stroke-dashoffset: 0; } 100% { stroke-dashoffset: -120; } }
    @keyframes latir { 0%, 45% { transform: scale(.6); opacity: .5; } 60% { transform: scale(1.15); opacity: 1; } 80%, 100% { transform: scale(1); opacity: 1; } }
    @media (prefers-reduced-motion: reduce) { .m-fibra, .m-nodo { animation: none; stroke-dashoffset: 0; } }
  </style>"""
    open(os.path.join(AQUI, "marca_animada.svg"), "w").write(svg(marca(PALETAS["oscuro"]), 64, 64, extra=anim))
    print("ok", sorted(x for x in os.listdir(AQUI) if x.endswith(".svg")))


if __name__ == "__main__":
    main()


def inline():
    """Marca con colores de variables CSS, para incrustarla en las páginas (sigue al tema)."""
    p = {"haz": "var(--marca-haz)", "barra": "var(--marca-barra)", "nodo": "var(--marca-nodo)", "fondo": "var(--marca-anillo)"}
    return f'<svg class="marca" viewBox="0 0 64 64" aria-hidden="true">{marca(p)}</svg>'.replace("\n  ", "")


if __name__ == "__main__" and os.environ.get("INLINE"):
    s = inline()
    js = ("// Generado por marca/generar_marca.py: la «e» de Elocuente es un fascículo arqueado entre dos nodos de lenguaje.\n"
          f"window.MARCA_SVG = {s!r};\n"
          "document.querySelectorAll('[data-marca]').forEach((el) => el.insertAdjacentHTML('afterbegin', window.MARCA_SVG));\n")
    open(os.path.join(AQUI, "..", "app", "marca.js"), "w").write(js)
    print(s)

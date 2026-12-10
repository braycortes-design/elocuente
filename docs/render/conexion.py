"""Cómo se conectan las piezas, como SVG animado (un pulso por TR de 2.5 s).

  python conexion.py SALIDA_ES.svg SALIDA_EN.svg
"""
import sys

FONDO, TINTA, TENUE, LINEA, NODO, BORDE = "#0a0f12", "#dfe6e9", "#7d8a90", "#33434b", "#11191d", "#2a3a42"
TEAL, AMBAR = "#2fa3ae", "#d9822a"
FUENTE = "'Atkinson Hyperlegible Next','Atkinson Hyperlegible',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
TR = 2.5

TXT = {
    "es": dict(cuarto="Cuarto de control", red="Red del hospital", mr=("Resonador", "Philips 1.5 T o 3 T"),
               caja=("Caja de trigger", "H11L1 y Pico"), con=("Consola", "laptop sin internet"),
               bore=("Pantalla", "en el bore"), srv=("Servidor de análisis", "Linux, puerto 8790"),
               rep=("Reporte web", "NiiVue 3D"), pacs=("PACS", "series 9100 y 9101"),
               ttl="pulso TTL", usb="tecla USB", hdmi="monitor extendido", dicom="DICOM del estudio",
               ev="events.tsv", tr="un pulso cada TR"),
    "en": dict(cuarto="Control room", red="Hospital network", mr=("Scanner", "Philips 1.5 T or 3 T"),
               caja=("Trigger box", "H11L1 and Pico"), con=("Console", "offline laptop"),
               bore=("Screen", "in the bore"), srv=("Analysis server", "Linux, port 8790"),
               rep=("Web report", "NiiVue 3D"), pacs=("PACS", "series 9100 and 9101"),
               ttl="TTL pulse", usb="USB keystroke", hdmi="extended monitor", dicom="study DICOM",
               ev="events.tsv", tr="one pulse every TR"),
}

W, H = 1200, 470
NODOS = {  # centro x, centro y, ancho
    "mr": (130, 140, 190), "caja": (420, 140, 180), "con": (700, 140, 190), "bore": (1010, 140, 170),
    "srv": (700, 365, 220), "rep": (1010, 320, 170), "pacs": (1010, 410, 170),
}
ALTO = 64


def nodo(k, t, salida=False):
    x, y, w = NODOS[k]; titulo, sub = t
    borde = BORDE   # el único acento es el pulso
    s = f'<rect x="{x - w / 2}" y="{y - ALTO / 2}" width="{w}" height="{ALTO}" rx="10" fill="{NODO}" stroke="{borde}" stroke-width="1"/>'
    s += f'<text x="{x}" y="{y - 4}" text-anchor="middle" font-size="17" fill="{TINTA}">{titulo}</text>'
    s += f'<text x="{x}" y="{y + 18}" text-anchor="middle" font-size="13" fill="{TENUE}">{sub}</text>'
    return s


def borde_der(k): x, y, w = NODOS[k]; return x + w / 2, y
def borde_izq(k): x, y, w = NODOS[k]; return x - w / 2, y


def etiqueta(x, y, t, ancla="middle"):
    return f'<text x="{x}" y="{y}" text-anchor="{ancla}" font-size="13" fill="{TENUE}">{t}</text>'


def svg(lang):
    t = TXT[lang]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FUENTE}">',
         f'<rect width="{W}" height="{H}" fill="{FONDO}"/>',
         '<defs><filter id="brillo" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter></defs>']
    # zonas: una banda tenue para cada lugar, con su nombre arriba a la izquierda
    o.append(f'<rect x="20" y="50" width="{W - 40}" height="170" rx="14" fill="#0d1519"/>')
    o.append(f'<rect x="20" y="250" width="{W - 40}" height="200" rx="14" fill="#0d1519"/>')
    o.append(f'<text x="40" y="38" font-size="14" fill="{TENUE}" letter-spacing="0.4">{t["cuarto"]}</text>')
    o.append(f'<text x="40" y="243" font-size="14" fill="{TENUE}" letter-spacing="0.4">{t["red"]}</text>')

    # líneas finas
    def linea(d, color=LINEA, ancho=1.2, extra=""):
        o.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{ancho}" stroke-linecap="round" {extra}/>')

    def flecha(x, y, dx=1):
        o.append(f'<path d="M{x - 7 * dx},{y - 4.5} L{x},{y} L{x - 7 * dx},{y + 4.5}" fill="none" stroke="{TENUE}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>')

    (a1, b1), (a2, b2) = borde_der("mr"), borde_izq("caja"); ttl = f"M{a1},{b1} L{a2},{b2}"
    (c1, d1), (c2, d2) = borde_der("caja"), borde_izq("con"); usb = f"M{c1},{d1} L{c2},{d2}"
    (e1, f1), (e2, f2) = borde_der("con"), borde_izq("bore")
    for d in (ttl, usb, f"M{e1},{f1} L{e2},{f2}"): linea(d)
    flecha(a2 - 2, b2); flecha(c2 - 2, d2); flecha(e2 - 2, f2)
    o.append(etiqueta((a1 + a2) / 2, b1 - 12, t["ttl"])); o.append(etiqueta((c1 + c2) / 2, d1 - 12, t["usb"]))
    o.append(etiqueta((e1 + e2) / 2, f1 - 12, t["hdmi"]))

    # resonador al servidor (DICOM) y consola al servidor (events.tsv)
    mx, my, _ = NODOS["mr"]; sx, sy, sw = NODOS["srv"]
    dic = f"M{mx},{my + ALTO / 2} L{mx},{sy - 12} Q{mx},{sy} {mx + 12},{sy} L{sx - sw / 2},{sy}"
    linea(dic); flecha(sx - sw / 2 - 2, sy); o.append(etiqueta(mx + 24, sy - 10, t["dicom"], "start"))
    cx, cy, _ = NODOS["con"]
    linea(f"M{cx},{cy + ALTO / 2} L{cx},{sy - ALTO / 2}")
    o.append(f'<path d="M{cx - 4.5},{sy - ALTO / 2 - 9} L{cx},{sy - ALTO / 2 - 2} L{cx + 4.5},{sy - ALTO / 2 - 9}" fill="none" stroke="{TENUE}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>')
    o.append(etiqueta(cx + 12, (cy + sy) / 2 + 4, t["ev"], "start"))

    # servidor a las salidas
    for k in ("rep", "pacs"):
        x, y, w = NODOS[k]; x0 = sx + sw / 2; xm = (x0 + x - w / 2) / 2
        r = 12 if abs(y - sy) > 12 else 0
        sg = 1 if y > sy else -1
        d = (f"M{x0},{sy} L{xm - r},{sy} Q{xm},{sy} {xm},{sy + sg * r} L{xm},{y - sg * r} Q{xm},{y} {xm + r},{y} L{x - w / 2},{y}"
             if r else f"M{x0},{sy} L{x - w / 2},{y}")
        linea(d); flecha(x - w / 2 - 2, y)

    # el pulso: sale del resonador cada TR, cruza la caja y llega a la consola
    ruta = f"M{a1},{b1} L{a2},{b2} L{c1},{d1} L{c2},{d2}"
    largo = (a2 - a1) + (c2 - c1)
    dur = f"{TR}s"
    viaje = 0.42  # fracción del TR que tarda en llegar
    for ancho, op, filtro in ((7, 0.55, ' filter="url(#brillo)"'), (2.6, 1, "")):
        o.append(f'<path d="{ruta}" fill="none" stroke="{TEAL}" stroke-width="{ancho}" stroke-linecap="round" opacity="{op}"{filtro} '
                 f'stroke-dasharray="46 {largo + 400}" stroke-dashoffset="46">'
                 f'<animate attributeName="stroke-dashoffset" values="46;{-largo};{-largo}" keyTimes="0;{viaje};1" dur="{dur}" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values="{op};{op};0;0" keyTimes="0;{viaje - 0.02};{viaje};1" dur="{dur}" repeatCount="indefinite"/></path>')
    # destellos: el borde de la caja cuando el pulso la cruza y el de la consola cuando llega
    for k, t0 in (("caja", (a2 - a1 + (c1 - a2) / 2) / (largo + c1 - a2) * viaje), ("con", viaje)):
        x, y, w = NODOS[k]
        o.append(f'<rect x="{x - w / 2}" y="{y - ALTO / 2}" width="{w}" height="{ALTO}" rx="10" fill="none" stroke="{TEAL}" stroke-width="1.6" opacity="0">'
                 f'<animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;{max(t0 - 0.02, 0.001):.3f};{t0:.3f};{min(t0 + 0.22, 0.99):.3f};1" dur="{dur}" repeatCount="indefinite"/></rect>')

    for k in ("mr", "caja", "con", "bore", "srv"): o.append(nodo(k, t[k]))
    for k in ("rep", "pacs"): o.append(nodo(k, t[k], salida=True))
    o.append(etiqueta(W - 40, 38, t["tr"] + " (2.5 s)", "end"))
    o.append("</svg>")
    return "\n".join(o)


if __name__ == "__main__":
    for ruta, lang in zip(sys.argv[1:3], ("es", "en")):
        open(ruta, "w").write(svg(lang)); print(ruta)

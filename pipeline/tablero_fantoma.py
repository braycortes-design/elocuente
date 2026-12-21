#!/usr/bin/env python3
"""Tablero de estabilidad por equipo a partir del historial de fbirn_qa.py.

Una gráfica pequeña por métrica y equipo (sin doble eje). La banda gris es la referencia del propio equipo: media ±
2 DE de sus primeras mediciones (5 por defecto). Un punto fuera de la banda, o de un límite fijo, se marca con ícono y
texto. Los límites fijos son criterio del centro, no de una guía: deriva < 1 % y fluctuación < 0.2 % (valores de uso
común en centros fBIRN).

Uso: python tablero_fantoma.py --historial ~/casos/fantoma/historial.jsonl --salida ~/casos/fantoma/tablero.html
"""
import argparse
import html
import json
import os
from collections import defaultdict

import numpy as np

METRICAS = [("sfnr", "SFNR", "", "alto", None), ("snr", "SNR", "", "alto", None),
            ("fluctuacion_pct", "Fluctuación", "%", "bajo", 0.2), ("deriva_pct", "Deriva", "%", "bajo", 1.0),
            ("rdc", "Radio de decorrelación", " vóx", "alto", None), ("fantasma_pct", "Fantasma N/2", "%", "bajo", None)]
W, H, M = 300, 150, dict(l=50, r=12, t=14, b=26)


def grafica(serie, clave, unidad, mejor, limite, n_ref):
    xs = [s["fecha"] for s in serie]
    ys = [s.get(clave) for s in serie]
    ok = [(i, y) for i, y in enumerate(ys) if y is not None]
    if not ok:
        return "<p class='vacio'>sin datos</p>", []
    ref = [y for _, y in ok[:n_ref]]
    mu, sd = float(np.mean(ref)), float(np.std(ref, ddof=1)) if len(ref) > 2 else 0.0
    lo, hi = (mu - 2 * sd, mu + 2 * sd) if sd else (None, None)
    vals = [y for _, y in ok] + [v for v in (lo, hi, limite) if v is not None]
    y0, y1 = min(vals), max(vals)
    span = y1 - y0
    pad = span * 0.12 if span > 1e-6 * max(1.0, abs(y1)) else (abs(y1) * 0.1 or 1)
    y0, y1 = y0 - pad, y1 + pad
    n = max(len(xs) - 1, 1)
    X = lambda i: M["l"] + (W - M["l"] - M["r"]) * i / n  # noqa: E731
    Y = lambda v: M["t"] + (H - M["t"] - M["b"]) * (1 - (v - y0) / (y1 - y0))  # noqa: E731
    g = []
    dec = min(4, max(0, int(-np.floor(np.log10((y1 - y0) / 3))) + 1))
    for k in range(4):   # cuadrícula y eje, recesivos
        v = y0 + (y1 - y0) * k / 3
        g.append(f"<line class='grid' x1='{M['l']}' x2='{W - M['r']}' y1='{Y(v):.1f}' y2='{Y(v):.1f}'/>"
                 f"<text class='eje' x='{M['l'] - 6}' y='{Y(v) + 4:.1f}' text-anchor='end'>{v:.{dec}f}</text>")
    if lo is not None:
        g.append(f"<rect class='banda' x='{M['l']}' width='{W - M['l'] - M['r']}' y='{Y(hi):.1f}' height='{Y(lo) - Y(hi):.1f}'/>")
    if limite is not None:
        g.append(f"<line class='limite' x1='{M['l']}' x2='{W - M['r']}' y1='{Y(limite):.1f}' y2='{Y(limite):.1f}'/>"
                 f"<text class='eje' x='{W - M['r']}' y='{Y(limite) - 4:.1f}' text-anchor='end'>límite {limite:g}{unidad}</text>")
    for j in sorted({0, len(xs) - 1}):
        g.append(f"<text class='eje' x='{X(j):.1f}' y='{H - 6}' text-anchor='{'start' if j == 0 else 'end'}'>{xs[j]}</text>")
    pts = " ".join(f"{X(i):.1f},{Y(y):.1f}" for i, y in ok)
    g.append(f"<polyline class='linea' points='{pts}'/>")
    alertas = []
    for i, y in ok:
        fuera_banda = lo is not None and i >= n_ref and ((y < lo) if mejor == "alto" else (y > hi))
        fuera_lim = limite is not None and y > limite
        mal = fuera_banda or fuera_lim
        motivo = "sobre el límite" if fuera_lim else ("fuera de la referencia" if fuera_banda else "")
        tip = html.escape(f"{xs[i]} · {y:g}{unidad}" + (f" · {motivo}" if motivo else ""))
        g.append(f"<g class='p{' mal' if mal else ''}' data-tip='{tip}'><circle class='hit' cx='{X(i):.1f}' cy='{Y(y):.1f}' r='11'/>"
                 f"<circle class='m' cx='{X(i):.1f}' cy='{Y(y):.1f}' r='4.5'/></g>")
        if mal:
            alertas.append(f"{xs[i]}: {y:g}{unidad} ({motivo})")
    svg = f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='{clave}'>{''.join(g)}</svg>"
    return svg, alertas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--historial", default=os.path.expanduser("~/casos/fantoma/historial.jsonl"))
    ap.add_argument("--salida", default=os.path.expanduser("~/casos/fantoma/tablero.html"))
    ap.add_argument("--referencia", type=int, default=5, help="mediciones iniciales que forman la banda de referencia")
    a = ap.parse_args()
    regs = [json.loads(l) for l in open(a.historial) if l.strip()]
    por = defaultdict(list)
    for r in sorted(regs, key=lambda r: r["fecha"]):
        por[r["equipo"]].append(r)
    bloques, filas = [], []
    for eq, serie in por.items():
        celdas, todas = [], []
        for clave, nombre, unidad, mejor, lim in METRICAS:
            svg, al = grafica(serie, clave, unidad, mejor, lim, a.referencia)
            todas += [f"{nombre}, {x}" for x in al]
            ult = serie[-1].get(clave)
            celdas.append(f"<figure><figcaption><b>{nombre}</b> <span class='ult'>{'' if ult is None else f'{ult:g}{unidad}'}</span></figcaption>{svg}</figure>")
        estado = (f"<p class='alerta'><span aria-hidden='true'>▲</span> {len(todas)} alerta{'s' if len(todas) > 1 else ''}: "
                  + html.escape("; ".join(todas)) + "</p>") if todas else "<p class='bien'><span aria-hidden='true'>●</span> Sin alertas.</p>"
        bloques.append(f"<section><h2>{html.escape(eq)}</h2><p class='sub'>{len(serie)} mediciones, de {serie[0]['fecha']} a "
                       f"{serie[-1]['fecha']}. Referencia: primeras {min(a.referencia, len(serie))}.</p>{estado}"
                       f"<div class='rejilla'>{''.join(celdas)}</div></section>")
        for r in serie:
            filas.append("<tr>" + "".join(f"<td>{html.escape(str(r.get(k, '')))}</td>" for k in
                                         ("equipo", "fecha", "sfnr", "snr", "fluctuacion_pct", "deriva_pct", "rdc", "fantasma_pct", "nota")) + "</tr>")
    doc = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Estabilidad del equipo · fantoma fBIRN</title>
<style>
:root {{ --s1: #ffffff; --plano: #f9f9f9; --t1: #191919; --t2: #666666; --grid: #e7e7e7; --serie: #257de0; --critico: #dc3c3d; --bueno: #006c10; --banda: #ececec; }}
@media (prefers-color-scheme: dark) {{ :root {{ --s1: #191919; --plano: #0b0b0b; --t1: #efefef; --t2: #9c9c9c; --grid: #303030; --serie: #338ced; --critico: #dc3c3d; --bueno: #53c556; --banda: #2a2a2a; }} }}
body {{ margin: 0; padding: 24px 28px; background: var(--plano); color: var(--t1); font: 14px/1.45 system-ui, sans-serif; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }} h2 {{ font-size: 16px; margin: 0; }}
.sub, .nota {{ color: var(--t2); font-size: 13px; margin: 2px 0 8px; }}
section {{ background: var(--s1); border-radius: 8px; padding: 16px 18px; margin: 16px 0; }}
.rejilla {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 10px 18px; }}
figure {{ margin: 0; }} figcaption {{ font-size: 13px; }} .ult {{ color: var(--t2); font-variant-numeric: tabular-nums; }}
svg {{ width: 100%; height: auto; display: block; }}
.grid {{ stroke: var(--grid); stroke-width: 1; }} .eje {{ fill: var(--t2); font-size: 10px; font-variant-numeric: tabular-nums; }}
.banda {{ fill: var(--banda); }} .limite {{ stroke: var(--critico); stroke-width: 1; stroke-dasharray: 4 3; }}
.linea {{ fill: none; stroke: var(--serie); stroke-width: 2; }}
.p .m {{ fill: var(--serie); stroke: var(--s1); stroke-width: 2; }} .p.mal .m {{ fill: var(--critico); }}
.hit {{ fill: transparent; cursor: default; }}
.alerta {{ color: var(--critico); font-weight: 600; }} .bien {{ color: var(--bueno); }}
#tip {{ position: fixed; pointer-events: none; background: var(--t1); color: var(--s1); font-size: 12px; padding: 4px 8px; border-radius: 4px; display: none; }}
table {{ border-collapse: collapse; font-size: 12.5px; font-variant-numeric: tabular-nums; }} td, th {{ padding: 3px 8px; border-bottom: 1px solid var(--grid); text-align: left; }}
</style></head><body>
<h1>Estabilidad del equipo · fantoma fBIRN</h1>
<p class="nota">Friedman y Glover 2006. Banda gris: media ± 2 DE de las primeras mediciones de cada equipo. Línea roja discontinua: límite del centro (deriva &lt; 1 %, fluctuación &lt; 0.2 %). Más alto es mejor en SFNR, SNR y radio de decorrelación; más bajo, en fluctuación, deriva y fantasma.</p>
{''.join(bloques)}
<details><summary>Tabla de mediciones</summary><table><tr><th>Equipo</th><th>Fecha</th><th>SFNR</th><th>SNR</th><th>Fluct. %</th><th>Deriva %</th><th>RDC</th><th>Fantasma %</th><th>Nota</th></tr>{''.join(filas)}</table></details>
<div id="tip" role="tooltip"></div>
<script>
const tip = document.getElementById("tip");
document.querySelectorAll(".p").forEach((g) => {{
  g.addEventListener("mousemove", (e) => {{ tip.textContent = g.dataset.tip; tip.style.display = "block"; tip.style.left = e.clientX + 12 + "px"; tip.style.top = e.clientY - 28 + "px"; }});
  g.addEventListener("mouseleave", () => (tip.style.display = "none"));
}});
</script></body></html>"""
    os.makedirs(os.path.dirname(os.path.abspath(a.salida)), exist_ok=True)
    open(a.salida, "w").write(doc)
    print(a.salida)


if __name__ == "__main__":
    main()

"""Figuras y página de repetibilidad.py. Dos colores fijos: azul verdoso, primera sesión; naranja, segunda."""
import html
import json
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patheffects import withStroke  # noqa: E402
from matplotlib import font_manager  # noqa: E402

A, B, TINTA, TENUE, LINEA = "#0f9b8e", "#e0761b", "#1c2733", "#5b6875", "#d5dbe1"
LETRA = os.path.expanduser("~/.local/share/fonts/HankenGrotesk.ttf")
if os.path.exists(LETRA):
    font_manager.fontManager.addfont(LETRA)
plt.rcParams.update({"font.family": ["Hanken Grotesk", "DejaVu Sans"] if os.path.exists(LETRA) else ["DejaVu Sans"], "font.size": 11, "text.color": TINTA, "axes.edgecolor": LINEA,
                     "axes.labelcolor": TENUE, "xtick.color": TENUE, "ytick.color": TINTA})
EQUIVALE = [(r"mano|dedo", "Dedos"), (r"pie", "Pie"), (r"labio", "Labios"), (r"palabra|verbo|rima|oracion", "Verbos")]


NOMBRES_LI = {"frontal": "Frontal", "temporoparietal": "Temporoparietal", "global": "De las dos regiones juntas"}


def coma(x, n=1):
    return "–" if x is None else f"{x:.{n}f}"


def cortes(t1, malla, capas, puntos, archivo):
    """Una fila por tarea, tres planos por el punto medio entre los dos picos. Convención radiológica."""
    n = len(capas); org, paso = malla["affine"][:3, 3], malla["affine"][0, 0]
    fig, ejes = plt.subplots(n, 3, figsize=(9.4, 3.25 * n), squeeze=False, facecolor="white")
    tope = np.percentile(t1[t1 > 0], 99)
    for i, ((nombre, (c, ua, ub, _)), p) in enumerate(zip(capas, puntos)):
        aa, ab = c[0], c[1]
        k = np.clip(np.rint((np.array(p) - org) / paso).astype(int), 0, np.array(t1.shape) - 1)
        for j, (eje, titulo) in enumerate(((2, "axial"), (1, "coronal"), (0, "sagital"))):
            x = ejes[i][j]
            saca = lambda v: np.take(v, k[eje], axis=eje).T
            volteo = (lambda v: v[:, ::-1]) if eje != 0 else (lambda v: v)
            x.imshow(volteo(saca(t1)), cmap="gray", vmin=0, vmax=tope, origin="lower", interpolation="bilinear")
            for m, col, raya in ((aa, A, '-'), (ab, B, (0, (3, 1.6)))):
                s = volteo(saca(m)).astype(float)
                if s.any():
                    x.contourf(s, levels=[.5, 2], colors=[col], alpha=.24); x.contour(s, levels=[.5], colors=[col], linewidths=1.8, linestyles=[raya])
            x.set_xticks([]); x.set_yticks([]); [q.set_visible(False) for q in x.spines.values()]; x.set_facecolor("black")
            if eje != 0:
                for lado, px in (("D", .03), ("I", .97)):
                    x.text(px, .04, lado, transform=x.transAxes, color="white", ha="left" if px < .5 else "right", fontsize=11, path_effects=[withStroke(linewidth=2.5, foreground="black")])
            if j == 0:
                x.set_ylabel(nombre, fontsize=13, color=TINTA, labelpad=8)
            if i == 0:
                x.set_title(titulo, fontsize=11, color=TENUE)
    fig.subplots_adjust(0.05, 0.01, .995, .96, .02, .03); fig.savefig(archivo, dpi=130); plt.close(fig)


def franjas(ref, archivo, propio=None, via="AFNI"):
    """Cada punto es una persona del grupo; la raya, la mediana. «propio» añade el caso que se está leyendo."""
    tareas = [t for t in ("Dedos", "Pie", "Labios", "Verbos") if t in ref["tareas"]]
    med = [("dice_region", "Dice en la región de la tarea", (0, 1)), ("pico_mm", "Distancia entre picos (mm)", None), ("centro_mm", "Distancia entre centros (mm)", None)]
    fig, ejes = plt.subplots(1, 3, figsize=(9.4, .62 * len(tareas) + 1.15), sharey=True, facecolor="white")
    rng = np.random.default_rng(3)
    for x, (k, titulo, lim) in zip(ejes, med):
        for i, t in enumerate(tareas):
            d = ref["tareas"][t][via][k]; v = [z for z in d["valores"] if z is not None]; y = len(tareas) - 1 - i
            x.plot(v, y + rng.uniform(-.13, .13, len(v)), "o", ms=6, color="#9aa7b3", mec="white", mew=.7, zorder=2)
            x.plot([d["mediana"]] * 2, [y - .28, y + .28], color=TINTA, lw=2.2, zorder=3)
            mio = (propio or {}).get(t, {}).get(k)
            if mio is not None:
                x.plot([mio], [y], "D", ms=9, color=B, mec="white", mew=1.2, zorder=4)
        x.set_title(titulo, fontsize=11, color=TINTA, loc="left"); x.set_yticks(range(len(tareas)), tareas[::-1], fontsize=12); x.tick_params(length=0)
        x.set_ylim(-.6, len(tareas) - .4); x.grid(axis="x", color=LINEA, lw=.7); x.set_axisbelow(True); [q.set_visible(False) for q in x.spines.values()]
        x.set_xlim(*(lim or (0, max(x.get_xlim()[1], 5))))
    fig.tight_layout(w_pad=2); fig.savefig(archivo, dpi=150); plt.close(fig)


CSS = """body{font:17px/1.55 'Hanken Grotesk',system-ui,sans-serif;color:#1c2733;background:#fff;max-width:960px;margin:0 auto;padding:36px 24px 60px}
h1{font-size:30px;line-height:1.2;margin:0 0 8px}h2{font-size:20px;margin:38px 0 8px}p{margin:0 0 12px;max-width:72ch}.t{color:#5b6875}
table{border-collapse:collapse;width:100%;margin:12px 0;font-variant-numeric:tabular-nums}th{font-weight:600;text-align:right;color:#5b6875;font-size:15px;vertical-align:bottom}
th,td{padding:8px 10px;border-bottom:1px solid #d5dbe1}td{text-align:right}th:first-child,td:first-child,th.i,td.i{text-align:left}img{width:100%;display:block;margin:12px 0}
i.a,i.b{display:inline-block;width:14px;height:14px;vertical-align:-2px;margin:0 5px 0 0}i.a{background:#0f9b8e}i.b{background:#e0761b;margin-left:14px}
@media print{body{padding:0;font-size:12pt}h2{break-after:avoid}tr,img{break-inside:avoid}}"""


def tabla(cab, filas, izq=1):
    c = lambda k, i, v: f"<{k}{' class=i' if i < izq else ''}>{v}</{k}>"
    return "<table><tr>" + "".join(c("th", i, v) for i, v in enumerate(cab)) + "</tr>" + "".join("<tr>" + "".join(c("td", i, v) for i, v in enumerate(f)) + "</tr>" for f in filas) + "</table>"


METODO = """<h2>Cómo se midió</h2>
<p>Los dos T1 se alinean con un registro rígido y cada mapa se lleva a la mitad del camino, para que ninguna sesión sirva de molde a la otra. Los mapas son los del reporte de Elocuente, con su umbral de siempre: p &lt; 0.001 bilateral en cada corrida y clúster mínimo de 160 mm³.</p>
<p>El Dice va de 0, ningún vóxel en común, a 1, mapas idénticos. El de todo el cerebro cuenta también el cerebelo, la corteza visual y el ruido lejano; el de la región, sólo la corteza que corresponde a la tarea, en los dos hemisferios. En «mismo tamaño» se toman igual número de vóxeles de cada día, los más activos; así no cuenta que una sesión haya activado más fuerte. Pico y centro se miden en la misma región, en el hemisferio que más activa.</p>
<p>Esto dice qué tan repetible es el mapa. No dice si es correcto: para eso hace falta compararlo con la estimulación cortical. No es un diagnóstico.</p>"""
AVISO_REF = "Voluntarios sanos de OpenNeuro ds000114 (Gorgolewski y colaboradores, 2013), 1.5 T, TR de 2.5 s, procesados con Elocuente. En lenguaje pensaron verbos, que no es la misma tarea que las de Elocuente. Es otro equipo y otro protocolo: sirven de contexto, no de norma."


def filas_de(lista):
    out = []
    for f in lista:
        for v, d in f["vias"].items():
            g = d["region"]
            out.append([html.escape(f["tarea"]), v, coma(d["dice"], 2), coma(d["dice_region"], 2), coma(d["dice_region_mismo_tamano"], 2), coma(d["r_region"], 2), coma(g["pico_mm"]), coma(g["centro_mm"]), " y ".join(coma(x) for x in d["volumen_ml"])])
    return out


CAB = ["Tarea", "Análisis", "Dice, cerebro", "Dice, región", "Región, mismo tamaño", "Correlación, región", "Entre picos, mm", "Entre centros, mm", "Volumen, mL"]


def persona(res, capas, t1, malla, S):
    ent = [((n, v["AFNI"]), v["AFNI"][3]["region"].get("punto")) for (n, tipo), v in capas.items() if tipo == "entre_sesiones" and "AFNI" in v] or \
          [((n, v["AFNI"]), v["AFNI"][3]["region"].get("punto")) for (n, tipo), v in capas.items() if "AFNI" in v]
    ent = [(c, p) for c, p in ent if p]
    lista = res["entre_sesiones"] or res["misma_sesion"]
    H = [f"<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Repetibilidad entre sesiones</title><style>{CSS}</style>",
         "<h1>Repetibilidad entre " + ("dos sesiones" if res["entre_sesiones"] else "corridas de la misma sesión") + "</h1>",
         f"<p class=t>{html.escape(res['sesiones'][0])} y {html.escape(res['sesiones'][1])}</p>"]
    mejores = [(f["tarea"], f["vias"]["AFNI"]) for f in lista if "AFNI" in f["vias"]]
    if mejores:
        H.append("<p>" + " ".join(f"En {html.escape(t.lower())}, el Dice en su región fue {coma(d['dice_region'], 2)}" + (f" y el pico se movió {coma(d['region']['pico_mm'])} mm." if d["region"]["pico_mm"] is not None else "; en una de las dos sesiones la región no pasó el umbral.") for t, d in mejores) + "</p>")
    if ent:
        cortes(t1, malla, [c for c, _ in ent], [p for _, p in ent], S("cortes.png"))
        H.append("<p><i class=a></i>primera, línea continua <i class=b></i>segunda, línea punteada</p><img src=cortes.png alt='Cortes con el contorno de cada sesión'>")
        H.append("<p class=t>Convención radiológica: D es la derecha de la persona. Cada fila pasa por el punto medio entre los dos picos.</p>")
    if res["entre_sesiones"]:
        H += ["<h2>De un día a otro</h2>", tabla(CAB, filas_de(res["entre_sesiones"]), 2)]
    if res["misma_sesion"]:
        H += ["<h2>El mismo día, dos corridas</h2>", "<p>Es el mejor resultado que se puede esperar: la persona no salió del equipo. Si de un día a otro la diferencia es parecida, el cambio de sesión no añadió error.</p>", tabla(CAB, filas_de(res["misma_sesion"]), 2)]
    if res["lateralidad"]:
        H += ["<h2>Lateralidad del lenguaje</h2>", tabla(["Región", "Primera", "Segunda", "Diferencia"], [[NOMBRES_LI.get(k, k), f"{a:+.2f}", f"{b:+.2f}", coma(d, 2)] for k, (a, b, d) in res["lateralidad"].items()]),
              "<p class=t>Va de +1, todo a la izquierda, a −1, todo a la derecha. Entre −0.2 y +0.2 se considera bilateral.</p>"]
    ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "referencia_ds000114.json")
    if os.path.exists(ruta):
        propio = {}
        with open(ruta, encoding="utf-8") as h:
            ref = json.load(h)
        for f in res["entre_sesiones"]:
            t = next((n for p, n in EQUIVALE if re.search(p, f["tarea"].lower())), None)
            if t and "AFNI" in f["vias"]:
                d = f["vias"]["AFNI"]; propio[t] = {"dice_region": d["dice_region"], "pico_mm": d["region"]["pico_mm"], "centro_mm": d["region"]["centro_mm"]}
        for k, d in ref.get("lateralidad", {}).items():
            if k in res["lateralidad"]:
                H.append(f"<p>En {d['n']} voluntarios públicos, el índice {NOMBRES_LI.get(k, k).lower()} cambió {coma(d['diferencia_mediana'], 2)} de un día a otro en la mediana, y en {d['mismo_lado']} de {d['n']} quedó del mismo lado.</p>")
        if propio:
            franjas(ref, S("contexto.png"), propio)
            H += [f"<h2>Frente a {ref['personas']} voluntarios públicos</h2>", "<p>El rombo naranja es este caso; cada punto gris, una persona; la raya, la mediana.</p><img src=contexto.png alt='Este caso junto a los voluntarios'>", f"<p class=t>{AVISO_REF}</p>"]
    q = [[html.escape(s), str(i + 1), x.get("mov") or "–", x.get("tsnr") or "–", x.get("censura") if x.get("censura") is not None else "–"] for i, dq in enumerate(res["calidad"]) for s, x in dq.items()]
    H += ["<h2>Calidad de cada corrida</h2>", tabla(["Corrida", "Sesión", "Movimiento medio", "tSNR", "Volúmenes censurados"], q),
          f"<p>Entre los dos T1, los dos sentidos del registro difieren {res['registro']['error_max_mm']} mm como máximo. Eso no incluye el ajuste de cada BOLD a su T1 ni el tamaño del vóxel: una distancia menor que un vóxel del BOLD no se puede interpretar.</p>"]
    if res["sin_pareja"]:
        H.append("<p>Sin pareja en la otra sesión: " + html.escape(", ".join(res["sin_pareja"])) + ".</p>")
    with open(S("index.html"), "w", encoding="utf-8") as h:
        h.write("\n".join(H + [METODO, "</html>"]))

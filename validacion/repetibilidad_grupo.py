#!/usr/bin/env python3
"""Página con el resumen de un grupo que se escaneó dos veces.

  python repetibilidad_grupo.py SALIDA MOTOR [LENGUAJE] [--contraste contraste_motor.json]

MOTOR y LENGUAJE son las carpetas de casos; dentro de cada una está comparacion/, la salida de «repetibilidad.py grupo».
Escribe SALIDA/index.html, sus figuras y referencia.json (la que usa repetibilidad.py para dar contexto a un caso).
"""
import argparse
import html
import os
import re

import numpy as np

import repetibilidad as R
import repetibilidad_figuras as F

plt = F.plt


def corte(carpeta, sub, tarea):
    """Corte axial con más activación en la región de la tarea, con las dos sesiones, en convención radiológica."""
    S = lambda f: os.path.join(carpeta, "comparacion", sub, f)
    H, _ = R.alinear(None, None, S); malla = R.hacer_malla(S("cerebro_a.nii.gz"))
    atlas = np.rint(R.tomar(S("ho_a.nii.gz"), H, malla, 0)).astype(int)
    t = []
    for ses, M in (("test", H), ("retest", np.linalg.inv(H))):
        c = f"{carpeta}/{sub}_ses-{ses}"; m = next(x for x in R.mapas(c)[0] if x["nombre"] == tarea); f, u = m["vias"]["AFNI"]; t.append((R.tomar(f, M, malla), u))
    den = (t[0][0] != 0) & (t[1][0] != 0); a, b = (R.activo(np.where(den, x, 0), u) for x, u in t)
    zona = np.isin(atlas % 100, R.regiones_de(m)[0][1]) & (atlas > 0)
    k = int(np.argmax(((a | b) & zona).sum((0, 1)))); return [v[::-1, :, k].T for v in (R.tomar(S("cerebro_a.nii.gz"), H, malla), a, b)]


def mosaico(carpeta, pares, tarea, archivo):
    fig, ejes = plt.subplots(2, 5, figsize=(9.4, 4.9), facecolor="white")
    for x in ejes.flat:
        x.axis("off")
    for x, r in zip(ejes.flat, pares):
        sub = r["sesiones"][0].split("_")[0]; t1, a, b = corte(carpeta, sub, tarea)
        d = next(f for f in r["entre_sesiones"] if f["tarea"] == tarea)["vias"]["AFNI"]["dice_region"]
        x.imshow(t1, cmap="gray", origin="lower", vmin=0, vmax=np.percentile(t1[t1 > 0], 99.5), interpolation="bilinear")
        for m, col, raya in ((a, F.A, "-"), (b, F.B, (0, (3, 1.6)))):
            if m.any():
                x.contourf(m.astype(float), levels=[.5, 2], colors=[col], alpha=.3); x.contour(m.astype(float), levels=[.5], colors=[col], linewidths=1.3, linestyles=[raya])
        for lado, px in (("D", .04), ("I", .96)):
            x.text(px, .03, lado, transform=x.transAxes, color="white", fontsize=9.5, ha="left" if px < .5 else "right", path_effects=[F.withStroke(linewidth=2.2, foreground="black")])
        f, c = np.nonzero(t1 > 0); x.set_xlim(c.min() - 3, c.max() + 3); x.set_ylim(f.min() - 3, f.max() + 3)
        x.set_title(f"{int(sub[-2:])}:  {F.coma(d, 2)}", fontsize=11, color=F.TINTA)
    fig.subplots_adjust(0, 0, 1, .94, .03, .12); fig.savefig(archivo, dpi=150); plt.close(fig)


def lateralidad(pares, archivo):
    """Una raya por persona, del índice de la primera sesión al de la segunda."""
    fig, ejes = plt.subplots(1, 2, figsize=(9.4, 3.5), sharey=True, facecolor="white")
    for x, (k, titulo) in zip(ejes, (("frontal", "Frontal"), ("temporoparietal", "Temporoparietal"))):
        x.axhspan(-.2, .2, color="#eef1f4", zorder=0); x.text(1.06, 0, "bilateral", va="center", fontsize=9.5, color=F.TENUE)
        for r in pares:
            if k in r["lateralidad"]:
                a, b, _ = r["lateralidad"][k]; x.plot([0, 1], [a, b], "-", color="#9aa7b3", lw=1.4, zorder=2); x.plot(0, a, "o", color=F.A, ms=7, mec="white"); x.plot(1, b, "o", color=F.B, ms=7, mec="white")
        x.set_xlim(-.2, 1.4); x.set_ylim(-1.05, 1.05); x.set_xticks([0, 1], ["primera", "segunda"]); x.set_yticks([-1, -.5, 0, .5, 1], ["−1", "−0.5", "0", "0.5", "1"]); x.tick_params(length=0)
        x.set_title(titulo, fontsize=11.5, color=F.TINTA, loc="left"); x.grid(axis="y", color=F.LINEA, lw=.7); [s.set_visible(False) for s in x.spines.values()]
    fig.tight_layout(w_pad=2); fig.savefig(archivo, dpi=150); plt.close(fig)


def rango(d, n=2):
    return "–" if d["mediana"] is None else f"{F.coma(d['mediana'], n)}<br><small class=t>{F.coma(d['min'], n)} a {F.coma(d['max'], n)}</small>"


def en_rojo(carpeta, pares):
    """Por persona, el motivo de cada corrida que el control de calidad de la suite dejó en rojo."""
    fuera = {}
    for i, p in enumerate(pares):
        for s in p["sesiones"]:
            for q in R.leer(f"{carpeta}/{s}/para_reporte.json")["resumenes"]:
                if q["resumen"].get("semaforo") == "rojo":
                    fuera.setdefault(i, []).append(", ".join(q["resumen"].get("motivos_calidad") or ["sin motivo escrito"]))
    return fuera


def lado(x):
    return "bilateral" if abs(x) < 0.2 else "izquierdo" if x > 0 else "derecho"


def calidad(carpeta, pl, ref):
    """Qué tanto cambia el resultado de lenguaje al quitar a quienes la suite marcó en rojo."""
    rojo = en_rojo(carpeta, pl)
    if not rojo:
        return []
    num = lambda i: str(int(re.search(r"sub-(\d+)", pl[i]["sesiones"][0]).group(1)))
    d = ref["tareas"]["Verbos"]["AFNI"]["dice_region"]["valores"]; g = ref["lateralidad"]["global"]["valores"]
    quedan = [i for i in range(len(pl)) if i not in rojo]; igual = sum(lado(g[i][0]) == lado(g[i][1]) for i in quedan)
    quienes = " y ".join(num(i) for i in rojo)
    return ["<h2>Lo que ya avisaba el control de calidad</h2>",
            f"<p>De {2 * len(pl)} sesiones de lenguaje, Elocuente dejó {sum(map(len, rojo.values()))} en rojo, de los voluntarios {quienes}: {'; '.join(html.escape(m) for ms in rojo.values() for m in ms)}. "
            f"Su Dice en la región fue {' y '.join(F.coma(d[i], 2) for i in rojo)}. Sin ellos, la mediana pasa de {F.coma(float(np.median(d)), 2)} a {F.coma(float(np.median([d[i] for i in quedan])), 2)}, "
            f"y el lado de las dos regiones juntas coincide en {igual} de {len(quedan)}.</p>",
            "<p class=t>Se vio después de tener los resultados y son dos personas: apoya repetir una corrida en rojo, no demuestra que el semáforo prediga la repetibilidad.</p>"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("salida"); ap.add_argument("motor"); ap.add_argument("lenguaje", nargs="?"); ap.add_argument("--contraste")
    a = ap.parse_args(); os.makedirs(a.salida, exist_ok=True); S = lambda f: os.path.join(a.salida, f)
    pm = R.leer(f"{a.motor}/comparacion/pares.json"); pl = R.leer(f"{a.lenguaje}/comparacion/pares.json") if a.lenguaje else []
    ref = R.resumir(pm + pl); R.guardar(ref, S("referencia.json")); T = ref["tareas"]
    F.franjas(ref, S("medidas.png")); mosaico(a.motor, pm, "Dedos", S("dedos.png"))
    d = T["Dedos"]["AFNI"]
    H = [f"<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Repetibilidad en {ref['personas']} voluntarios</title><style>{F.CSS}</style>",
         f"<h1>¿Sale el mismo mapa otro día? {ref['personas']} voluntarios, dos sesiones</h1>",
         f"<p>Con los mapas que hoy entrega Elocuente, el Dice de los dedos en su región fue {F.coma(d['dice_region']['mediana'], 2)} en la mediana, de {F.coma(d['dice_region']['min'], 2)} a {F.coma(d['dice_region']['max'], 2)}. "
         f"El centro de la activación se movió {F.coma(d['centro_mm']['mediana'])} mm y el pico {F.coma(d['pico_mm']['mediana'])} mm. El volumen activo fue {F.coma(d['razon_volumen']['mediana'])} veces más grande en una sesión que en la otra.</p>",
         "<h2>Dedos, persona por persona</h2><p><i class=a></i>primera sesión, línea continua <i class=b></i>segunda, línea punteada</p><img src=dedos.png alt='Corte axial de cada voluntario con la activación de las dos sesiones'>",
         "<p class=t>Número de voluntario y Dice en la región. Convención radiológica: D es la derecha de la persona. Los voluntarios 1, 6 y 10 son zurdos.</p>",
         "<h2>Las medidas</h2><img src=medidas.png alt='Dice, distancia entre picos y distancia entre centros por tarea'><p class=t>Cada punto es una persona; la raya, la mediana. Mapas de AFNI.</p>"]
    filas = [[html.escape(t), v, *(rango(m[k]) for k in ("dice", "dice_region", "dice_region_mismo_tamano")), rango(m["pico_mm"], 1), rango(m["centro_mm"], 1), rango(m["razon_volumen"], 1)] for t, vias in T.items() for v, m in vias.items()]
    H += [F.tabla(["Tarea", "Análisis", "Dice, cerebro", "Dice, región", "Región, mismo tamaño", "Entre picos, mm", "Entre centros, mm", "Cuántas veces más volumen"], filas, 2),
          "<p class=t>Arriba la mediana; abajo, el mínimo y el máximo. Las distancias sólo cuentan a quienes pasaron el umbral los dos días.</p>"]
    if pl:
        lateralidad(pl, S("lateralidad.png")); L = ref["lateralidad"]; mosaico(a.lenguaje, pl, "Verbos", S("verbos.png")); nom = lambda k: F.NOMBRES_LI.get(k, k)
        v = [(lado(x), lado(y)) for x, y, _ in L["global"]["valores"]]
        lados = f"Con las dos regiones juntas, {v.count(('izquierdo', 'izquierdo'))} personas salieron a la izquierda los dos días y {v.count(('bilateral', 'bilateral'))} bilaterales los dos días."
        H += ["<h2>Lenguaje: el lado</h2><img src=lateralidad.png alt='Índice de lateralidad en cada sesión'>",
              F.tabla(["Región", "Mismo lado", "Cambio del índice"], [[nom(k), f"{L[k]['mismo_lado']} de {L[k]['n']}", f"{F.coma(L[k]['diferencia_mediana'], 2)}<br><small class=t>{F.coma(L[k]['min'], 2)} a {F.coma(L[k]['max'], 2)}</small>"] for k in ("frontal", "temporoparietal", "global") if k in L]),
              "<p class=t>+1 es todo a la izquierda y −1 todo a la derecha; entre −0.2 y 0.2 se lee como bilateral. " + lados + " Tarea de generación encubierta de verbos.</p>",
              "<h2>Lenguaje, persona por persona</h2><img src=verbos.png alt='Corte axial de cada voluntario con la activación de lenguaje'>", *calidad(a.lenguaje, pl, ref)]
    if a.contraste:
        C = R.leer(a.contraste); fs = []
        for t, n in (("dedos", "Dedos"), ("pie", "Pie"), ("labios", "Labios")):
            x, y = ([C[s][t][c]["dice_region_mismo_tamano"] for s in C] for c in ("contra el reposo", "contra los otros")); fs.append([n, F.coma(float(np.median(x)), 2), F.coma(float(np.median(y)), 2), f"{sum(q > p for p, q in zip(x, y))} de {len(x)}"])
        H += ["<h2>¿Contra qué se compara cada movimiento?</h2><p>El mapa oficial compara cada movimiento contra el reposo. Cuando una corrida trae los tres, el reporte agrega una capa que lo compara contra los otros dos. Esto es el Dice en la región, con mapas del mismo tamaño.</p>",
              F.tabla(["Tarea", "Contra el reposo", "Contra los otros dos", "Se repitió mejor contra los otros"], fs),
              "<p class=t>Los dos mapas salen del mismo modelo y aquí van sin recortar a la corteza ni quitar grupos pequeños, por eso las cifras contra el reposo difieren un poco de la tabla de arriba. Diez personas alcanzan para una pista, no para cambiar el mapa oficial, y que algo se repita no prueba que esté en el lugar correcto.</p>"]
    with open(S("index.html"), "w", encoding="utf-8") as h:
        h.write("\n".join(H + [F.METODO, f"<p class=t>{F.AVISO_REF}</p></html>"]))


if __name__ == "__main__":
    main()

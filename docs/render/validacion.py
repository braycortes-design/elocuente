"""Coincidencia de los mapas de Elocuente con FSL: FEAT para las tareas y MELODIC para el reposo.

  python validacion.py CASO_TAREA VAL_FEAT CASO_REPOSO VAL_MELODIC SALIDA.png [es|en]

VAL_FEAT y VAL_MELODIC son las carpetas que dejan validacion/feat_vs_afni.py y
validacion/melodic_vs_semillas.py. Necesita matplotlib, nibabel y scipy.
"""
import json
import os
import sys

import matplotlib
import nibabel as nb
import numpy as np
from scipy import ndimage as ndi

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.lines  # noqa: E402,F401
from matplotlib import font_manager as fm  # noqa: E402

FUENTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes", "AtkinsonHyperlegibleNext.ttf")
fm.fontManager.addfont(FUENTE); plt.rcParams["font.family"] = fm.FontProperties(fname=FUENTE).get_name()
FONDO, TINTA, TENUE = "#0a0f12", "#dfe6e9", "#8a979d"
TEAL, AMBAR, CLARO = "#2fa3ae", "#d9822a", "#eef0ea"

T = {"es": dict(verbos="Verbos", dedos="Dedos", pie="Pie", labios="Labios", motor="Motor en reposo",
                lenguaje="Lenguaje en reposo", ambos="en los dos", solo_e="sólo Elocuente", solo_f="sólo FSL",
                semilla="semilla", lado="D", tarea="tareas contra FEAT", reposo="reposo contra MELODIC"),
     "en": dict(verbos="Verbs", dedos="Fingers", pie="Foot", labios="Lips", motor="Resting motor",
                lenguaje="Resting language", ambos="both", solo_e="Elocuente only", solo_f="FSL only",
                semilla="seed", lado="R", tarea="tasks against FEAT", reposo="rest against MELODIC")}


def titulo(ax, t, tam):
    n, _, nombre = t.partition("  ")
    ax.annotate(n, xy=(0, 1), xycoords="axes fraction", xytext=(0, 9), textcoords="offset points", color=TENUE, fontsize=tam - 1.5, va="bottom")
    ax.annotate(nombre, xy=(0, 1), xycoords="axes fraction", xytext=(tam * 1.25, 9), textcoords="offset points", color=TINTA, fontsize=tam, va="bottom")


def a_rejilla(d, afin, ref, orden=0):
    M = np.linalg.inv(afin) @ ref.affine
    return ndi.affine_transform(d.astype(float), M[:3, :3], M[:3, 3], output_shape=ref.shape[:3], order=orden)


def panel(ax, anat, A, B, k, txt, semillas=()):
    T1 = anat.get_fdata(); zx, zy, _ = anat.header.get_zooms()[:3]
    ext = [0, T1.shape[0] * zx, 0, T1.shape[1] * zy]
    corte = lambda v: v[::-1, :, k].T   # noqa: E731  radiológico
    fondo = corte(T1); v = np.percentile(T1[T1 > 0], 99.5)
    ax.set_facecolor(FONDO)
    ax.imshow(np.ma.masked_less(fondo, v * 0.04), cmap="gray", vmin=0, vmax=v * 1.6, origin="lower", extent=ext, interpolation="bilinear")
    a, b = corte(A) > 0.5, corte(B) > 0.5
    rgba = np.zeros(a.shape + (4,))
    for m, c in ((a & ~b, TEAL), (~a & b, CLARO), (a & b, AMBAR)):
        rgba[m, :3] = matplotlib.colors.to_rgb(c); rgba[m, 3] = 0.92
    ax.imshow(rgba, origin="lower", extent=ext, interpolation="nearest")
    for x, y in semillas:
        ax.add_patch(plt.Circle((x, y), 6, fill=False, ec=TINTA, lw=1.1))
    caja = np.argwhere((T1 > v * 0.05).any(2)[::-1, :].T)   # mismo encuadre en todos los cortes del sujeto
    (y0, x0), (y1, x1) = caja.min(0), caja.max(0)
    ax.set_xlim(x0 * zx - 4, x1 * zx + 4); ax.set_ylim(y0 * zy - 4, y1 * zy + 4)
    ax.set_aspect("equal"); ax.axis("off")
    titulo(ax, txt, 13.5)


def main(CT, VF, CR, VM, OUT, lang="es"):
    L = T[lang]
    fig, axs = plt.subplots(2, 3, figsize=(15, 10.4), facecolor=FONDO)
    plt.subplots_adjust(left=0.01, right=0.99, top=0.93, bottom=0.07, wspace=0.04, hspace=0.16)
    cf = json.load(open(f"{VF}/comparacion.json"))
    st = nb.load(cf["rejilla"]["afni_stats"])
    anat = nb.load(f"{CT}/anat.nii.gz")
    n = 0
    for nom in ("verbos", "dedos", "pie", "labios"):
        A, F, _ = np.load(f"{VF}/{nom}_mascaras.npy")
        A, F = a_rejilla(A, st.affine, anat), a_rejilla(F, st.affine, anat)
        k = int(np.argmax(((A > 0.5) | (F > 0.5)).sum((0, 1))))
        ax = axs.flat[n]; n += 1
        panel(ax, anat, A, F, k, f"{n}  {L[nom]}   Dice {cf['mapas'][nom]['dice']:.2f}")
    cm = json.load(open(f"{VM}/comparacion.json"))
    rep = json.load(open(f"{CR}/mapas/reposo0/reposo.json"))
    anat_r = nb.load(f"{CR}/anat.nii.gz")
    ref = nb.load(rep["redes"]["motor"]["ruta"])
    sem = {"motor": ["mano_izq", "mano_der"], "lenguaje": ["IFG_izq", "IFG_der", "STGp_izq", "STGp_der"]}
    for red in ("motor", "lenguaje"):
        z, c, m = np.load(f"{VM}/{red}_mapas.npy")
        A = a_rejilla(((z > rep["z_umbral"]) & (m > 0)).astype(float), ref.affine, anat_r)
        B = a_rejilla(((c > 3.0) & (m > 0)).astype(float), ref.affine, anat_r)
        inv = np.linalg.inv(anat_r.affine)
        pts = [nb.affines.apply_affine(inv, rep["semillas_paciente_mm"][s]) for s in sem[red]]
        k = int(round(np.mean([p[2] for p in pts[:2]])))
        zx, zy, zz = anat_r.header.get_zooms()[:3]
        vis = [((anat_r.shape[0] - 1 - p[0]) * zx, p[1] * zy) for p in pts if abs(p[2] - k) * zz <= 8]
        ax = axs.flat[n]; n += 1
        panel(ax, anat_r, A, B, k, f"{n}  {L[red]}   Dice {cm['redes'][red]['dice']:.2f}", vis)
    axs.flat[0].text(0.02, 0.97, L["lado"], transform=axs.flat[0].transAxes, color=TENUE, fontsize=12, va="top")
    x = 0.012
    for c, t in ((AMBAR, L["ambos"]), (TEAL, L["solo_e"]), (CLARO, L["solo_f"])):
        fig.patches.append(plt.Rectangle((x, 0.028), 0.011, 0.016, transform=fig.transFigure, color=c))
        fig.text(x + 0.016, 0.036, t, color=TINTA, fontsize=12, va="center"); x += 0.016 + 0.0068 * len(t) + 0.03
    fig.add_artist(matplotlib.lines.Line2D([x + 0.006], [0.036], marker="o", ms=11, mfc="none", mec=TINTA, mew=1.1, transform=fig.transFigure))
    fig.text(x + 0.018, 0.036, L["semilla"], color=TINTA, fontsize=12, va="center")
    fig.savefig(OUT, facecolor=FONDO, dpi=150, bbox_inches="tight", pad_inches=0.15)
    print(OUT)


if __name__ == "__main__":
    main(*sys.argv[1:6], *(sys.argv[6:7] or ["es"]))

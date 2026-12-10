"""Lo que deja cada etapa del pipeline, con las salidas reales del caso de demostración (ds000114 sub-07, CC0).

  python etapas.py CASO CARPETA_AFNI SALIDA.png [es|en]

CASO: carpeta del caso ya procesado (anat.nii.gz, mapas/, lateralidad/, tractos/, bisturi/, dicom/).
CARPETA_AFNI: salida de afni_proc del mismo voluntario (para el tSNR).
Necesita matplotlib, nibabel, scipy y pydicom.
"""
import sys, os, glob, numpy as np, nibabel as nb, matplotlib, pydicom
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap, ListedColormap
from scipy import ndimage as ndi

FUENTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes", "AtkinsonHyperlegibleNext.ttf")
fm.fontManager.addfont(FUENTE); plt.rcParams["font.family"] = fm.FontProperties(fname=FUENTE).get_name()
FONDO, TINTA, TENUE = "#0a0f12", "#dfe6e9", "#8a979d"
TEAL, AMBAR, ROJO = "#2fa3ae", "#d9822a", "#d8483c"


def titulo(ax, t, tam):
    """Número de panel en gris tenue y nombre en tinta, como lámina de atlas."""
    n, _, nombre = t.partition("  ")
    ax.annotate(n, xy=(0, 1), xycoords="axes fraction", xytext=(0, 9), textcoords="offset points", color=TENUE, fontsize=tam - 1.5, va="bottom")
    ax.annotate(nombre, xy=(0, 1), xycoords="axes fraction", xytext=(tam * 1.25, 9), textcoords="offset points", color=TINTA, fontsize=tam, va="bottom")


def a_rejilla(src, ref, orden=1):
    M = np.linalg.inv(src.affine) @ ref.affine
    return ndi.affine_transform(np.asanyarray(src.dataobj).squeeze().astype(float), M[:3, :3], M[:3, 3],
                                output_shape=ref.shape[:3], order=orden)


def axial(v, k):   # radiológico: derecha del paciente a la izquierda
    return v[::-1, :, k].T


def coronal(v, j):
    return v[::-1, j, :].T


def capa(ax, d, color, vmax, ext, umbral=0.0):
    a = np.clip((np.abs(d) - umbral) / (vmax - umbral), 0, 1)
    rgba = np.zeros(d.shape + (4,)); rgba[..., :3] = matplotlib.colors.to_rgb(color); rgba[..., 3] = np.where(np.abs(d) > umbral, 0.35 + 0.6 * a, 0)
    ax.imshow(rgba, origin="lower", extent=ext, interpolation="nearest")


LANG = "es"


def main(CASO, AFNI, OUT, lang="es"):
    global LANG; LANG = lang
    anat = nb.load(f"{CASO}/anat.nii.gz"); T1 = anat.get_fdata(); zx, zy, zz = anat.header.get_zooms()[:3]
    par = lambda n: nb.load(f"{CASO}/mapas/t_{n}_par.nii.gz").get_fdata()
    verbos, dedos = par("verbos"), par("dedos")
    crudo = a_rejilla(nb.load(f"{CASO}/mapas/t_verbos.nii.gz"), anat, 0)
    tsnr = a_rejilla(nb.load(f"{AFNI}/TSNR.sub_07_ses_test+orig.HEAD"), anat)
    rois = nb.load(f"{CASO}/lateralidad/rois_t1.nii.gz").get_fdata().round()
    dens = {h: nb.load(f"{CASO}/tractos/densidad_{h}.nii.gz").get_fdata() for h in ["CST_izq", "CST_der", "AF_izq", "AF_der"]}
    les = nb.load(f"{CASO}/bisturi/lesion.nii.gz").get_fdata() > 0.5

    cerebro = ndi.binary_fill_holes(ndi.binary_opening(T1 > np.percentile(T1[T1 > 0], 40), iterations=2))
    lab, n = ndi.label(cerebro); cerebro = lab == (np.argmax(np.bincount(lab.ravel())[1:]) + 1)
    ii, jj, kk = np.nonzero(cerebro)
    # corte del mapa de lenguaje: el pico de verbos en el hemisferio izquierdo
    TC = 3.35   # t crítico de p < 0.001 bilateral con los gl de este modelo
    verbos, dedos, crudo = [np.where(m > TC, m, 0) for m in (verbos, dedos, crudo)]
    # corte de lenguaje: donde más mapa cae dentro de las ROIs frontales y temporoparietales
    pk = int(np.argmax([((verbos[..., k] > 0) & (rois[..., k] > 0)).sum() for k in range(T1.shape[2])]))
    li, lj, lk = [int(round(c)) for c in ndi.center_of_mass(les)]
    nx, ny = T1.shape[0], T1.shape[1]
    ext_ax = [0, nx * zx, 0, ny * zy]; ext_co = [0, nx * zx, 0, T1.shape[2] * zz]
    x0, x1 = (nx - 1 - ii.max()) * zx - 6, (nx - 1 - ii.min()) * zx + 6
    y0, y1 = jj.min() * zy - 6, jj.max() * zy + 6
    z0, z1 = kk.min() * zz - 6, kk.max() * zz + 6
    g = lambda s: np.where(s > 0, s, np.nan)
    gris = dict(cmap="gray", origin="lower", interpolation="bilinear", vmin=0, vmax=np.percentile(T1[cerebro], 99.5))

    fig = plt.figure(figsize=(16, 9.4), dpi=150, facecolor=FONDO)
    W, H, gx, top = 0.232, 0.40, 0.012, 0.93
    caja = lambda c, f: fig.add_axes([0.012 + c * (W + gx), top - H - f * (H + 0.07), W, H])
    axs = [caja(c, f) for f in range(2) for c in range(4)]
    titulos = (["1  T1 convertido", "2  tSNR del BOLD", "3  GLM, p < 0.001", "4  Recorte al parénquima",
                "5  ROIs de lenguaje en el paciente", "6  CST y arqueado", "7  Bisturí virtual", "8  Serie DICOM 9100"]
               if LANG == "es" else
               ["1  Converted T1", "2  BOLD tSNR", "3  GLM, p < 0.001", "4  Clipped to parenchyma",
                "5  Language ROIs in the patient", "6  CST and arcuate", "7  Virtual scalpel", "8  DICOM series 9100"])

    def base(ax, plano="ax", k=pk):
        sl = axial(T1, k) if plano == "ax" else coronal(T1, k)
        ax.imshow(g(sl), extent=ext_ax if plano == "ax" else ext_co, **gris)
        if plano == "ax": ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
        else: ax.set_xlim(x0, x1); ax.set_ylim(z0, z1)

    base(axs[0])
    base(axs[1]); t = np.where(axial(ndi.binary_dilation(cerebro, iterations=3), pk) & (axial(T1, pk) > 0), axial(tsnr, pk), np.nan)
    axs[1].imshow(t, origin="lower", extent=ext_ax, cmap=LinearSegmentedColormap.from_list("t", ["#0d2a2e", TEAL, "#d6f3f4"]), vmin=0, vmax=np.nanpercentile(t, 99), interpolation="bilinear")
    base(axs[2]); capa(axs[2], axial(crudo, pk), AMBAR, 10, ext_ax)
    base(axs[3]); quitado = (axial(crudo, pk) > 0) & ~(axial(verbos, pk) > 0)
    capa(axs[3], quitado * 10.0, "#8fb4c4", 10, ext_ax); capa(axs[3], np.clip(axial(verbos, pk), 0, None), AMBAR, 10, ext_ax)
    base(axs[4]); r = axial(rois, pk)
    for lv, col in [(1, TEAL), (2, TEAL), (3, "#7fc8cf"), (4, "#7fc8cf")]:
        if (r == lv).any(): axs[4].contour(r == lv, levels=[0.5], colors=[col], linewidths=2, extent=ext_ax, origin="lower")
    capa(axs[4], np.clip(axial(verbos, pk), 0, None), AMBAR, 10, ext_ax)
    cj = int(np.mean([np.nonzero(dens["CST_izq"])[1].mean(), np.nonzero(dens["CST_der"])[1].mean()]))
    base(axs[5], "co", cj)
    for h, col in [("CST_izq", TEAL), ("CST_der", TEAL), ("AF_izq", AMBAR), ("AF_der", AMBAR)]:
        d = coronal(dens[h], cj); capa(axs[5], d, col, np.percentile(dens[h][dens[h] > 0], 95), ext_co, 0.5)
    base(axs[6], k=lk)
    dist = ndi.distance_transform_edt(~les, sampling=(zx, zy, zz))
    capa(axs[6], np.clip(axial(dedos, lk), 0, None), TEAL, 9, ext_ax)
    capa(axs[6], axial(dens["CST_izq"], lk), TEAL, np.percentile(dens["CST_izq"][dens["CST_izq"] > 0], 95), ext_ax, 0.5)
    for mm, col in [(5, ROJO), (10, AMBAR)]:
        axs[6].contour(axial(dist, lk) <= mm, levels=[0.5], colors=[col], linewidths=1, linestyles="--", extent=ext_ax, origin="lower")
    capa(axs[6], axial(les, lk) * 1.0, ROJO, 1, ext_ax)
    archivos = sorted(glob.glob(f"{CASO}/dicom/9100_color/*.dcm"))
    zs = [float(pydicom.dcmread(f, stop_before_pixels=True).ImagePositionPatient[2]) for f in archivos]
    zles = (anat.affine @ np.r_[li, lj, lk, 1])[2]
    dcm = pydicom.dcmread(archivos[int(np.argmin(np.abs(np.array(zs) - zles)))])
    ps = [float(p) for p in dcm.PixelSpacing]
    img = dcm.pixel_array
    axs[7].imshow(img, extent=[0, img.shape[1] * ps[1], img.shape[0] * ps[0], 0], interpolation="bilinear")
    bb = np.nonzero(img.sum(-1) > 30); axs[7].set_xlim(bb[1].min() * ps[1] - 6, bb[1].max() * ps[1] + 6); axs[7].set_ylim(bb[0].max() * ps[0] + 6, bb[0].min() * ps[0] - 6)

    for a, t in zip(axs, titulos):
        a.set_facecolor(FONDO); a.set_xticks([]); a.set_yticks([]); a.set_aspect("equal", adjustable="datalim")
        for s in a.spines.values(): s.set_visible(False)
        titulo(a, t, 14)
    axs[0].text(0.02, 0.98, "D" if LANG == "es" else "R", transform=axs[0].transAxes, color=TENUE, fontsize=12, va="top")
    fig.savefig(OUT, facecolor=FONDO, dpi=150, bbox_inches="tight", pad_inches=0.15); print(OUT, f"corte de lenguaje z={pk}, lesión z={lk}")


if __name__ == "__main__":
    main(*sys.argv[1:5])

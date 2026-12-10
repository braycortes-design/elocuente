"""Cómo se analiza el BOLD, con datos reales (OpenNeuro ds000114 sub-07, CC0; generación encubierta de verbos, TR 2.5 s).

  python bold.py senal  CARPETA_AFNI CUADROS/      corte del EPI volumen a volumen + la señal del pico dibujándose
  python bold.py pasos  CARPETA_AFNI DATOS SALIDA.png [es|en]  EPI alineado, tSNR, mapa t y mapa final en el mismo corte del T1

CARPETA_AFNI: salida de afni_proc del caso de demostración; DATOS: demo/reporte/datos (anat y mapas t en el T1).
"""
import sys, os, numpy as np, nibabel as nb, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap
from scipy import ndimage as ndi

FUENTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes", "AtkinsonHyperlegibleNext.ttf")
fm.fontManager.addfont(FUENTE); plt.rcParams["font.family"] = fm.FontProperties(fname=FUENTE).get_name()
FONDO, TINTA, TENUE, REJ, LINEA = "#0a0f12", "#dfe6e9", "#8a979d", "#1c252a", "#2a353b"
SENAL, MODELO = "#2fa3ae", "#d9822a"
TR = 2.5


def titulo(ax, t, tam):
    """Número de panel en gris tenue y nombre en tinta, como lámina de atlas."""
    n, _, nombre = t.partition("  ")
    ax.annotate(n, xy=(0, 1), xycoords="axes fraction", xytext=(0, 9), textcoords="offset points", color=TENUE, fontsize=tam - 1.5, va="bottom")
    ax.annotate(nombre, xy=(0, 1), xycoords="axes fraction", xytext=(tam * 1.25, 9), textcoords="offset points", color=TINTA, fontsize=tam, va="bottom")


def pico(AFNI):
    """Serie del vóxel que más sigue a la tarea (27 vóxeles alrededor), su modelo y su posición."""
    img = nb.load(f"{AFNI}/pb01.sub_07_ses_test.r01.tshift+orig.HEAD")
    y = img.get_fdata(); x = np.loadtxt(f"{AFNI}/ideal_verbos.1D"); n = min(len(x), y.shape[-1]); y, x = y[..., :n], x[:n]
    media = y.mean(-1); masc = media > 0.25 * media.max()
    base = np.c_[np.ones(n), np.linspace(-1, 1, n), np.linspace(-1, 1, n) ** 2]
    quita = lambda v: v - base @ (np.linalg.pinv(base) @ v)
    R = 100 * (y[masc] / media[masc, None] - 1); R = R - (R @ np.linalg.pinv(base).T) @ base.T
    xr = quita(x); r = R @ xr / (np.linalg.norm(R, axis=1) * np.linalg.norm(xr) + 1e-9)
    i, j, k = np.unravel_index(np.flatnonzero(masc.ravel())[np.argmax(r)], masc.shape)
    s = quita((100 * (y[i-1:i+2, j-1:j+2, k-1:k+2] / media[i-1:i+2, j-1:j+2, k-1:k+2, None] - 1)).reshape(-1, n).mean(0))
    return img, y, (i, j, k), s, (xr @ s) / (xr @ xr) * xr, float(r.max())


def corte_axial(img, datos, ijk):
    """Corte axial en orientación radiológica (derecha del paciente a la izquierda) que pasa por ijk."""
    can = nb.as_closest_canonical(nb.Nifti1Image(datos, img.affine))
    mundo = img.affine @ np.r_[ijk, 1]; c = np.linalg.inv(can.affine) @ mundo
    ci, cj, ck = np.round(c[:3]).astype(int)
    vol = np.asanyarray(can.dataobj)
    return vol[::-1, :, ck].swapaxes(0, 1), (vol.shape[0] - 1 - ci, cj)


def estilo(ax):
    ax.set_facecolor(FONDO)
    for e in ["top", "right", "left"]: ax.spines[e].set_visible(False)
    ax.spines["bottom"].set_color(LINEA); ax.tick_params(colors=TENUE, labelsize=12, length=0, pad=7)
    ax.grid(axis="y", color=REJ, lw=1); ax.set_axisbelow(True)


def senal(AFNI, OUT):
    os.makedirs(OUT, exist_ok=True)
    img, y, ijk, s, modelo, r = pico(AFNI); n = len(s); t = np.arange(n) * TR
    epi, (cx, cy) = corte_axial(img, y, ijk)
    v0, v1 = np.percentile(epi[..., 0][epi[..., 0] > 0], [2, 99.5])
    on = np.loadtxt(f"{AFNI}/../stim/verbos.1D").ravel()
    fig = plt.figure(figsize=(16, 5.2), dpi=110); fig.patch.set_facecolor(FONDO)
    axi = fig.add_axes([0.012, 0.06, 0.25, 0.88]); axs = fig.add_axes([0.33, 0.16, 0.655, 0.66])
    axi.set_facecolor(FONDO); axi.axis("off")
    im = axi.imshow(epi[..., 0], cmap="gray", vmin=v0, vmax=v1, origin="lower", interpolation="nearest")
    for d in (-1, 1):
        axi.plot([cx + d * 3, cx + d * 7], [cy, cy], color=SENAL, lw=2, solid_capstyle="round")
        axi.plot([cx, cx], [cy + d * 3, cy + d * 7], color=SENAL, lw=2, solid_capstyle="round")
    axi.text(0.03, 0.97, "D", transform=axi.transAxes, color=TENUE, fontsize=12, va="top")
    estilo(axs)
    for o in on: axs.axvspan(o, o + 30, color="#ffffff", alpha=0.035, lw=0)
    axs.axhline(0, color=LINEA, lw=1)
    axs.plot(t, modelo, color=MODELO, lw=2, label="Modelo: bloque de tarea × respuesta hemodinámica")
    axs.plot(t, s, color=SENAL, lw=1.2, alpha=0.16)
    traz, = axs.plot([], [], color=SENAL, lw=2, solid_joinstyle="round", label="Señal BOLD del vóxel marcado")
    cur = axs.axvline(0, color=TENUE, lw=1, alpha=0.6); pt, = axs.plot([], [], "o", ms=8, color=SENAL, mec=FONDO, mew=2)
    axs.set_xlim(0, t[-1]); lim = np.abs(s).max() * 1.1; axs.set_ylim(-lim, lim)
    axs.set_xlabel("segundos", color=TENUE, fontsize=12, labelpad=6); axs.set_ylabel("% de cambio", color=TENUE, fontsize=12, labelpad=8)
    axs.text(on[0] + 15, lim * 0.9, "tarea", color=TENUE, fontsize=12, ha="center", va="top")
    axs.text(on[0] + 45, lim * 0.9, "reposo", color=TENUE, fontsize=12, ha="center", va="top")
    axs.legend(loc="lower left", bbox_to_anchor=(0, 1.04), ncol=2, frameon=False, fontsize=12.5, labelcolor=TINTA, handlelength=2.2, borderaxespad=0)
    for f in range(n):
        im.set_data(epi[..., f]); traz.set_data(t[:f + 1], s[:f + 1]); cur.set_xdata([t[f]]); pt.set_data([t[f]], [s[f]])
        fig.savefig(f"{OUT}/b_{f:04d}.png", facecolor=FONDO)
    print("r del pico", round(r, 2), "cuadros", n, "corte", ijk)


def a_rejilla(src, ref):
    """Remuestrea src a la rejilla de ref por coordenadas de mundo (lineal)."""
    M = np.linalg.inv(src.affine) @ ref.affine
    return ndi.affine_transform(np.asanyarray(src.dataobj).squeeze().astype(float), M[:3, :3], M[:3, 3], output_shape=ref.shape[:3], order=1)


def pasos(AFNI, DATOS, OUT, lang="es"):
    anat = nb.load(f"{DATOS}/anat.nii.gz"); tv = nb.load(f"{DATOS}/t_verbos.nii.gz")
    T1 = np.asanyarray(anat.dataobj).astype(float)
    T = a_rejilla(tv, anat)                                               # mapa final (con umbral y recorte)
    st = nb.load(f"{AFNI}/stats.sub_07_ses_test_REML+orig.HEAD")
    k_t = st.header.get_volume_labels().index("verbos#0_Tstat")
    Tc = a_rejilla(nb.Nifti1Image(np.asanyarray(st.dataobj)[..., k_t], st.affine), anat)   # t completo, sin umbral
    epi = a_rejilla(nb.load(f"{AFNI}/final_epi_vr_base_min_outlier+orig.HEAD"), anat)
    tsnr = a_rejilla(nb.load(f"{AFNI}/TSNR.sub_07_ses_test+orig.HEAD"), anat)
    pk = np.unravel_index(np.argmax(np.where(np.isfinite(T), T, 0)), T.shape)
    cortes = {k: corte_axial(anat, v, pk)[0] for k, v in dict(T1=T1, T=T, Tc=Tc, epi=epi, tsnr=tsnr).items()}
    umbral = 3.35
    t1 = cortes["T1"]; cerebro = ndi.binary_fill_holes(t1 > np.percentile(t1[t1 > 0], 8))
    filas, cols = np.where(cerebro); m_ = 6
    r0, r1, c0, c1 = max(filas.min() - m_, 0), filas.max() + m_, max(cols.min() - m_, 0), cols.max() + m_
    rec = lambda v: v[r0:r1, c0:c1]
    cortes = {k: rec(v) for k, v in cortes.items()}; cerebro = rec(cerebro); t1 = cortes["T1"]
    zoom = nb.as_closest_canonical(anat).header.get_zooms()[:3]; aspecto = zoom[1] / zoom[0]
    fig = plt.figure(figsize=(16, 5.6), dpi=200); fig.patch.set_facecolor(FONDO)
    W_, G_ = 0.235, 0.012; x0 = (1 - 4 * W_ - 3 * G_) / 2
    axs = [fig.add_axes([x0 + i * (W_ + G_), 0.2, W_, 0.66]) for i in range(4)]
    kw = dict(origin="lower", interpolation="bilinear", aspect=aspecto)
    def gris(a, v, p0=1, p1=99.5):
        a.imshow(np.where(cerebro, v, np.nan), cmap="gray", vmin=np.nanpercentile(v[cerebro], p0), vmax=np.nanpercentile(v[cerebro], p1), **kw)
    seq = LinearSegmentedColormap.from_list("frio", ["#0b2b30", "#1f8f9a", "#7ff0e6", "#eafffb"])
    div = LinearSegmentedColormap.from_list("div", ["#3b7fd4", "#16222a", "#16222a", "#e08a2a"])
    amb = LinearSegmentedColormap.from_list("amb", ["#b8560f", "#ffc35a"])
    gris(axs[0], cortes["epi"], 4, 99.7)
    ts = np.ma.masked_where(~cerebro, cortes["tsnr"])
    tsnr_im = axs[1].imshow(ts, cmap=seq, vmin=0, vmax=np.percentile(cortes["tsnr"][cerebro], 98), **kw)
    gris(axs[2], t1); tt = np.ma.masked_where(~cerebro | ~np.isfinite(cortes["Tc"]), cortes["Tc"])
    t_im = axs[2].imshow(tt, cmap=div, vmin=-8, vmax=8, alpha=0, **kw)          # sólo para la barra de color
    tv_ = np.nan_to_num(cortes["Tc"]); rg = div(np.clip((tv_ + 8) / 16, 0, 1))
    rg[..., 3] = np.where(cerebro, 0.1 + 0.85 * np.clip(np.abs(tv_) / 6, 0, 1), 0); axs[2].imshow(rg, **kw)
    gris(axs[3], t1)
    tf = np.nan_to_num(cortes["T"]); alfa = np.clip((tf - umbral) / 5, 0, 1) ** 1.5
    rgba = amb(np.clip((tf - umbral) / 5, 0, 1)); rgba[..., 3] = np.where(tf >= umbral, 0.35 + 0.65 * alfa, 0)
    axs[3].imshow(rgba, **kw)
    nombres = (["1  EPI alineado al T1", "2  tSNR", "3  t de verbos, sin umbral", "4  t > 3.35, p < 0.001"] if lang == "es" else
               ["1  EPI aligned to T1", "2  tSNR", "3  Verb t, unthresholded", "4  t > 3.35, p < 0.001"])
    for a, nom in zip(axs, nombres):
        a.set_facecolor(FONDO); a.set_xticks([]); a.set_yticks([]); [sp.set_visible(False) for sp in a.spines.values()]
        titulo(a, nom, 13.5)
    axs[0].text(0.03, 0.97, "D" if lang == "es" else "R", transform=axs[0].transAxes, color=TENUE, fontsize=12, va="top")
    for a, im_, ticks in [(axs[1], tsnr_im, None), (axs[2], t_im, [-8, -4, 0, 4, 8])]:
        bb = a.get_position(); cax = fig.add_axes([bb.x0 + bb.width * 0.1, 0.11, bb.width * 0.8, 0.025])
        cb = fig.colorbar(matplotlib.cm.ScalarMappable(norm=im_.norm, cmap=im_.cmap), cax=cax, orientation="horizontal", ticks=ticks)
        cb.outline.set_visible(False); cb.ax.tick_params(colors=TENUE, labelsize=11, length=0)
    fig.savefig(OUT, facecolor=FONDO); print(OUT, "corte por el pico", pk)


if __name__ == "__main__":
    {"senal": lambda: senal(sys.argv[2], sys.argv[3]), "pasos": lambda: pasos(*sys.argv[2:6])}[sys.argv[1]]()

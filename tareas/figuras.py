"""Figuras sobre el T1 del propio paciente.
- Umbral transparente (Taylor et al. 2023, NeuroImage 274:120138): lo que pasa p<0.001 bilateral
  y el tamaño mínimo de clúster va opaco con contorno; lo que queda debajo se ve atenuado.
- Convención radiológica: la derecha del paciente (D) a la izquierda de la imagen.
- El mapa se recorta al cerebro del T1 (no a la máscara del EPI, más holgada con vóxeles grandes).
"""
import os, json
import numpy as np, nibabel as nib
from scipy import ndimage, stats
from nilearn.image import resample_img, resample_to_img
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

AQUI = os.path.dirname(os.path.abspath(__file__))
for w in ("Regular", "Bold"):
    fm.fontManager.addfont(f"{AQUI}/fuentes/NunitoSans-{w}.ttf")
plt.rcParams["font.family"] = "Nunito Sans Static"

BG = "#0a0a0b"
PALETA = ["#ff5a3c", "#3ddc84", "#4aa8ff", "#ffc53d", "#c77dff", "#2ee6d6"]
P = 0.001
MINVOX = 20          # vóxeles de 2 mm = 160 mm³


def vol3(img):
    a = np.asarray(img.dataobj)
    return a.reshape(img.shape[:3] + (-1,)) if a.ndim > 3 else a[..., None]


def preparar(res, conds, df):
    """Carga y lleva todo a una rejilla de 1 mm RAS. Devuelve un dict con arrays y picos."""
    tthr = stats.t.isf(P / 2, df)
    anat = nib.as_closest_canonical(nib.load(f"{res}/anat.nii.gz"))
    anat = nib.Nifti1Image(vol3(anat)[..., 0].astype(np.float32), anat.affine)
    grid = nib.as_closest_canonical(resample_img(anat, target_affine=np.eye(3), interpolation="continuous",
                                                 force_resample=True, copy_header=True))
    A = grid.get_fdata()
    st = nib.load(f"{res}/stats.nii.gz"); SD = vol3(st)
    m2 = nib.load(f"{res}/mascara.nii.gz"); m2 = nib.Nifti1Image((vol3(m2)[..., 0] > 0).astype(np.float32), m2.affine)
    rs = lambda arr, aff, interp: resample_to_img(nib.Nifti1Image(arr.astype(np.float32), aff), grid,
                                                  interpolation=interp, force_resample=True, copy_header=True).get_fdata()
    tmaps, sig = [], []
    for c in conds:
        tv = SD[..., c["it"]] * (m2.get_fdata() > 0)
        lab, n = ndimage.label(tv > tthr, structure=ndimage.generate_binary_structure(3, 2))
        sizes = ndimage.sum(np.ones_like(lab), lab, index=range(1, n + 1)) if n else []
        keep = np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s >= MINVOX])
        tmaps.append(rs(tv, st.affine, "continuous"))
        sig.append(rs(keep, st.affine, "nearest") > 0.5)
    T, S = np.stack(tmaps), np.stack(sig)
    M = rs(m2.get_fdata(), m2.affine, "nearest") > 0.5
    B = ndimage.binary_fill_holes(A > 0.05 * A.max())
    B = ndimage.binary_opening(B, iterations=2)
    lab, n = ndimage.label(B); B = lab == (np.argmax(np.bincount(lab.ravel())[1:]) + 1)
    B = ndimage.binary_dilation(B, iterations=1)
    M &= B; S &= B[None]
    picos = {}
    centro = [int(v) for v in np.array(np.nonzero(B)).mean(1)]
    for k, c in enumerate(conds):
        if not S[k].any():
            picos[c["nombre"]] = dict(significativo=False, cortes=centro); continue
        tt = np.where(S[k], T[k], -np.inf)
        ijk = np.unravel_index(np.argmax(tt), tt.shape)
        lab, _ = ndimage.label(S[k]); comp = lab == lab[ijk]
        cortes = [int(np.argmax(comp.sum(axis=tuple(x for x in range(3) if x != ax)))) for ax in range(3)]
        ras = nib.affines.apply_affine(grid.affine, ijk)
        picos[c["nombre"]] = dict(significativo=True, t=round(float(T[k][ijk]), 2), vol_mm3=int(comp.sum()),
                                  vol_total_mm3=int(S[k].sum()),
                                  hemisferio="izquierdo" if ras[0] < 0 else "derecho",
                                  ras_escaner_mm=[round(float(v), 1) for v in ras], cortes=cortes)
    return dict(A=A, T=T, S=S, M=M, B=B, tthr=tthr, picos=picos, aff=grid.affine)


def render(res, out, conds, df, titulo=""):
    os.makedirs(out, exist_ok=True)
    for k, c in enumerate(conds):
        c["color"] = PALETA[k % len(PALETA)]
    d = preparar(res, conds, df)
    A, T, S, M, B, TTHR = d["A"], d["T"], d["S"], d["M"], d["B"], d["tthr"]
    picos = d["picos"]
    lo, hi = np.percentile(A[B], [1, 99.5])
    bm = ndimage.find_objects(B.astype(int))[0]
    cc = [(s.start + s.stop) // 2 for s in bm]
    half = max(s.stop - s.start for s in bm) // 2 + 6
    bb = tuple(slice(max(ci - half, 0), ci + half) for ci in cc)
    hexrgb = lambda h: np.array([int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    COLS = np.stack([hexrgb(c["color"]) for c in conds])

    def corte(plano, idx):
        sl = {"ax": (slice(None), slice(None), idx), "cor": (slice(None), idx, slice(None)),
              "sag": (idx, slice(None), slice(None))}[plano]
        crop = {"ax": (bb[0], bb[1]), "cor": (bb[0], bb[2]), "sag": (bb[1], bb[2])}[plano]
        fix = lambda x: np.flip(x.T, axis=1)   # ax/cor: radiológica; sag: anterior a la izquierda
        g = fix(np.clip((A[sl][crop] - lo) / (hi - lo), 0, 1))
        t = np.stack([fix(x) for x in T[(slice(None),) + sl][(slice(None),) + crop]])
        s = np.stack([fix(x) for x in S[(slice(None),) + sl][(slice(None),) + crop]])
        m = fix(M[sl][crop])
        win = np.argmax(t, axis=0); tw = np.take_along_axis(t, win[None], 0)[0]
        sw = np.take_along_axis(s, win[None], 0)[0]
        a = np.clip((tw - 1.5) / (TTHR - 1.5), 0, 1) ** 2 * 0.45
        a = np.where(sw, 0.88, a) * m
        ov = np.zeros(g.shape + (4,)); ov[..., :3] = COLS[win]; ov[..., 3] = a
        return g, ov, s

    def dibuja(ax, plano, idx, letras=True):
        g, ov, s = corte(plano, idx)
        ax.imshow(g, cmap="gray", origin="lower", interpolation="bilinear")
        ax.imshow(ov, origin="lower", interpolation="bilinear")
        for k in range(len(conds)):
            if s[k].any():
                ax.contour(ndimage.gaussian_filter(s[k].astype(float), 0.6), levels=[0.5],
                           colors=[conds[k]["color"]], linewidths=0.9)
        ax.set_axis_off()
        if letras and plano in ("ax", "cor"):
            h, w = g.shape
            ax.text(6, h - 8, "D", color="#bbbbbb", fontsize=10, va="top")
            ax.text(w - 6, h - 8, "I", color="#bbbbbb", fontsize=10, va="top", ha="right")

    def leyenda(fig, y, paso=0.12):
        x = 0.5 - paso * (len(conds) - 1) / 2
        for k, c in enumerate(conds):
            fig.patches.append(matplotlib.patches.Circle((x + paso * k - 0.035, y), 0.007, color=c["color"],
                                                         transform=fig.transFigure, figure=fig))
            fig.text(x + paso * k - 0.022, y, c["nombre"], color=c["color"], fontsize=17, ha="left",
                     va="center", fontweight="bold")

    # figura 1: cortes axiales con todas las condiciones
    zs = [p["cortes"][2] for p in picos.values() if p.get("significativo")] or [cc[2]]
    z_sl = np.linspace(min(zs) - 6, min(max(zs) + 6, bm[2].stop - 10), 8).round().astype(int)
    if z_sl[-1] - z_sl[0] < 28:   # si todo cae en pocos cortes, abre el rango
        z_sl = np.linspace(min(zs) - 18, min(max(zs) + 14, bm[2].stop - 10), 8).round().astype(int)
    fig, axs = plt.subplots(2, 4, figsize=(16, 8.6), facecolor=BG)
    for ax, z in zip(axs.flat, z_sl):
        dibuja(ax, "ax", z)
    fig.subplots_adjust(left=0.005, right=0.995, top=0.91, bottom=0.005, wspace=0.01, hspace=0.01)
    leyenda(fig, 0.955)
    fig.savefig(f"{out}/1_mapa_axial.png", dpi=150, facecolor=BG); plt.close(fig)

    # figura 2: tres planos por el clúster principal de cada condición
    n = len(conds)
    fig, axs = plt.subplots(n, 3, figsize=(13.5, 4.73 * n), facecolor=BG, squeeze=False)
    for r, c in enumerate(conds):
        p = picos[c["nombre"]]; i, j, k = p["cortes"]
        dibuja(axs[r, 0], "ax", k); dibuja(axs[r, 1], "cor", j); dibuja(axs[r, 2], "sag", i, letras=False)
        axs[r, 0].set_title(c["nombre"], color=c["color"], fontsize=17, fontweight="bold", loc="left", pad=6)
        txt = f"t máx {p['t']:.1f}  ·  {p['vol_mm3'] / 1000:.1f} mL" if p["significativo"] else "sin foco sobre el umbral visual"
        axs[r, 2].set_title(txt, color="#cfcfcf", fontsize=12, loc="right", pad=8)
    fig.subplots_adjust(left=0.005, right=0.995, top=1 - 0.035 * 3 / n, bottom=0.005, wspace=0.01, hspace=0.06 * 3 / n)
    fig.savefig(f"{out}/2_tres_planos.png", dpi=150, facecolor=BG); plt.close(fig)

    # miniatura para el índice
    fig, ax = plt.subplots(figsize=(4, 4), facecolor=BG)
    zmid = int(np.median(zs)); dibuja(ax, "ax", zmid, letras=False)
    fig.subplots_adjust(0, 0, 1, 1); fig.savefig(f"{out}/miniatura.png", dpi=90, facecolor=BG); plt.close(fig)

    meta = dict(umbral_t=float(TTHR), corregido=False, p_bilateral=P, gl=df, min_cluster_mm3=MINVOX * 8, picos=picos)
    json.dump(meta, open(f"{out}/picos.json", "w"), indent=2, ensure_ascii=False)
    return meta

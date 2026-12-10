#!/usr/bin/env python3
"""Paso 3 de la suite: tractografía dirigida por atlas (CST y fascículo arqueado, ambos lados).

Cadena (todo abierto, corre en Linux ARM64 o x86-64):
  1. Máscara (median_otsu) y tensor: FA para registrar y para el criterio de parada.
  2. FA -> FMRIB58 (FSL flirt + fnirt) e inversa: el atlas JHU de tractos cae en el espacio de difusión.
  3. CSD (Tournier 2007) con respuesta automática y tractografía probabilística sembrada dentro de cada
     tracto del atlas (probabilidad > 25 %).
  4. Filtro anatómico: la fibra debe quedarse en el territorio del tracto y tocar sus dos extremos
     (CST: tronco y corteza; arqueado: frontal y temporal).
  5. Registro rígido b0 -> T1 (DIPY, información mutua) para entregar las fibras en el espacio del T1 del
     paciente, el mismo de los mapas fMRI y de la neuronavegación.
Salida: .tck por tracto (mm del T1), mapa de densidad NIfTI por tracto en la rejilla del T1, metricas.json.

Uso: python p3_tractos.py --dwi dwi.nii.gz --bval dwi.bval --bvec dwi.bvec --t1 t1.nii.gz --salida DIR
     [--shell 2000] (capa para la CSD en datos multicapa) [--hilos 16]
"""
import argparse
import json
import os
import subprocess

import nibabel as nib
import numpy as np
from dipy.align.imaffine import AffineRegistration, MutualInformationMetric, transform_centers_of_mass
from dipy.align.transforms import RigidTransform3D, TranslationTransform3D
from dipy.core.gradients import gradient_table
from dipy.data import default_sphere
from dipy.direction import ProbabilisticDirectionGetter, peaks_from_model
from dipy.io.gradients import read_bvals_bvecs
from dipy.reconst.csdeconv import ConstrainedSphericalDeconvModel, auto_response_ssst
from dipy.reconst.dti import TensorModel
from dipy.segment.mask import median_otsu
from dipy.tracking import utils
from dipy.tracking.local_tracking import LocalTracking
from dipy.tracking.stopping_criterion import ThresholdStoppingCriterion
from dipy.tracking.streamline import Streamlines, length, transform_streamlines
from scipy.ndimage import binary_dilation
from nibabel.streamlines import Tractogram, save as guardar_fibras

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
JHU = f"{FSL}/data/atlases/JHU/JHU-ICBM-tracts-prob-1mm.nii.gz"
FA_MNI = f"{FSL}/data/standard/FMRIB58_FA_1mm.nii.gz"
# índice en el atlas JHU, eje y lado de los extremos que la fibra debe tocar, largo mínimo (mm)
TRACTOS = {
    "CST_izq": (2, [("z", "bajo"), ("z", "alto")], 60),
    "CST_der": (3, [("z", "bajo"), ("z", "alto")], 60),
    "AF_izq": (18, [("y", "alto"), ("z", "bajo")], 40),
    "AF_der": (19, [("y", "alto"), ("z", "bajo")], 40),
}


def sh(cmd):
    env = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:" + os.environ["PATH"])
    subprocess.run(cmd, shell=True, check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def registrar_rigido(fijo, afin_fijo, movil, afin_movil):
    """Devuelve A tal que mundo_movil = A @ mundo_fijo."""
    reg = AffineRegistration(metric=MutualInformationMetric(32), level_iters=[1000, 200, 50],
                             sigmas=[3.0, 1.0, 0.0], factors=[4, 2, 1])
    c = transform_centers_of_mass(fijo, afin_fijo, movil, afin_movil)
    t = reg.optimize(fijo, movil, TranslationTransform3D(), None, afin_fijo, afin_movil, starting_affine=c.affine)
    r = reg.optimize(fijo, movil, RigidTransform3D(), None, afin_fijo, afin_movil, starting_affine=t.affine)
    return r.affine


def toca(sl_vox, region):
    i = np.clip(np.round(sl_vox).astype(int), 0, np.array(region.shape) - 1)
    return region[i[:, 0], i[:, 1], i[:, 2]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dwi", required=True); ap.add_argument("--bval", required=True); ap.add_argument("--bvec", required=True)
    ap.add_argument("--t1", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--shell", type=float, default=None); ap.add_argument("--hilos", type=int, default=16)
    ap.add_argument("--max_fibras", type=int, default=3000)
    ap.add_argument("--densidad", type=int, default=3, help="semillas por eje y voxel (3 = 27 por voxel)")
    ap.add_argument("--dentro", type=float, default=0.75, help="fracción mínima de puntos dentro del territorio")
    ap.add_argument("--marco", help="T1 cartesiano de AFNI (anat_final): entrega fibras en su marco, igual que los mapas")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    S = lambda n: os.path.join(a.salida, n)  # noqa: E731

    img = nib.load(a.dwi)
    data = np.asanyarray(img.dataobj).astype(np.float32)
    afin = img.affine
    bvals, bvecs = read_bvals_bvecs(a.bval, a.bvec)
    b0s = bvals < 50
    b0 = data[..., b0s].mean(-1)
    _, masc = median_otsu(b0, median_radius=3, numpass=2)
    nib.save(nib.Nifti1Image(b0.astype(np.float32), afin), S("b0.nii.gz"))

    # Tensor con b <= 1200 (la DKI de Philips trae b2000; el tensor se ajusta mejor con la capa baja).
    sel_dti = bvals <= 1200
    g_dti = gradient_table(bvals[sel_dti], bvecs=bvecs[sel_dti], b0_threshold=50)
    tfit = TensorModel(g_dti).fit(data[..., sel_dti], mask=masc)
    fa = np.nan_to_num(tfit.fa).astype(np.float32)
    nib.save(nib.Nifti1Image(fa, afin), S("fa.nii.gz"))
    print("FA lista", flush=True)

    # Atlas JHU al espacio de difusión.
    if not os.path.exists(S("jhu_en_dwi.nii.gz")):
        sh(f"flirt -in {S('fa.nii.gz')} -ref {FA_MNI} -omat {S('fa2mni.mat')} -dof 12")
        sh(f"fnirt --in={S('fa.nii.gz')} --aff={S('fa2mni.mat')} --config=FA_2_FMRIB58_1mm --cout={S('fa2mni_warp')}")
        sh(f"invwarp -w {S('fa2mni_warp')} -o {S('mni2fa_warp')} -r {S('fa.nii.gz')}")
        sh(f"applywarp -i {JHU} -r {S('fa.nii.gz')} -w {S('mni2fa_warp')} -o {S('jhu_en_dwi')} --interp=trilinear")
    jhu = np.asanyarray(nib.load(S("jhu_en_dwi.nii.gz")).dataobj).astype(np.float32) / 100.0
    print("Atlas en difusión", flush=True)

    # CSD sobre b0 + la capa elegida (la más alta si no se indica).
    capa = a.shell or float(np.max(bvals))
    sel = b0s | (np.abs(bvals - capa) < 100)
    g = gradient_table(bvals[sel], bvecs=bvecs[sel], b0_threshold=50)
    d_csd = data[..., sel]
    resp, ratio = auto_response_ssst(g, d_csd, roi_radii=10, fa_thr=0.7)
    orden = 8 if (~b0s[sel]).sum() >= 45 else 6
    csd = ConstrainedSphericalDeconvModel(g, resp, sh_order_max=orden)
    zona = masc & (jhu[..., [v[0] for v in TRACTOS.values()]].max(-1) > 0.01)
    zona = zona | (fa > 0.15) & masc
    pam = peaks_from_model(csd, d_csd, default_sphere, relative_peak_threshold=.5, min_separation_angle=25,
                           mask=zona, return_sh=True, parallel=True, num_processes=a.hilos)
    print(f"CSD lista (capa b={capa:.0f}, orden {orden}, razón respuesta {ratio:.2f})", flush=True)
    dg = ProbabilisticDirectionGetter.from_shcoeff(pam.shm_coeff, max_angle=30., sphere=default_sphere)
    alto = ThresholdStoppingCriterion(fa, 0.15)

    # b0 -> T1 (rígido) para entregar en el espacio del paciente.
    t1i = nib.load(a.t1)
    t1 = np.asanyarray(t1i.dataobj).astype(np.float32)
    A = registrar_rigido(t1, t1i.affine, np.where(masc, b0, 0), afin)
    np.savetxt(S("t1_a_dwi_mundo.txt"), A)
    dwi_a_t1 = np.linalg.inv(A)
    if a.marco:  # mismo vóxel, afín cartesiano: mundo_marco = afín_marco · inv(afín_T1) · mundo_T1
        mi = nib.load(a.marco)
        assert mi.shape[:3] == t1.shape, "el marco debe tener la rejilla del T1"
        dwi_a_t1 = mi.affine @ np.linalg.inv(t1i.affine) @ dwi_a_t1
        t1i = mi
    print("Registro b0 -> T1 listo", flush=True)

    inv_afin = np.linalg.inv(afin)
    metricas = {"capa_csd": capa, "orden_sh": orden, "voxel_dwi_mm": [round(float(z), 2) for z in img.header.get_zooms()[:3]],
                "direcciones_csd": int((~b0s[sel]).sum()), "tractos": {}}
    rng = np.random.default_rng(42)
    for nombre, (idx, ext, largo_min) in TRACTOS.items():
        prob = jhu[..., idx]
        semilla = (prob > 0.25) & masc
        territorio = binary_dilation((prob > 0.01) & masc, iterations=1)
        if semilla.sum() < 20:
            metricas["tractos"][nombre] = {"fibras": 0, "motivo": "territorio del atlas vacío"}
            continue
        regiones = []
        for eje, lado in ext:
            k = "xyz".index(eje)
            mundo = nib.affines.apply_affine(afin, np.argwhere(territorio))[:, k]
            corte = np.percentile(mundo, 20 if lado == "bajo" else 80)
            reg = np.zeros_like(territorio)
            pts = np.argwhere(territorio)
            elige = mundo <= corte if lado == "bajo" else mundo >= corte
            reg[tuple(pts[elige].T)] = True
            regiones.append(reg)
        semillas = utils.seeds_from_mask(semilla, afin, density=a.densidad)
        fibras = Streamlines(LocalTracking(dg, alto, semillas, afin, step_size=1.0, max_cross=1, random_seed=7))
        fibras = Streamlines([s for s in fibras if length(s) >= largo_min])
        buenas = []
        for s in fibras:
            v = nib.affines.apply_affine(inv_afin, s)
            if toca(v, territorio).mean() < a.dentro:
                continue
            if all(toca(v, r).any() for r in regiones):
                buenas.append(s)
        if len(buenas) > a.max_fibras:
            buenas = [buenas[i] for i in rng.choice(len(buenas), a.max_fibras, replace=False)]
        buenas = Streamlines(buenas)
        en_t1 = transform_streamlines(buenas, dwi_a_t1)
        guardar_fibras(Tractogram(en_t1, affine_to_rasmm=np.eye(4)), S(f"{nombre}.tck"))
        # Densidad en la rejilla del T1 (para distancias, DICOM y visor).
        dens = np.zeros(t1.shape, np.float32)
        if len(en_t1):
            pts = np.concatenate([np.asarray(s) for s in en_t1])
            v = np.round(nib.affines.apply_affine(np.linalg.inv(t1i.affine), pts)).astype(int)
            ok = np.all((v >= 0) & (v < np.array(t1.shape)), 1)
            np.add.at(dens, tuple(v[ok].T), 1)
        nib.save(nib.Nifti1Image(dens, t1i.affine), S(f"densidad_{nombre}.nii.gz"))
        fa_med = None
        if len(buenas):
            pts = np.concatenate([np.asarray(s) for s in buenas])
            v = np.clip(np.round(nib.affines.apply_affine(inv_afin, pts)).astype(int), 0, np.array(fa.shape) - 1)
            fa_med = round(float(fa[tuple(v.T)].mean()), 3)
        metricas["tractos"][nombre] = {"fibras": len(buenas), "candidatas": len(fibras), "semillas": int(len(semillas)),
                                       "largo_medio_mm": round(float(np.mean(length(buenas))), 1) if len(buenas) else None,
                                       "fa_media": fa_med, "vol_ml": round(float((dens > 0).sum()) * float(np.prod(t1i.header.get_zooms()[:3])) / 1000, 1)}
        print(nombre, metricas["tractos"][nombre], flush=True)
    json.dump(metricas, open(S("metricas.json"), "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()

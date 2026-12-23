#!/usr/bin/env python3
"""Paso 3 de la suite: tractografía dirigida por atlas (CST y fascículo arqueado, ambos lados).

Cadena (todo abierto, corre en Linux ARM64 o x86-64):
  0. FSL eddy: corrientes de Foucault, movimiento entre volúmenes y reemplazo de cortes con caída de
     señal (--repol); los bvecs salen rotados. Si hay un b0 con la fase invertida (--b0_inverso), topup
     estima el campo de susceptibilidad y eddy lo aplica.
  1. Máscara (median_otsu) y tensor: FA para registrar y para el criterio de parada.
  2. FA -> FMRIB58 (FSL flirt + fnirt) e inversa: el atlas JHU de tractos cae en el espacio de difusión.
  3. CSD (Tournier 2007) con respuesta automática y tractografía probabilística sembrada dentro de cada
     tracto del atlas (probabilidad > 25 %).
  4. Filtro anatómico: la fibra debe quedarse en el territorio del tracto y tocar sus dos extremos
     (CST: tronco y corteza; arqueado: frontal y temporal), y no entrar al otro hemisferio (más de 4 mm
     después de la línea media del MNI; en el CST sólo por encima de z = -35, para respetar la decusación).
     El CST tampoco puede recorrer más de 5 mm dentro del cerebelo (atlas MNI, probabilidad > 50 %): en el puente, el
     seguimiento probabilístico pasa del CST al pedúnculo cerebeloso medio y el territorio solo no lo detenía.
  5. Registro rígido b0 -> T1 (DIPY, información mutua) para entregar las fibras en el espacio del T1 del
     paciente, el mismo de los mapas fMRI y de la neuronavegación.
Salida: .tck por tracto (mm del T1), mapa de densidad NIfTI por tracto en la rejilla del T1, metricas.json.

Uso: python p3_tractos.py --dwi dwi.nii.gz --bval dwi.bval --bvec dwi.bvec --t1 t1.nii.gz --salida DIR
     [--shell 2000] (capa para la CSD en datos multicapa) [--hilos 16]
     [--b0_inverso b0_PA.nii.gz] [--pe j] [--readout 0.05] [--sin_eddy]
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
CEREBELO = f"{FSL}/data/atlases/MNI/MNI-prob-1mm.nii.gz"   # el volumen 1 es el cerebelo completo, con su sustancia blanca
MEDIA_MM, Z_BULBO = 4.0, -35.0   # tolerancia en la línea media y altura bajo la cual no se aplica
CEREBELO_PCT, CEREBELO_MM = 50, 5.0   # criterio nuestro: entre 3 y 12 mm sale casi lo mismo; la tolerancia es por el registro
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


PE = {"i": "1 0 0", "i-": "-1 0 0", "j": "0 1 0", "j-": "0 -1 0", "k": "0 0 1", "k-": "0 0 -1"}


def corregir_eddy(a, S):
    """Corre topup (si hay b0 invertido) y eddy. Devuelve (dwi, bvec, métricas)."""
    side = os.path.splitext(os.path.splitext(a.dwi)[0])[0] + ".json"
    meta = json.load(open(side)) if os.path.exists(side) else {}
    pe = a.pe or meta.get("PhaseEncodingDirection") or "j"
    ro = a.readout or meta.get("TotalReadoutTime") or 0.05
    supuesto = not (a.pe or meta.get("PhaseEncodingDirection"))
    out = S("eddy")
    m = {"fase": pe, "readout_s": ro, "fase_supuesta": supuesto, "topup": bool(a.b0_inverso)}
    if not os.path.exists(out + ".nii.gz"):
        bvals = np.loadtxt(a.bval).ravel()
        i0 = int(np.flatnonzero(bvals < 50)[0])
        sh(f"fslroi {a.dwi} {S('b0_ap')} {i0} 1")
        lineas = [f"{PE[pe]} {ro}"]
        top = ""
        if a.b0_inverso:
            inv = pe[:-1] if pe.endswith("-") else pe + "-"
            sh(f"fslroi {a.b0_inverso} {S('b0_pa')} 0 1 && fslmerge -t {S('b0_par')} {S('b0_ap')} {S('b0_pa')}")
            lineas.append(f"{PE[inv]} {ro}")
            open(S("acqp.txt"), "w").write("\n".join(lineas) + "\n")
            dims = nib.load(S("b0_ap.nii.gz")).shape[:3]
            cnf = "b02b0.cnf" if all(d % 2 == 0 for d in dims) else "b02b0_1.cnf"
            sh(f"topup --imain={S('b0_par')} --datain={S('acqp.txt')} --config={cnf} --out={S('topup')} --iout={S('b0_corr')}")
            sh(f"fslmaths {S('b0_corr')} -Tmean {S('b0_ref')}")
            top = f"--topup={S('topup')}"
        else:
            open(S("acqp.txt"), "w").write(lineas[0] + "\n")
            sh(f"cp {S('b0_ap.nii.gz')} {S('b0_ref.nii.gz')}")
        sh(f"bet {S('b0_ref')} {S('b0_bet')} -m -f 0.2")
        open(S("index.txt"), "w").write(" ".join(["1"] * len(bvals)) + "\n")
        args = (f"--imain={a.dwi} --mask={S('b0_bet_mask')} --acqp={S('acqp.txt')} --index={S('index.txt')} "
                f"--bvecs={a.bvec} --bvals={a.bval} {top} --out={out} --repol --data_is_shelled")
        motor = "cpu"
        if os.path.exists(f"{FSL}/bin/eddy_cuda") and subprocess.run("nvidia-smi", shell=True, capture_output=True).returncode == 0:
            try:   # con GPU NVIDIA tarda minutos; en CPU, cerca de una hora con 16 hilos
                sh(f"eddy_cuda {args}"); motor = "cuda"
            except subprocess.CalledProcessError:
                pass
        if motor == "cpu":
            sh(f"eddy_cpu {args} --nthr={a.hilos}")
        open(S("eddy_motor.txt"), "w").write(motor)
    if os.path.exists(S("eddy_motor.txt")):
        m["motor"] = open(S("eddy_motor.txt")).read().strip()
    mov = np.loadtxt(out + ".eddy_movement_rms")
    om = np.loadtxt(out + ".eddy_outlier_map", skiprows=1)
    m.update(mov_medio_mm=round(float(mov[:, 1].mean()), 3), mov_max_mm=round(float(mov[:, 0].max()), 2),
             cortes_reemplazados=int(om.sum()), fraccion_cortes=round(float(om.mean()), 4))
    return out + ".nii.gz", out + ".eddy_rotated_bvecs", m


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


def recorrido_mm(sl, sl_vox, region):
    """Milímetros de la fibra que quedan dentro de una región."""
    if len(sl) < 2:
        return 0.0
    paso = np.linalg.norm(np.diff(np.asarray(sl), axis=0), axis=1)
    d = toca(sl_vox, region)
    return float((paso * (d[:-1] + d[1:].astype(float)) / 2).sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dwi", required=True); ap.add_argument("--bval", required=True); ap.add_argument("--bvec", required=True)
    ap.add_argument("--t1", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--shell", type=float, default=None); ap.add_argument("--hilos", type=int, default=16)
    ap.add_argument("--max_fibras", type=int, default=3000)
    ap.add_argument("--densidad", type=int, default=3, help="semillas por eje y voxel (3 = 27 por voxel)")
    ap.add_argument("--dentro", type=float, default=0.75, help="fracción mínima de puntos dentro del territorio")
    ap.add_argument("--marco", help="T1 cartesiano de AFNI (anat_final): entrega fibras en su marco, igual que los mapas")
    ap.add_argument("--b0_inverso", help="b0 con la codificación de fase invertida, para topup")
    ap.add_argument("--pe", help="dirección de fase del DWI (i, i-, j, j-); por defecto la del JSON o j")
    ap.add_argument("--readout", type=float, help="tiempo total de lectura en s; por defecto el del JSON o 0.05")
    ap.add_argument("--sin_eddy", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    S = lambda n: os.path.join(a.salida, n)  # noqa: E731

    m_eddy = None
    if not a.sin_eddy:
        a.dwi, a.bvec, m_eddy = corregir_eddy(a, S)
        print("eddy listo", json.dumps(m_eddy), flush=True)

    img = nib.load(a.dwi)
    data = np.asanyarray(img.dataobj).astype(np.float32)
    afin = img.affine
    bvals, bvecs = read_bvals_bvecs(a.bval, a.bvec)
    b0s = bvals < 50
    b0 = data[..., b0s].mean(-1)
    _, masc = median_otsu(b0, median_radius=3, numpass=2)
    nib.save(nib.Nifti1Image(b0.astype(np.float32), afin), S("b0.nii.gz"))

    # Tensor con b <= 1200 (la DKI de Philips trae b2000; el tensor se ajusta mejor con la capa baja).
    # Sin capa <= 1200 (p. ej. b1500 + b3000 en series separadas), la capa más baja.
    sel_dti = bvals <= max(1200, float(bvals[bvals >= 50].min()) + 100)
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
    # Hemisferios del MNI en difusión: 1 = derecho pasando 4 mm la línea media, 2 = izquierdo (sobre el bulbo).
    if not os.path.exists(S("hemisferios_en_dwi.nii.gz")):
        ref = nib.load(FA_MNI)
        xyz = nib.affines.apply_affine(ref.affine, np.indices(ref.shape[:3]).reshape(3, -1).T).reshape(*ref.shape[:3], 3)
        hemi = np.zeros(ref.shape[:3], np.uint8)
        arriba = xyz[..., 2] > Z_BULBO
        hemi[arriba & (xyz[..., 0] > MEDIA_MM)] = 1
        hemi[arriba & (xyz[..., 0] < -MEDIA_MM)] = 2
        nib.save(nib.Nifti1Image(hemi, ref.affine), S("hemisferios_mni.nii.gz"))
        sh(f"applywarp -i {S('hemisferios_mni')} -r {S('fa.nii.gz')} -w {S('mni2fa_warp')} -o {S('hemisferios_en_dwi')} --interp=nn")
    hemi = np.asanyarray(nib.load(S("hemisferios_en_dwi.nii.gz")).dataobj).astype(np.uint8)
    if not os.path.exists(S("cerebelo_en_dwi.nii.gz")):
        sh(f"fslroi {CEREBELO} {S('cerebelo_mni')} 1 1")
        sh(f"applywarp -i {S('cerebelo_mni')} -r {S('fa.nii.gz')} -w {S('mni2fa_warp')} -o {S('cerebelo_en_dwi')} --interp=trilinear")
    cerebelo = np.asanyarray(nib.load(S("cerebelo_en_dwi.nii.gz")).dataobj) > CEREBELO_PCT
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
    metricas = {"linea_media": {"tolerancia_mm": MEDIA_MM, "z_bulbo_mni": Z_BULBO}, "cerebelo": {"prob_pct": CEREBELO_PCT, "tolerancia_mm": CEREBELO_MM}, "eddy": m_eddy, "capa_csd": capa, "orden_sh": orden, "voxel_dwi_mm": [round(float(z), 2) for z in img.header.get_zooms()[:3]],
                "direcciones_csd": int((~b0s[sel]).sum()), "tractos": {}}
    rng = np.random.default_rng(42)
    for nombre, (idx, ext, largo_min) in TRACTOS.items():
        prob = jhu[..., idx]
        semilla = (prob > 0.25) & masc
        territorio = binary_dilation((prob > 0.01) & masc, iterations=1)
        if semilla.sum() < 20:
            metricas["tractos"][nombre] = {"fibras": 0, "motivo": "territorio del atlas vacío"}
            continue
        contra = hemi == (1 if nombre.endswith("_izq") else 2)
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
        buenas, cruzan, al_cerebelo = [], 0, 0
        for s in fibras:
            v = nib.affines.apply_affine(inv_afin, s)
            if toca(v, territorio).mean() < a.dentro:
                continue
            if toca(v, contra).any():
                cruzan += 1
                continue
            if not all(toca(v, r).any() for r in regiones):
                continue
            if nombre.startswith("CST") and recorrido_mm(s, v, cerebelo) > CEREBELO_MM:
                al_cerebelo += 1
                continue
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
                                       "cruzan_linea_media": cruzan, **({"entran_al_cerebelo": al_cerebelo} if nombre.startswith("CST") else {}),
                                       "largo_medio_mm": round(float(np.mean(length(buenas))), 1) if len(buenas) else None,
                                       "fa_media": fa_med, "vol_ml": round(float((dens > 0).sum()) * float(np.prod(t1i.header.get_zooms()[:3])) / 1000, 1)}
        print(nombre, metricas["tractos"][nombre], flush=True)
    json.dump(metricas, open(S("metricas.json"), "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()

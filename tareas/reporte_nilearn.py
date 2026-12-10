"""Reporte HTML de nilearn sobre los datos ya preprocesados por afni_proc.py
(mismo suavizado, mismo espacio del T1, mismos regresores de movimiento y censura)."""
import numpy as np, pandas as pd, nibabel as nib
from nilearn.glm.first_level import FirstLevelModel


def correr(res, subj, eventos, conds, TR, nquitar, salida, titulo):
    mot = np.loadtxt(f"{res}/motion_demean.1D")
    dmot = np.loadtxt(f"{res}/motion_deriv.1D")
    cens = np.loadtxt(f"{res}/censor_{subj}_combined_2.1D").astype(bool)
    conf = pd.DataFrame(np.c_[mot, dmot], columns=[f"mov{i}" for i in range(6)] + [f"dmov{i}" for i in range(6)])
    nom = {c["tipo"]: c["lab"] for c in conds}
    ev = pd.DataFrame(dict(onset=[float(e["onset"]) - nquitar * TR for e in eventos],
                           duration=[float(e["duration"]) for e in eventos],
                           trial_type=[nom[e["trial_type"]] for e in eventos]))
    m = nib.load(f"{res}/mascara.nii.gz")
    m = nib.Nifti1Image((np.asarray(m.dataobj).reshape(m.shape[:3]) > 0).astype(np.uint8), m.affine)
    flm = FirstLevelModel(t_r=TR, slice_time_ref=0.5, hrf_model="glover", drift_model="cosine",
                          high_pass=1 / 128, noise_model="ar1", mask_img=m, minimize_memory=False)
    flm.fit(f"{res}/bold_blur.nii.gz", events=ev, confounds=conf, sample_masks=np.where(cens)[0])
    labs = [c["lab"] for c in conds]
    if len(labs) > 1:
        con = {f"{l}_vs_resto": f"{l} - " + " - ".join(f"{1 / (len(labs) - 1):.4g}*{o}" for o in labs if o != l)
               for l in labs}
    else:
        con = {labs[0]: labs[0]}
    rep = flm.generate_report(contrasts=con, title=f"{titulo} (nilearn)", bg_img=f"{res}/anat.nii.gz",
                              height_control="fpr", alpha=0.001, cluster_threshold=10,
                              display_mode="z", cut_coords=8)
    rep.save_as_html(salida)

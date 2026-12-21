"""Reporte HTML de nilearn sobre los datos ya preprocesados por afni_proc.py
(modelo secundario Glover + AR(1), movimiento y derivadas, con censura combinada)."""
import numpy as np, pandas as pd, nibabel as nib
import diseno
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
    flm = FirstLevelModel(t_r=TR, slice_time_ref=0.0, hrf_model="glover", drift_model="cosine",
                          high_pass=1 / 128, noise_model="ar1", mask_img=m, minimize_memory=False)
    flm.fit(f"{res}/bold_blur.nii.gz", events=ev, confounds=conf, sample_masks=np.where(cens)[0])
    con = {c["subbrick"].split("#")[0]: np.array([c["pesos"].get(col, 0.0)
            for col in flm.design_matrices_[0].columns]) for c in diseno.contrastes(conds)}
    rep = flm.generate_report(contrasts=con, title=f"{titulo} (Nilearn, modelo secundario AR1, p sin corregir)", bg_img=f"{res}/anat.nii.gz",
                              height_control="fpr", alpha=0.001, cluster_threshold=10,
                              display_mode="z", cut_coords=8)
    rep.save_as_html(salida)

#!/usr/bin/env python3
"""Atlas cortical Harvard-Oxford (probabilidad máxima, 25 %) en el T1 del paciente, partido en hemisferios.

Lo usa el reporte estructurado para nombrar el giro de cada activación. El hemisferio se decide en MNI (x < 0 es
izquierdo) antes de llevar el atlas al paciente con la inversa de FNIRT; así una línea media desplazada por el tumor
no cambia el lado. Códigos: etiqueta HO (1–48) para el izquierdo y etiqueta + 100 para el derecho.

Uso: python atlas_sujeto.py --t1 anat.nii.gz --warp mni2t1_warp.nii.gz --salida ho_t1.nii.gz
"""
import argparse
import os
import subprocess
import tempfile

import nibabel as nib
import numpy as np

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
HO = f"{FSL}/data/atlases/HarvardOxford/HarvardOxford-cort-maxprob-thr25-1mm.nii.gz"

NOMBRES = [
    "polo frontal", "ínsula", "giro frontal superior", "giro frontal medio", "giro frontal inferior, pars triangularis",
    "giro frontal inferior, pars opercularis", "giro precentral", "polo temporal", "giro temporal superior anterior",
    "giro temporal superior posterior", "giro temporal medio anterior", "giro temporal medio posterior",
    "giro temporal medio temporooccipital", "giro temporal inferior anterior", "giro temporal inferior posterior",
    "giro temporal inferior temporooccipital", "giro poscentral", "lobulillo parietal superior",
    "giro supramarginal anterior", "giro supramarginal posterior", "giro angular", "occipital lateral superior",
    "occipital lateral inferior", "corteza intracalcarina", "corteza frontal medial", "área motora suplementaria",
    "corteza subcallosa", "giro paracingulado", "cíngulo anterior", "cíngulo posterior", "precúneo", "cúneo",
    "corteza orbitofrontal", "giro parahipocampal anterior", "giro parahipocampal posterior", "giro lingual",
    "fusiforme temporal anterior", "fusiforme temporal posterior", "fusiforme temporooccipital", "fusiforme occipital",
    "opérculo frontal", "opérculo central", "opérculo parietal", "planum polare", "giro de Heschl", "planum temporale",
    "corteza supracalcarina", "polo occipital"]


def nombre(codigo):
    """'giro frontal inferior, pars triangularis izquierdo' a partir del código del atlas del sujeto."""
    n = NOMBRES[(codigo % 100) - 1]
    # Concordancia con el sustantivo: «ínsula izquierda», «corteza … derecha», «giro … izquierdo».
    fem = n.split()[0] in ("ínsula", "corteza", "circunvolución", "división", "porción")
    lado = ("derecha" if fem else "derecho") if codigo > 100 else ("izquierda" if fem else "izquierdo")
    return f"{n} {lado}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--t1", required=True); ap.add_argument("--warp", required=True); ap.add_argument("--salida", required=True)
    a = ap.parse_args()
    hi = nib.load(HO)
    ho = np.asanyarray(hi.dataobj).astype(np.int16)
    x = nib.affines.apply_affine(hi.affine, np.indices(ho.shape).reshape(3, -1).T)[:, 0].reshape(ho.shape)
    lr = np.where((ho > 0) & (x >= 0), ho + 100, ho).astype(np.int16)
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, "ho_lr.nii.gz")
        nib.save(nib.Nifti1Image(lr, hi.affine), f)
        env = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ")
        subprocess.run([f"{FSL}/bin/applywarp", "-i", f, "-r", a.t1, "-w", a.warp, "-o", a.salida, "--interp=nn"],
                       check=True, env=env)


if __name__ == "__main__":
    main()

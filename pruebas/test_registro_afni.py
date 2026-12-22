"""Transferencia de la máscara revisada. Todos los datos son sintéticos."""
import tempfile
import unittest
from pathlib import Path

import nibabel as nib
from nibabel.processing import resample_to_output
import numpy as np

from pipeline.suite import mascara_registrada_afni


class RegistroAnatomico(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        angulo = np.deg2rad(14.)
        c, s = np.cos(angulo), np.sin(angulo)
        afin = np.array([[c, -s, 0., -33], [s, c, 0., -42], [0., 0., 1., -21], [0., 0., 0., 1.]])
        self.datos = np.random.default_rng(36).uniform(20, 460, size=(66, 84, 42)).astype(np.float32)
        self.nativo = self.guardar("nativo.nii", self.datos, afin)
        self.afni = self.guardar("anat.nii", self.datos * 3, np.diag([1.,1.,1.,1.]))
        ref = resample_to_output(nib.load(self.nativo), (2,2,2))
        self.ras = ref.affine
        self.mascara = np.zeros(ref.shape, dtype=np.uint8)
        x,y,z = (np.array(ref.shape)//2).tolist()
        self.mascara[x-8:x-2,y-4:y+5,z-3:z+4] = 1

    def guardar(self, nombre, datos, afin):
        ruta = self.raiz / nombre
        im = nib.Nifti1Image(datos, afin)
        im.header.set_xyzt_units("mm")
        nib.save(im, ruta)
        return str(ruta)

    def comprobar(self, t1=None, afni=None, afin=None):
        m = self.guardar("revisada.nii", self.mascara, self.ras if afin is None else afin)
        return nib.load(mascara_registrada_afni(t1 or self.nativo, afni or self.afni, m, self.raiz))

    def test_afni_retira_oblicuidad_sin_mover_indices(self):
        salida = self.comprobar()
        self.assertTrue(np.array_equal(salida.affine, nib.load(self.afni).affine))
        original = np.argwhere(self.mascara).mean(0)
        esperado = nib.affines.apply_affine(np.linalg.inv(nib.load(self.nativo).affine) @ self.ras, original)
        np.testing.assert_allclose(np.argwhere(salida.get_fdata()).mean(0), esperado, atol=.6)

    def test_rechaza_malla_de_otra_sesion(self):
        ajena = self.ras.copy()
        ajena[0,3] += 3
        with self.assertRaises(ValueError):
            self.comprobar(afin=ajena)

    def test_rechaza_anatomia_ajena_de_igual_tamano(self):
        distinto = self.guardar("distinto.nii", self.datos[::-1], np.eye(4))
        with self.assertRaises(ValueError):
            self.comprobar(afni=distinto)

    def test_no_convierte_categorias_en_mascara(self):
        self.mascara[self.mascara == 1] = 2
        with self.assertRaises(ValueError):
            self.comprobar()


if __name__ == "__main__":
    unittest.main()
